#!/usr/bin/env bash
# Build the flashable LeafSpeaker image locally with pi-gen in Docker.
# Needs Linux or WSL2 with Docker. Takes 30-60 minutes.
#
#   LEAF_UPDATE_REPO=owner/repo image/build.sh
#
# Output: image/deploy/*leafspeaker*.img.xz  →  flash with Raspberry Pi Imager.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
PIGEN_REF="${PIGEN_REF:-arm64}"     # 64-bit Raspberry Pi OS branch of pi-gen
WORK="$HERE/work/pi-gen"

"$ROOT/tools/package.sh"
VERSION="$(cat "$ROOT/VERSION")"
"$HERE/prepare-stage.sh" "$ROOT/dist/leafspeaker-${VERSION}-arm64.tar.gz"

if [ ! -d "$WORK/.git" ]; then
  git clone --depth 1 --branch "$PIGEN_REF" https://github.com/RPi-Distro/pi-gen.git "$WORK"
else
  git -C "$WORK" fetch --depth 1 origin "$PIGEN_REF" && git -C "$WORK" reset --hard FETCH_HEAD
fi

rm -rf "$WORK/stage-leafspeaker"
cp -R "$HERE/stage-leafspeaker" "$WORK/"
touch "$WORK/stage2/SKIP_IMAGES"     # only export the final LeafSpeaker image
# Resolve LEAF_* overrides on the host; pi-gen sources the result in its container.
(
  # shellcheck source=config
  source "$HERE/config"
  for v in IMG_NAME PI_GEN_RELEASE TARGET_HOSTNAME FIRST_USER_NAME FIRST_USER_PASS \
           DISABLE_FIRST_BOOT_USER_RENAME ENABLE_SSH LOCALE_DEFAULT KEYBOARD_KEYMAP KEYBOARD_LAYOUT \
           TIMEZONE_DEFAULT WPA_COUNTRY DEPLOY_COMPRESSION COMPRESSION_LEVEL STAGE_LIST; do
    printf '%s=%q\n' "$v" "${!v}"
  done
) > "$WORK/config"

cd "$WORK"
CONTINUE="${CONTINUE:-0}" ./build-docker.sh -c config

mkdir -p "$HERE/deploy"
cp -v deploy/*.img.xz "$HERE/deploy/" 2>/dev/null || cp -v deploy/* "$HERE/deploy/"
echo "Image ready in $HERE/deploy"
