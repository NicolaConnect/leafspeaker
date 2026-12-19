#!/bin/bash
# Install the system parts of a LeafSpeaker release (run as root).
#
#   install-system.sh            first install (image build or tools/install.sh)
#   install-system.sh --update   called by leaf-update before switching versions
#
# Lives at the root of every release bundle, next to rootfs/, leafd/, web/, bin/.
# Idempotent. Never overwrites /etc/leafspeaker/leafspeaker.conf.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="${1:-install}"
LEAF_USER=leaf

log() { echo "[leafspeaker] $*"; }
[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 1; }
[ -f "$SRC/VERSION" ] || { echo "not a LeafSpeaker bundle: $SRC" >&2; exit 1; }
VERSION="$(cat "$SRC/VERSION")"
log "installing system files for $VERSION ($MODE)"

# --- user -------------------------------------------------------------------
if ! id "$LEAF_USER" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash --groups audio,video "$LEAF_USER"
fi
usermod -aG audio,video "$LEAF_USER"

# --- directories --------------------------------------------------------------
install -d -m 0755 /opt/leafspeaker /opt/leafspeaker/releases /etc/leafspeaker
install -d -m 0750 -o "$LEAF_USER" -g "$LEAF_USER" /var/lib/leafspeaker
install -d -m 0755 -o "$LEAF_USER" -g "$LEAF_USER" /var/lib/leafspeaker/librespot

# --- rootfs overlay -------------------------------------------------------------
cd "$SRC/rootfs"
find . -type f | sort | while read -r f; do
  dest="/${f#./}"
  case "$dest" in
    /etc/leafspeaker/leafspeaker.conf)
      [ -e "$dest" ] || install -D -m 0644 "$f" "$dest"
      continue ;;
    /usr/local/sbin/*)         mode=0755 ;;
    /etc/sudoers.d/*)          mode=0440 ;;
    *)                         mode=0644 ;;
  esac
  if [[ "$dest" == /etc/sudoers.d/* ]] && command -v visudo >/dev/null; then
    visudo -cf "$f" >/dev/null || { echo "invalid sudoers file $f" >&2; exit 1; }
  fi
  install -D -m "$mode" "$f" "$dest"
done
cd - >/dev/null

chmod 0755 "$SRC/bin/go-librespot" "$SRC/install-system.sh"

# --- go-librespot runtime libraries ------------------------------------------------
if command -v ldd >/dev/null && grep -q "not found" <<<"$(ldd "$SRC/bin/go-librespot" 2>/dev/null)"; then
  echo "go-librespot is missing shared libraries:" >&2
  ldd "$SRC/bin/go-librespot" | grep "not found" >&2
  [ "$MODE" = "--update" ] && exit 1
fi

# --- systemd ----------------------------------------------------------------------
systemd-tmpfiles --create /etc/tmpfiles.d/leafspeaker.conf 2>/dev/null || install -d -m 0755 /run/leafspeaker
if [ -d /run/systemd/system ]; then
  systemctl daemon-reload
fi
systemctl enable leafd.service go-librespot.service leaf-netwatch.service \
  leaf-firstboot.service leaf-update-auto.timer avahi-daemon.service NetworkManager.service >/dev/null 2>&1 || \
  log "warning: could not enable all services"
systemctl enable unattended-upgrades.service >/dev/null 2>&1 || true

# Services the speaker doesn't need (saves RAM/CPU on a Pi 3B+).
for unit in bluetooth.service hciuart.service triggerhappy.service ModemManager.service; do
  systemctl disable "$unit" >/dev/null 2>&1 || true
done

# --- first install: point "current" at this release and seed config ----------------------
if [ "$MODE" != "--update" ]; then
  case "$SRC" in
    /opt/leafspeaker/releases/*) ln -sfn "$SRC" /opt/leafspeaker/current ;;
  esac
  if [ -e /opt/leafspeaker/current ]; then
    (cd /opt/leafspeaker/current && \
      runuser -u "$LEAF_USER" -- env LEAF_STATE_DIR=/var/lib/leafspeaker python3 -m leafd --write-librespot-config) || \
      log "warning: could not pre-generate go-librespot config (leafd writes it on start)"
  fi
fi

log "done"
