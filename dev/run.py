"""Start the mock player and leafd together for local UI development.

    python dev/run.py        → open http://127.0.0.1:8080
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "dev" / "state"


def main() -> int:
    env = dict(os.environ)
    env.update({
        "LEAF_DEV": "1",
        "LEAF_CONF": str(ROOT / "dev" / "none.conf"),
        "LEAF_ROOT": str(ROOT),
        "LEAF_STATE_DIR": str(STATE),
        "LEAF_RUN_DIR": str(STATE / "run"),
        "LEAF_HOST": "127.0.0.1",
        "LEAF_PORT": env.get("LEAF_PORT", "8080"),
    })
    mock = subprocess.Popen([sys.executable, str(ROOT / "dev" / "mock_librespot.py")], cwd=ROOT)
    try:
        return subprocess.call([sys.executable, "-m", "leafd", "-v"], cwd=ROOT, env=env)
    except KeyboardInterrupt:
        return 0
    finally:
        mock.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
