"""Entry point: ``python3 -m leafd [--write-librespot-config]``."""

from __future__ import annotations

import argparse
import logging
import sys

from aiohttp import web

from . import config
from .server import App
from .settings import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="leafd", description="LeafSpeaker control daemon")
    parser.add_argument("--write-librespot-config", action="store_true",
                        help="write go-librespot config.yml from settings and exit")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    cfg = config.load()

    if args.write_librespot_config:
        Settings(cfg.state_dir, cfg.librespot_config_dir).write_librespot_config()
        return 0

    app = App(cfg).build()
    logging.getLogger("leafd").info("LeafSpeaker %s listening on %s:%s", cfg.version, cfg.host, cfg.port)
    web.run_app(app, host=cfg.host, port=cfg.port, print=None, access_log=None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
