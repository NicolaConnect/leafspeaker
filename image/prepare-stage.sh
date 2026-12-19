#!/usr/bin/env bash
# Fill image/stage-leafspeaker/01-leafspeaker/files/ from a release bundle.
#
#   image/prepare-stage.sh dist/leafspeaker-0.1.0-arm64.tar.gz
#
# Optional environment, baked into the image:
#   LEAF_UPDATE_REPO      owner/repo publishing releases (enables self-update)
#   LEAF_UPDATE_CHANNEL   stable | beta
#   LEAF_WIFI_SSID / LEAF_WIFI_PASSWORD   pre-configured Wi-Fi
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BUNDLE="${1:?usage: prepare-stage.sh <bundle.tar.gz>}"
FILES="$HERE/stage-leafspeaker/01-leafspeaker/files"

rm -rf "$FILES"
mkdir -p "$FILES"
cp "$BUNDLE" "$FILES/leafspeaker.tar.gz"
tar -xzf "$BUNDLE" -O ./VERSION > "$FILES/VERSION"
{
  printf 'LEAF_UPDATE_REPO=%q\n' "${LEAF_UPDATE_REPO:-}"
  printf 'LEAF_UPDATE_CHANNEL=%q\n' "${LEAF_UPDATE_CHANNEL:-stable}"
  printf 'LEAF_WIFI_SSID=%q\n' "${LEAF_WIFI_SSID:-}"
  printf 'LEAF_WIFI_PASSWORD=%q\n' "${LEAF_WIFI_PASSWORD:-}"
} > "$FILES/build.env"
chmod 600 "$FILES/build.env"
echo "stage ready: LeafSpeaker $(cat "$FILES/VERSION")"
