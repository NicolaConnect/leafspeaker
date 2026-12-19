#!/usr/bin/env bash
# Build the LeafSpeaker release bundle:
#   dist/leafspeaker-<version>-arm64.tar.gz  (+ .sha256)
#
# The bundle is what the image ships and what leaf-update installs:
#   VERSION  install-system.sh  leafd/  web/  rootfs/  bin/go-librespot
#
# Usage: tools/package.sh [version]   (defaults to the VERSION file)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
# shellcheck source=go-librespot.lock
source tools/go-librespot.lock

VERSION="${1:-$(cat VERSION)}"
VERSION="${VERSION#v}"
ARCH=arm64
NAME="leafspeaker-${VERSION}-${ARCH}"
DIST="$ROOT/dist"
STAGE="$DIST/$NAME"
CACHE="$DIST/cache"

rm -rf "$STAGE"
mkdir -p "$STAGE/bin" "$CACHE"

# --- go-librespot (pinned + verified) ---------------------------------------------
GL_TAR="go-librespot_linux_${ARCH}.tar.gz"
GL_CACHED="$CACHE/${GO_LIBRESPOT_VERSION}-${GL_TAR}"
if [ ! -f "$GL_CACHED" ]; then
  echo "downloading go-librespot $GO_LIBRESPOT_VERSION ($ARCH)"
  curl -fsSL -o "$GL_CACHED.part" \
    "https://github.com/devgianlu/go-librespot/releases/download/${GO_LIBRESPOT_VERSION}/${GL_TAR}"
  mv "$GL_CACHED.part" "$GL_CACHED"
fi
want="GO_LIBRESPOT_SHA256_${ARCH}"
got="$(sha256sum "$GL_CACHED" | cut -d' ' -f1)"
if [ "$got" != "${!want}" ]; then
  echo "go-librespot checksum mismatch: got $got, want ${!want}" >&2
  rm -f "$GL_CACHED"
  exit 1
fi
tar -xzf "$GL_CACHED" -C "$STAGE/bin" go-librespot
chmod 0755 "$STAGE/bin/go-librespot"

# --- app ---------------------------------------------------------------------------
echo "$VERSION" > "$STAGE/VERSION"
cp -R leafd web rootfs "$STAGE/"
cp install-system.sh "$STAGE/"
chmod 0755 "$STAGE/install-system.sh" "$STAGE"/rootfs/usr/local/sbin/*
find "$STAGE" -name '__pycache__' -prune -exec rm -rf {} +
sed -i "s/^__version__ = .*/__version__ = \"$VERSION\"/" "$STAGE/leafd/__init__.py"

# Reproducible-ish tarball: stable order, owner and mtime.
SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || date +%s)}"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$SOURCE_DATE_EPOCH" \
  -C "$STAGE" -czf "$DIST/$NAME.tar.gz" .
(cd "$DIST" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")

echo "built $DIST/$NAME.tar.gz"
cat "$DIST/$NAME.tar.gz.sha256"
