"""Persistent speaker settings and go-librespot config rendering."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from pathlib import Path
from typing import Any

BITRATES = (96, 160, 320)

# Overlays a user may pick for an I2S DAC HAT. "none" keeps the on-board jack/HDMI.
DAC_OVERLAYS = {
    "none": "On-board audio (3.5 mm jack / HDMI)",
    "hifiberry-dac": "HiFiBerry DAC / pHAT DAC",
    "hifiberry-dacplus-std": "HiFiBerry DAC+ / DAC2 HD",
    "iqaudio-dacplus": "IQaudio / RPi DAC+ / DAC Pro",
    "allo-boss-dac-pcm512x-audio": "Allo Boss DAC",
    "justboom-dac": "JustBoom DAC",
}

DEFAULTS: dict[str, Any] = {
    "device_name": "LeafSpeaker",
    "bitrate": 320,
    "audio_device": "default",
    "initial_volume": 60,
    "normalisation": True,
    "autoplay": True,
    "dac_overlay": "none",
    "auto_update": True,
    "setup_complete": False,
}

# Keys a client may change through the settings API.
PUBLIC_KEYS = tuple(DEFAULTS.keys() - {"setup_complete"})

# Changing these requires go-librespot to restart.
RESTART_KEYS = {"bitrate", "audio_device", "initial_volume", "normalisation", "autoplay"}


class SettingsError(ValueError):
    pass


def _atomic_write(path: Path, data: str, mode: int = 0o640) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def validate(changes: dict[str, Any]) -> dict[str, Any]:
    """Return a cleaned copy of ``changes`` or raise SettingsError."""
    clean: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in PUBLIC_KEYS:
            raise SettingsError(f"unknown setting: {key}")
        if key == "device_name":
            if not isinstance(value, str):
                raise SettingsError("device_name must be a string")
            value = " ".join(value.split())
            if not 1 <= len(value) <= 48:
                raise SettingsError("device_name must be 1-48 characters")
        elif key == "bitrate":
            if value not in BITRATES:
                raise SettingsError(f"bitrate must be one of {BITRATES}")
        elif key == "initial_volume":
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 100:
                raise SettingsError("initial_volume must be an integer 0-100")
        elif key in ("normalisation", "autoplay", "auto_update"):
            if not isinstance(value, bool):
                raise SettingsError(f"{key} must be a boolean")
        elif key == "audio_device":
            if not isinstance(value, str) or not value or len(value) > 96 or any(
                c in value for c in "\n\r\"'\\"
            ):
                raise SettingsError("invalid audio_device")
        elif key == "dac_overlay":
            if value not in DAC_OVERLAYS:
                raise SettingsError("unknown dac_overlay")
        clean[key] = value
    return clean


class Settings:
    def __init__(self, state_dir: Path, librespot_dir: Path):
        self.path = state_dir / "settings.json"
        self.librespot_dir = librespot_dir
        self.flag_auto_update = state_dir / "auto-update"
        self._data: dict[str, Any] = {}
        self.load()

    # -- persistence -----------------------------------------------------
    def load(self) -> None:
        data: dict[str, Any] = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        merged = dict(DEFAULTS)
        merged.update({k: v for k, v in data.items() if k in DEFAULTS})
        merged["password_hash"] = data.get("password_hash")
        merged["cookie_secret"] = data.get("cookie_secret") or secrets.token_hex(32)
        self._data = merged
        if data != merged:
            self.save()

    def save(self) -> None:
        _atomic_write(self.path, json.dumps(self._data, indent=2, sort_keys=True), 0o600)
        _atomic_write(self.flag_auto_update, "1\n" if self._data["auto_update"] else "0\n", 0o644)

    # -- accessors -------------------------------------------------------
    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def public(self) -> dict[str, Any]:
        out = {k: self._data[k] for k in DEFAULTS}
        out["password_set"] = bool(self._data.get("password_hash"))
        return out

    def update(self, changes: dict[str, Any]) -> set[str]:
        """Apply validated changes; return the set of keys that actually changed."""
        clean = validate(changes)
        changed = {k for k, v in clean.items() if self._data.get(k) != v}
        self._data.update(clean)
        if changed:
            self.save()
        return changed

    def set_internal(self, key: str, value: Any) -> None:
        self._data[key] = value
        self.save()

    # -- go-librespot ----------------------------------------------------
    def render_librespot_config(self) -> str:
        d = self._data
        q = lambda s: json.dumps(s, ensure_ascii=False)  # JSON strings are valid YAML
        lines = [
            "# Generated by leafd — edits will be overwritten.",
            f"device_name: {q(d['device_name'])}",
            "device_type: speaker",
            "zeroconf_enabled: true",
            "zeroconf_backend: avahi",
            "credentials:",
            "  type: zeroconf",
            "  zeroconf:",
            "    persist_credentials: true",
            "server:",
            "  enabled: true",
            "  address: 127.0.0.1",
            "  port: 3678",
            "  image_size: large",
            "audio_backend: alsa",
            f"audio_device: {q(d['audio_device'])}",
            f"bitrate: {int(d['bitrate'])}",
            "volume_steps: 100",
            f"initial_volume: {int(d['initial_volume'])}",
            f"normalisation_disabled: {'false' if d['normalisation'] else 'true'}",
            f"disable_autoplay: {'false' if d['autoplay'] else 'true'}",
            "log_disable_timestamp: true",
            "",
        ]
        return "\n".join(lines)

    def write_librespot_config(self) -> bool:
        """Write config.yml; return True if its content changed."""
        path = self.librespot_dir / "config.yml"
        new = self.render_librespot_config()
        try:
            if path.read_text(encoding="utf-8") == new:
                return False
        except OSError:
            pass
        _atomic_write(path, new, 0o644)
        return True
