#!/usr/bin/env bash
# Install LeafSpeaker on an existing Raspberry Pi OS Lite (64-bit) system.
#
#   curl -fsSL https://raw.githubusercontent.com/NicolaConnect/leafspeaker/main/tools/install.sh | sudo bash -s -- NicolaConnect/leafspeaker
#   sudo tools/install.sh --bundle dist/leafspeaker-0.1.0-arm64.tar.gz      # local bundle
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
[ "$(uname -m)" = "aarch64" ] || { echo "LeafSpeaker needs 64-bit Raspberry Pi OS (aarch64)" >&2; exit 1; }

REPO="" BUNDLE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) BUNDLE="$2"; shift 2 ;;
    */*)      REPO="$1"; shift ;;
    *) echo "usage: install.sh <owner/repo> | --bundle FILE" >&2; exit 1 ;;
  esac
done

echo "[leafspeaker] installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends \
  python3 python3-aiohttp alsa-utils libogg0 libvorbis0a libvorbisfile3 \
  avahi-daemon libnss-mdns network-manager dnsmasq-base iw rfkill sudo curl ca-certificates \
  unattended-upgrades

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ -z "$BUNDLE" ]; then
  [ -n "$REPO" ] || { echo "give <owner/repo> or --bundle" >&2; exit 1; }
  echo "[leafspeaker] fetching latest release of $REPO"
  tag="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" | python3 -c 'import json,sys;print(json.load(sys.stdin)["tag_name"])')"
  ver="${tag#v}"
  name="leafspeaker-${ver}-arm64.tar.gz"
  curl -fsSL -o "$TMP/$name" "https://github.com/$REPO/releases/download/$tag/$name"
  curl -fsSL -o "$TMP/$name.sha256" "https://github.com/$REPO/releases/download/$tag/$name.sha256"
  (cd "$TMP" && sha256sum -c "$name.sha256")
  BUNDLE="$TMP/$name"
fi

mkdir -p "$TMP/x"
tar -xzf "$BUNDLE" -C "$TMP/x"
VERSION="$(cat "$TMP/x/VERSION")"
DEST="/opt/leafspeaker/releases/$VERSION"
mkdir -p /opt/leafspeaker/releases
rm -rf "$DEST"
mv "$TMP/x" "$DEST"

bash "$DEST/install-system.sh"
if [ -n "$REPO" ]; then
  sed -i "s|^LEAF_UPDATE_REPO=.*|LEAF_UPDATE_REPO=\"$REPO\"|" /etc/leafspeaker/leafspeaker.conf
fi

systemctl daemon-reload
systemctl restart avahi-daemon leaf-netwatch leafd go-librespot
systemctl start leaf-update-auto.timer
echo "[leafspeaker] LeafSpeaker $VERSION installed. Open http://$(hostname).local"
