"""Runtime paths and environment-driven configuration."""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_ROOT = PACKAGE_DIR.parent


def _read_shell_conf(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE shell-style file (comments and quotes allowed)."""
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        try:
            parts = shlex.split(value, comments=True)
        except ValueError:
            continue
        values[key] = parts[0] if parts else ""
    return values


@dataclass(frozen=True)
class Config:
    root: Path
    web_dir: Path
    state_dir: Path
    run_dir: Path
    librespot_url: str
    librespot_config_dir: Path
    host: str
    port: int
    helper: list[str]
    dev: bool
    update_repo: str
    hotspot_ip: str

    @property
    def version(self) -> str:
        try:
            return (self.root / "VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            return "0.0.0-dev"


def load() -> Config:
    conf_path = Path(os.environ.get("LEAF_CONF", "/etc/leafspeaker/leafspeaker.conf"))
    file_conf = _read_shell_conf(conf_path)

    def get(key: str, default: str) -> str:
        return os.environ.get(key) or file_conf.get(key) or default

    root = Path(get("LEAF_ROOT", str(DEFAULT_ROOT)))
    state_dir = Path(get("LEAF_STATE_DIR", "/var/lib/leafspeaker"))
    dev = get("LEAF_DEV", "0") == "1"
    helper = shlex.split(get("LEAF_HELPER", "sudo -n /usr/local/sbin/leaf-helper"))

    return Config(
        root=root,
        web_dir=Path(get("LEAF_WEB_DIR", str(root / "web"))),
        state_dir=state_dir,
        run_dir=Path(get("LEAF_RUN_DIR", "/run/leafspeaker")),
        librespot_url=get("LEAF_LIBRESPOT_URL", "http://127.0.0.1:3678").rstrip("/"),
        librespot_config_dir=Path(get("LEAF_LIBRESPOT_DIR", str(state_dir / "librespot"))),
        host=get("LEAF_HOST", "0.0.0.0"),
        port=int(get("LEAF_PORT", "80")),
        helper=helper,
        dev=dev,
        update_repo=get("LEAF_UPDATE_REPO", ""),
        hotspot_ip=get("LEAF_HOTSPOT_IP", "10.42.0.1"),
    )
