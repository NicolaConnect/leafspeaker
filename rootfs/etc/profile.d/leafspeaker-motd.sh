# Status banner for console / SSH logins.
if [ -n "$PS1" ] && command -v python3 >/dev/null 2>&1; then
  python3 - <<'PY' 2>/dev/null || true
import json, socket, pathlib
def rd(p):
    try: return json.loads(pathlib.Path(p).read_text())
    except Exception: return {}
net = rd("/run/leafspeaker/net.json")
ver = pathlib.Path("/opt/leafspeaker/current/VERSION").read_text().strip() if pathlib.Path("/opt/leafspeaker/current/VERSION").exists() else "?"
g, d, r = "\033[38;5;114m", "\033[2m", "\033[0m"
host = socket.gethostname()
print(f"\n  {g}🍃 LeafSpeaker {ver}{r}")
if net.get("mode") == "hotspot":
    print(f"  Setup mode: join Wi-Fi {g}{net.get('ssid','')}{r} and open http://10.42.0.1")
else:
    print(f"  Open {g}http://{host}.local{r}  {d}({net.get('ip','')}){r}")
print(f"  {d}Logs: journalctl -u leafd -u go-librespot -f{r}\n")
PY
fi
