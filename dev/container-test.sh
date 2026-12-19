#!/usr/bin/env bash
# End-to-end smoke test in an arm64 Debian container (emulated with QEMU).
# Builds the bundle, installs it like the image does, starts go-librespot
# and leafd, and checks the API answers. Run from the repo root:
#
#   docker run --rm --platform linux/arm64 -v "$PWD:/src" debian:trixie bash /src/dev/container-test.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

echo "== packages"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  python3 python3-aiohttp alsa-utils libogg0 libvorbis0a libvorbisfile3 \
  sudo curl ca-certificates git procps dbus avahi-daemon >/dev/null

echo "== package bundle"
cp -R /src /build && cd /build
rm -rf dist/leafspeaker-* && bash tools/package.sh
BUNDLE="$(ls dist/leafspeaker-*-arm64.tar.gz)"
VERSION="$(cat VERSION)"

echo "== install-system"
DEST="/opt/leafspeaker/releases/$VERSION"
mkdir -p "$DEST" && tar -xzf "$BUNDLE" -C "$DEST"
bash "$DEST/install-system.sh"
test -L /opt/leafspeaker/current
test -s /var/lib/leafspeaker/librespot/config.yml
visudo -cf /etc/sudoers.d/leafspeaker
echo "-- ldd go-librespot"; ldd /opt/leafspeaker/current/bin/go-librespot | sed 's/^/   /'

echo "== start go-librespot + leafd"
# Containers have no init: start the system bus and avahi by hand (same backend as on the Pi).
mkdir -p /run/dbus && dbus-daemon --system --fork
avahi-daemon --daemonize --no-drop-root --no-chroot || true
sleep 2
cd /opt/leafspeaker/current
runuser -u leaf -- ./bin/go-librespot --config_dir /var/lib/leafspeaker/librespot > /tmp/glr.log 2>&1 &
runuser -u leaf -- env LEAF_PORT=8080 LEAF_HELPER="/bin/true" python3 -m leafd > /tmp/leafd.log 2>&1 &
for _ in $(seq 1 60); do curl -fs localhost:8080/api/health >/dev/null 2>&1 && break; sleep 1; done
for _ in $(seq 1 30); do curl -fs localhost:8080/api/health | grep -q '"player": true' && break; sleep 1; done

echo "-- go-librespot log";   tail -n 15 /tmp/glr.log | sed 's/^/   /'
echo "-- leafd log";          tail -n 10 /tmp/leafd.log | sed 's/^/   /'
set +e
echo "-- /api/health";        curl -fsS localhost:8080/api/health; echo
echo "-- /api/player/status"; curl -fsS localhost:8080/api/player/status; echo
echo "-- go-librespot /";     curl -fsS localhost:3678/; echo
echo "-- web root";           curl -fsS -o /dev/null -w "%{http_code}\n" localhost:8080/

curl -fs localhost:8080/api/health | grep -q '"player": true' || { echo "FAIL: player not reachable from leafd"; exit 1; }
echo "== PASS"
