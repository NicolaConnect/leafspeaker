#!/bin/bash -e
# Install the LeafSpeaker bundle into the image.
# files/ is filled by image/prepare-stage.sh (bundle, VERSION, build.env).

FILES="$(dirname "$0")/files"
[ -f "${FILES}/leafspeaker.tar.gz" ] || { echo "run image/prepare-stage.sh first" >&2; exit 1; }
VERSION="$(cat "${FILES}/VERSION")"
# shellcheck disable=SC1091
[ -f "${FILES}/build.env" ] && source "${FILES}/build.env"

DEST="${ROOTFS_DIR}/opt/leafspeaker/releases/${VERSION}"
rm -rf "${DEST}"
install -d "${DEST}"
tar -xzf "${FILES}/leafspeaker.tar.gz" -C "${DEST}"

on_chroot <<CHROOT
bash /opt/leafspeaker/releases/${VERSION}/install-system.sh
CHROOT

CONF="${ROOTFS_DIR}/etc/leafspeaker/leafspeaker.conf"
if [ -n "${LEAF_UPDATE_REPO:-}" ]; then
  sed -i "s|^LEAF_UPDATE_REPO=.*|LEAF_UPDATE_REPO=\"${LEAF_UPDATE_REPO}\"|" "${CONF}"
fi
if [ -n "${LEAF_UPDATE_CHANNEL:-}" ]; then
  sed -i "s|^LEAF_UPDATE_CHANNEL=.*|LEAF_UPDATE_CHANNEL=\"${LEAF_UPDATE_CHANNEL}\"|" "${CONF}"
fi

# Optional pre-configured Wi-Fi (skips the setup hotspot on first boot).
if [ -n "${LEAF_WIFI_SSID:-}" ]; then
  NM="${ROOTFS_DIR}/etc/NetworkManager/system-connections/leaf-preset.nmconnection"
  install -d -m 0700 "$(dirname "${NM}")"
  {
    echo "[connection]"; echo "id=leaf-preset"; echo "uuid=$(cat /proc/sys/kernel/random/uuid)"
    echo "type=wifi"; echo "autoconnect=true"; echo "interface-name=wlan0"; echo
    echo "[wifi]"; echo "mode=infrastructure"; echo "ssid=${LEAF_WIFI_SSID}"; echo
    if [ -n "${LEAF_WIFI_PASSWORD:-}" ]; then
      echo "[wifi-security]"; echo "key-mgmt=wpa-psk"; echo "psk=${LEAF_WIFI_PASSWORD}"; echo
    fi
    echo "[ipv4]"; echo "method=auto"; echo; echo "[ipv6]"; echo "method=auto"
  } > "${NM}"
  chmod 0600 "${NM}"
fi

# Small boot speed-ups for a headless speaker.
CFG="${ROOTFS_DIR}/boot/firmware/config.txt"
[ -f "${CFG}" ] || CFG="${ROOTFS_DIR}/boot/config.txt"
if [ -f "${CFG}" ] && ! grep -q "leafspeaker" "${CFG}"; then
  cat >> "${CFG}" <<'TXT'

# leafspeaker
disable_splash=1
boot_delay=0
TXT
fi
