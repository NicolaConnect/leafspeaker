# 🍃 LeafSpeaker

Turn a Raspberry Pi into a **Spotify Connect speaker**. Flash the image, plug in
power and a speaker, and it shows up in Spotify's device list. It has a LeafOS-style
web app for playback and settings, and it updates itself.

Built for the **Raspberry Pi 3 Model B+** over Wi-Fi. Any 64-bit Pi (3, 4, 5, Zero 2 W) works.

| | |
|---|---|
| **Spotify Connect** | Appears as a speaker in every Spotify app. Stays signed in after the first cast. *(Spotify Premium required.)* |
| **Web app** | `http://leafspeaker.local`: now playing, controls, volume, queue and settings. The colours follow the album art. Add it to your home screen to use it like an app. |
| **Zero-config setup** | With no Wi-Fi, the speaker opens a `LeafSpeaker-Setup-XXXX` hotspot. Join it from your phone and a setup wizard opens. |
| **Self-updating** | Checks GitHub Releases every few hours and installs when nothing is playing. Downloads are verified, and a failed update rolls back automatically. Debian security patches install on their own. |
| **Appliance OS** | Raspberry Pi OS Lite (64-bit, trixie). Boots straight into the speaker, with console auto-login showing a status screen. |

---

## Quick start

1. **Download** `leafspeaker-<version>.img.xz` from the [Releases](../../releases) page.
2. **Flash** it with [Raspberry Pi Imager](https://www.raspberrypi.com/software/):
   *Choose OS → Use custom → the .img.xz file*.
   Skip Imager's OS customisation; LeafSpeaker handles setup.
3. **Boot** the Pi with a speaker on the 3.5 mm jack, HDMI, a USB DAC or a DAC HAT.
4. **Connect** with your phone:
   - On first boot the Pi has no Wi-Fi. After about 90 s, join the open network **LeafSpeaker-Setup-XXXX**.
     The setup page opens by itself; if it doesn't, browse to `http://10.42.0.1`.
   - Name the speaker, optionally set a settings password, then pick your home Wi-Fi.
5. **Play**: open Spotify, tap the devices icon and choose your speaker.

Then open **http://leafspeaker.local** (or the Pi's IP) on any device on the same network.

> **"Self-bootable ISO"?** Raspberry Pis boot SD-card images (`.img`), not ISOs.
> The release image is the equivalent: flash it and it boots straight into LeafSpeaker.

## The app

- **Now playing:** cover art, title and artist, a seek bar that ripples while music plays,
  play/pause/skip, shuffle and repeat, volume, the up-next queue and stream quality.
- **Settings:** speaker name, audio output (jack / HDMI / USB / HAT), streaming quality
  (96/160/320 kbps), startup volume, normalisation and autoplay. Also Wi-Fi, DAC board, updates,
  password, restart player, sign out of Spotify, reboot and power off.
- **Install as an app:** in Chrome or Safari, use *Add to Home Screen*. It opens full screen
  with the leaf icon.
- **Security:** playback controls are open to your network, like any Connect speaker.
  Setting a password locks the settings.

The HTTP API is simple JSON, so other apps can control the speaker too (see [API](#http-api)).
The speaker advertises itself over mDNS as `_leafspeaker._tcp` and `_http._tcp`, so an app can find it.

## How updates work

```
GitHub Release vX.Y.Z
 ├─ leafspeaker-X.Y.Z-arm64.tar.gz      ← update bundle (app + go-librespot + system files)
 ├─ leafspeaker-X.Y.Z-arm64.tar.gz.sha256
 └─ leafspeaker-X.Y.Z.img.xz            ← fresh SD-card image
```

- `leaf-update-auto.timer` runs every ~4 h. If auto-update is on and nothing is playing, it:
  downloads the bundle → verifies SHA-256 → unpacks to `/opt/leafspeaker/releases/X.Y.Z` →
  installs system files → atomically switches `/opt/leafspeaker/current` → restarts services →
  waits for `/api/health` to report the new version. **If anything fails, it switches back.**
- The last two releases are kept on disk for rollback.
- You can also check and install from *Settings → Software update*.
- OS security updates come from `unattended-upgrades` (Debian security only, no auto-reboot).
- Pre-release tags (`v1.2.0-beta.1`) only reach speakers with `LEAF_UPDATE_CHANNEL="beta"`.

The update source is set at build time (`LEAF_UPDATE_REPO`, the GitHub repo that built the
image) and can be changed in `/etc/leafspeaker/leafspeaker.conf`.

## Publishing a release

Push this repo to GitHub, then tag:

```powershell
git tag v0.1.0
```

```powershell
git push origin main --tags
```

The **Release** workflow builds the update bundle, then the SD-card image with
[pi-gen](https://github.com/RPi-Distro/pi-gen) on a native arm64 runner, and publishes both.
Images built this way self-update from the same repository.

### Building the image locally

You need Linux or **WSL2 with Docker**. It takes 30–60 minutes.

```bash
LEAF_UPDATE_REPO=NicolaConnect/leafspeaker image/build.sh
# optional: LEAF_WIFI_SSID=Home LEAF_WIFI_PASSWORD=secret  → skips the setup hotspot
#           LEAF_WIFI_COUNTRY=IT LEAF_TIMEZONE=Europe/Rome LEAF_ENABLE_SSH=1 LEAF_USER_PASS=…
```

The output goes to `image/deploy/`.

### Installing on an existing Raspberry Pi OS Lite (64-bit)

```bash
curl -fsSL https://raw.githubusercontent.com/NicolaConnect/leafspeaker/main/tools/install.sh | sudo bash -s -- NicolaConnect/leafspeaker
```

## Development

No Pi needed. A mock of go-librespot simulates playback:

```powershell
pip install aiohttp
```

```powershell
python dev/run.py
```

This opens on http://127.0.0.1:8080 by default; set `LEAF_PORT` to use another port.

To test the real stack on arm64 with Docker, building the bundle and installing it like the image does:

```bash
docker run --rm --platform linux/arm64 -v "$PWD:/src:ro" debian:trixie bash /src/dev/container-test.sh
```

## Architecture

```
 Spotify app ──Connect──▶ go-librespot (:3678, localhost) ──ALSA──▶ speaker
                               ▲   │ events (WebSocket)
                               │   ▼
 Browser / app ──HTTP :80──▶ leafd (Python, aiohttp) ──sudo──▶ leaf-helper (root, validated)
                               │                                  ├─ nmcli (Wi-Fi)
                               ▼                                  ├─ systemctl (restart/reboot)
                           web/ (vanilla JS, no build step)      └─ config.txt (DAC overlay)

 leaf-netwatch (root): network state → /run/leafspeaker/net.json, setup hotspot + captive portal
 leaf-update  (root): GitHub Releases → verify → install → switch → health check → rollback
```

| Path | What |
|---|---|
| `leafd/` | Control daemon: web UI, JSON API, player proxy, event relay, settings |
| `web/` | The web app (LeafOS / Material You style, dynamic colour, PWA manifest) |
| `rootfs/` | Files laid over the OS: systemd units, helper, watchdog, updater, configs |
| `install-system.sh` | Installs a bundle's system files. Shared by the image build, the installer and the updater |
| `image/` | pi-gen custom stage and local image build |
| `tools/` | Bundle packaging (pinned and verified go-librespot), installer, icon generator |
| `dev/` | Mock player, dev runner, arm64 container test |

On the device:

| Path | What |
|---|---|
| `/opt/leafspeaker/current` → `releases/<ver>` | Running version |
| `/etc/leafspeaker/leafspeaker.conf` | System config (update repo, port, hotspot) |
| `/var/lib/leafspeaker/settings.json` | Speaker settings (from the UI) |
| `/var/lib/leafspeaker/librespot/` | go-librespot config + stored Spotify credentials |
| `journalctl -u leafd -u go-librespot -u leaf-netwatch -f` | Logs |

## HTTP API

| Method | Path | |
|---|---|---|
| GET | `/api/info` | Version, network, update status, device name |
| GET | `/api/player/status` | Current track, position, volume, shuffle/repeat (`active: false` when idle) |
| GET | `/api/player/queue` | Up next |
| POST | `/api/player/{playpause,play,pause,next,prev}` | Transport |
| POST | `/api/player/seek` `{position}` · `/api/player/volume` `{volume, relative?}` | |
| POST | `/api/player/{shuffle,repeat_context,repeat_track}` `{value}` | |
| WS | `/api/events` | Live player events (go-librespot format) + `leaf_info` / `leaf_player` |
| GET/POST | `/api/settings` | Read / change settings (POST needs auth if a password is set) |
| GET/POST | `/api/wifi/networks`, `/api/wifi/connect` | Wi-Fi |
| GET/POST | `/api/update`, `/api/update/check`, `/api/update/apply` | Updates |
| POST | `/api/system/{reboot,poweroff,restart-player,forget-spotify}` | System |

## Troubleshooting

- **Not in Spotify's device list:** the phone and the speaker must be on the same network,
  and the router must allow mDNS (turn off "client/AP isolation").
- **Dropouts:** Wi-Fi power saving is already off. Try *Streaming quality → High (160)*,
  or move the Pi closer to the router. The Pi 3B+'s jack is noisy, so a USB DAC or HAT sounds much better.
- **Can't open leafspeaker.local:** use the IP shown on the router or on the HDMI console.
  Windows needs Bonjour/mDNS; Android supports `.local` on recent versions.
- **Reset Wi-Fi:** remove the speaker's networks with
  `sudo nmcli connection delete <name>`, or let it sit with the router off: the setup hotspot
  comes back after 90 s.

## Credits & licence

Playback by [go-librespot](https://github.com/devgianlu/go-librespot) (GPL-3.0), bundled unmodified.
Icons: Material Symbols (Apache-2.0). LeafSpeaker is not affiliated with Spotify.
