"""Host integration: privileged helper calls and read-only system info."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import socket
import time
from pathlib import Path
from typing import Any

from .config import Config

log = logging.getLogger("leafd.system")


class HelperError(RuntimeError):
    pass


class System:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._dev_net = {"mode": "client", "ssid": "Dev Wi-Fi", "signal": 72, "ip": "127.0.0.1"}

    # -- privileged helper -------------------------------------------------
    async def helper(self, *args: str, stdin: str | None = None, timeout: float = 60) -> str:
        """Run /usr/local/sbin/leaf-helper (via sudo) and return stdout."""
        if self.cfg.dev:
            return await self._dev_helper(args, stdin)
        proc = await asyncio.create_subprocess_exec(
            *self.cfg.helper, *args,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(stdin.encode() if stdin is not None else None), timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            raise HelperError(f"helper {args[0]} timed out")
        if proc.returncode != 0:
            msg = err.decode(errors="replace").strip() or f"exit {proc.returncode}"
            raise HelperError(msg)
        return out.decode(errors="replace")

    async def helper_json(self, *args: str, stdin: str | None = None, timeout: float = 60) -> Any:
        out = await self.helper(*args, stdin=stdin, timeout=timeout)
        try:
            return json.loads(out or "null")
        except ValueError as exc:
            raise HelperError(f"bad helper output: {exc}") from exc

    async def _dev_helper(self, args: tuple[str, ...], stdin: str | None) -> str:
        log.info("[dev] helper %s", " ".join(args))
        await asyncio.sleep(0.3)
        cmd = args[0]
        if cmd == "wifi-scan":
            return json.dumps([
                {"ssid": "Dev Wi-Fi", "signal": 72, "security": "WPA2", "known": True},
                {"ssid": "Neighbour 5G", "signal": 48, "security": "WPA2", "known": False},
                {"ssid": "Coffee Shop", "signal": 30, "security": "", "known": False},
            ])
        if cmd == "wifi-connect":
            self._dev_net["ssid"] = args[1]
            return json.dumps({"ok": True})
        if cmd == "update-check":
            path = self.cfg.run_dir / "update.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({
                "state": "up-to-date", "current": self.cfg.version, "latest": self.cfg.version,
                "available": False, "checked_at": int(time.time()), "message": "",
            }))
            return ""
        return ""

    # -- info ---------------------------------------------------------------
    def _read_json(self, name: str) -> dict[str, Any]:
        try:
            return json.loads((self.cfg.run_dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def network(self) -> dict[str, Any]:
        if self.cfg.dev:
            return dict(self._dev_net)
        net = self._read_json("net.json")
        net.setdefault("mode", "unknown")
        if not net.get("ip"):
            net["ip"] = _primary_ip()
        return net

    def update_status(self) -> dict[str, Any]:
        st = self._read_json("update.json")
        st.setdefault("state", "idle")
        st["current"] = self.cfg.version
        st["enabled"] = bool(self.cfg.update_repo) or self.cfg.dev
        return st

    def info(self) -> dict[str, Any]:
        return {
            "version": self.cfg.version,
            "hostname": socket.gethostname(),
            "uptime": _uptime(),
            "cpu_temp": _cpu_temp(),
            "model": _model(),
            "network": self.network(),
            "update": self.update_status(),
            "dev": self.cfg.dev,
        }

    async def audio_devices(self) -> list[dict[str, str]]:
        devices = [{"id": "default", "label": "System default"}]
        if self.cfg.dev:
            devices += [
                {"id": "plughw:CARD=Headphones,DEV=0", "label": "bcm2835 Headphones"},
                {"id": "plughw:CARD=vc4hdmi,DEV=0", "label": "vc4-hdmi"},
            ]
            return devices
        try:
            proc = await asyncio.create_subprocess_exec(
                "aplay", "-l", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
            )
            out, _ = await asyncio.wait_for(proc.communicate(), 10)
        except (OSError, asyncio.TimeoutError):
            return devices
        for line in out.decode(errors="replace").splitlines():
            m = re.match(r"card \d+: (\S+) \[([^\]]*)\], device (\d+): [^\[]*\[([^\]]*)\]", line)
            if m:
                card, card_name, dev, dev_name = m.groups()
                label = card_name if dev_name in card_name else f"{card_name} — {dev_name}"
                devices.append({"id": f"plughw:CARD={card},DEV={dev}", "label": label})
        return devices


def _primary_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET; no packet is sent for UDP connect
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def _uptime() -> float | None:
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _cpu_temp() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except (OSError, ValueError):
        return None


def _model() -> str:
    try:
        return Path("/proc/device-tree/model").read_text().rstrip("\x00").strip()
    except OSError:
        return ""
