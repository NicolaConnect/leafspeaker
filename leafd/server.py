"""aiohttp application: static web UI + JSON API + event WebSocket."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Awaitable, Callable

from aiohttp import web

from . import auth
from .config import Config
from .librespot import Librespot
from .settings import DAC_OVERLAYS, RESTART_KEYS, Settings, SettingsError
from .system import HelperError, System

log = logging.getLogger("leafd")

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]

# action -> (method, upstream path, body builder)
PLAYER_ACTIONS: dict[str, tuple[str, str, Callable[[dict], Any] | None]] = {
    "playpause": ("POST", "/player/playpause", None),
    "play": ("POST", "/player/resume", None),
    "pause": ("POST", "/player/pause", None),
    "next": ("POST", "/player/next", None),
    "prev": ("POST", "/player/prev", None),
    "seek": ("POST", "/player/seek", lambda b: {"position": int(b["position"])}),
    "volume": ("POST", "/player/volume", lambda b: {"volume": int(b["volume"]), "relative": bool(b.get("relative", False))}),
    "shuffle": ("POST", "/player/shuffle_context", lambda b: {"shuffle_context": bool(b["value"])}),
    "repeat_context": ("POST", "/player/repeat_context", lambda b: {"repeat_context": bool(b["value"])}),
    "repeat_track": ("POST", "/player/repeat_track", lambda b: {"repeat_track": bool(b["value"])}),
}

CAPTIVE_PROBES = {
    "/generate_204", "/gen_204", "/hotspot-detect.html", "/library/test/success.html",
    "/ncsi.txt", "/connecttest.txt", "/redirect", "/canonical.html", "/success.txt",
}


def _json(data: Any, status: int = 200) -> web.Response:
    return web.json_response(data, status=status)


def _err(status: int, code: str, message: str = "") -> web.Response:
    return _json({"error": code, "message": message or code}, status)


class App:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.settings = Settings(cfg.state_dir, cfg.librespot_config_dir)
        self.system = System(cfg)
        self.player = Librespot(cfg.librespot_url, allow_local_covers=cfg.dev)
        self.throttle = auth.LoginThrottle()
        self._watch_task: asyncio.Task | None = None
        self._last_info = ""

    # -- auth helpers ---------------------------------------------------------
    def is_authed(self, request: web.Request) -> bool:
        pw = self.settings["password_hash"]
        if not pw:
            return True  # no password configured: LAN is trusted
        return auth.check_token(request.cookies.get(auth.COOKIE), self.settings["cookie_secret"], pw)

    def require_auth(self, handler: Handler) -> Handler:
        async def wrapped(request: web.Request) -> web.StreamResponse:
            if not self.is_authed(request):
                return _err(401, "auth_required", "Sign in to change speaker settings.")
            return await handler(request)
        return wrapped

    # -- middleware ------------------------------------------------------------
    @web.middleware
    async def captive_portal(self, request: web.Request, handler: Handler) -> web.StreamResponse:
        net = self.system.network()
        if net.get("mode") == "hotspot":
            host = (request.host or "").split(":")[0].lower()
            ours = {self.cfg.hotspot_ip, "localhost", "127.0.0.1", "leafspeaker.local"}
            if request.path in CAPTIVE_PROBES or (host and host not in ours and not host.endswith(".local")):
                raise web.HTTPFound(f"http://{self.cfg.hotspot_ip}/#/setup")
        return await handler(request)

    @web.middleware
    async def security_headers(self, request: web.Request, handler: Handler) -> web.StreamResponse:
        resp = await handler(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        return resp

    # -- lifecycle -------------------------------------------------------------
    async def on_startup(self, _app: web.Application) -> None:
        await self.player.start()
        try:
            if self.settings.write_librespot_config() and not self.cfg.dev:
                await self.system.helper("restart-librespot")
        except (OSError, HelperError) as exc:
            log.warning("could not refresh go-librespot config: %s", exc)
        self._watch_task = asyncio.create_task(self._watch_info())

    async def on_cleanup(self, _app: web.Application) -> None:
        if self._watch_task:
            self._watch_task.cancel()
        await self.player.stop()

    async def _watch_info(self) -> None:
        """Push network / update changes to connected clients."""
        while True:
            try:
                snapshot = {"network": self.system.network(), "update": self.system.update_status()}
                encoded = json.dumps(snapshot, sort_keys=True)
                if encoded != self._last_info:
                    self._last_info = encoded
                    await self.player.broadcast({"type": "leaf_info", "data": snapshot})
            except Exception as exc:  # noqa: BLE001
                log.debug("watch: %s", exc)
            await asyncio.sleep(3)

    # -- general ---------------------------------------------------------------
    async def health(self, _r: web.Request) -> web.Response:
        return _json({"ok": True, "version": self.cfg.version, "player": self.player.online})

    async def info(self, request: web.Request) -> web.Response:
        data = self.system.info()
        data["device_name"] = self.settings["device_name"]
        data["setup_complete"] = self.settings["setup_complete"]
        data["password_set"] = bool(self.settings["password_hash"])
        data["authed"] = self.is_authed(request)
        data["player_online"] = self.player.online
        return _json(data)

    # -- player ----------------------------------------------------------------
    async def player_status(self, _r: web.Request) -> web.Response:
        status, data = await self.player.request("GET", "/status")
        if status == 204 or data is None:
            return _json({"active": False, "online": self.player.online or status == 204})
        if status != 200:
            return _json({"active": False, "online": False, "error": data}, 200)
        data["active"] = True
        data["online"] = True
        return _json(data)

    async def player_queue(self, _r: web.Request) -> web.Response:
        status, data = await self.player.request("GET", "/player/queue")
        if status == 204 or data is None:
            return _json({"prev_tracks": [], "track": None, "next_tracks": []})
        return _json(data, 200 if status == 200 else 502)

    async def player_action(self, request: web.Request) -> web.Response:
        action = request.match_info["action"]
        spec = PLAYER_ACTIONS.get(action)
        if not spec:
            return _err(404, "unknown_action")
        method, path, build = spec
        body = None
        if build:
            try:
                body = build(await request.json())
            except (ValueError, KeyError, TypeError):
                return _err(400, "bad_request", "Invalid body.")
        status, data = await self.player.request(method, path, body)
        if status >= 400:
            return _json({"error": "player_error", "detail": data}, 502 if status != 503 else 503)
        return _json({"ok": True})

    async def cover(self, request: web.Request) -> web.StreamResponse:
        res = await self.player.cover(request.query.get("u", ""))
        if not res:
            return _err(404, "not_found")
        data, ctype = res
        return web.Response(body=data, content_type=ctype.split(";")[0],
                            headers={"Cache-Control": "public, max-age=86400"})

    async def events(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25)
        await ws.prepare(request)
        self.player.clients.add(ws)
        await ws.send_json({"type": "leaf_player", "data": {"online": self.player.online}})
        try:
            async for _ in ws:
                pass  # clients don't send anything meaningful
        finally:
            self.player.clients.discard(ws)
        return ws

    # -- settings --------------------------------------------------------------
    async def get_settings(self, _r: web.Request) -> web.Response:
        data = self.settings.public()
        data["dac_overlays"] = DAC_OVERLAYS
        data["audio_devices"] = await self.system.audio_devices()
        return _json(data)

    async def post_settings(self, request: web.Request) -> web.Response:
        try:
            changes = await request.json()
            if not isinstance(changes, dict):
                raise ValueError
            changed = self.settings.update(changes)
        except SettingsError as exc:
            return _err(400, "invalid_setting", str(exc))
        except ValueError:
            return _err(400, "bad_request")
        result = await self._apply(changed)
        return _json({"ok": True, "changed": sorted(changed), **result, "settings": self.settings.public()})

    async def _apply(self, changed: set[str]) -> dict[str, Any]:
        out: dict[str, Any] = {"reboot_required": False}
        if not changed:
            return out
        self.settings.write_librespot_config()
        try:
            if "device_name" in changed:
                await self.player.request("POST", "/set_device_name", {"name": self.settings["device_name"]})
            if changed & RESTART_KEYS:
                await self.system.helper("restart-librespot")
            if "dac_overlay" in changed:
                await self.system.helper("set-dac", self.settings["dac_overlay"])
                out["reboot_required"] = True
        except HelperError as exc:
            out["warning"] = str(exc)
        return out

    # -- setup & auth ----------------------------------------------------------
    async def setup(self, request: web.Request) -> web.Response:
        if self.settings["setup_complete"] and not self.is_authed(request):
            return _err(401, "auth_required")
        try:
            body = await request.json()
            changes = {"device_name": body.get("device_name", self.settings["device_name"])}
            changed = self.settings.update(changes)
        except SettingsError as exc:
            return _err(400, "invalid_setting", str(exc))
        except (ValueError, AttributeError):
            return _err(400, "bad_request")
        password = body.get("password") or ""
        resp_extra: dict[str, Any] = {}
        if password:
            if len(password) < 6:
                return _err(400, "weak_password", "Use at least 6 characters.")
            self.settings.set_internal("password_hash", auth.hash_password(password))
        self.settings.set_internal("setup_complete", True)
        resp_extra.update(await self._apply(changed))
        resp = _json({"ok": True, **resp_extra})
        if password:
            self._set_cookie(resp)
        return resp

    def _set_cookie(self, resp: web.Response) -> None:
        token = auth.make_token(self.settings["cookie_secret"], self.settings["password_hash"])
        resp.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_TTL, httponly=True,
                        samesite="Strict", path="/")

    async def login(self, request: web.Request) -> web.Response:
        client = request.remote or "?"
        if self.throttle.blocked(client):
            return _err(429, "too_many_attempts", "Too many attempts. Try again in a few minutes.")
        try:
            password = (await request.json()).get("password", "")
        except (ValueError, AttributeError):
            return _err(400, "bad_request")
        if not auth.verify_password(password, self.settings["password_hash"]):
            self.throttle.fail(client)
            await asyncio.sleep(0.8)
            return _err(401, "wrong_password", "Wrong password.")
        self.throttle.reset(client)
        resp = _json({"ok": True})
        self._set_cookie(resp)
        return resp

    async def logout(self, _r: web.Request) -> web.Response:
        resp = _json({"ok": True})
        resp.del_cookie(auth.COOKIE, path="/")
        return resp

    async def set_password(self, request: web.Request) -> web.Response:
        try:
            password = (await request.json()).get("password") or ""
        except (ValueError, AttributeError):
            return _err(400, "bad_request")
        if password == "":
            self.settings.set_internal("password_hash", None)
            return _json({"ok": True, "password_set": False})
        if len(password) < 6:
            return _err(400, "weak_password", "Use at least 6 characters.")
        self.settings.set_internal("password_hash", auth.hash_password(password))
        resp = _json({"ok": True, "password_set": True})
        self._set_cookie(resp)
        return resp

    # -- Wi-Fi -----------------------------------------------------------------
    async def wifi_scan(self, _r: web.Request) -> web.Response:
        try:
            return _json({"networks": await self.system.helper_json("wifi-scan", timeout=30)})
        except HelperError as exc:
            return _err(500, "scan_failed", str(exc))

    async def wifi_connect(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
            ssid = str(body["ssid"])
            password = str(body.get("password") or "")
        except (ValueError, KeyError, TypeError):
            return _err(400, "bad_request")
        if not 1 <= len(ssid.encode()) <= 32 or len(password) > 63 or "\n" in password:
            return _err(400, "bad_request", "Invalid network name or password.")

        if self.system.network().get("mode") == "hotspot":
            # The phone talking to us is on our hotspot and is about to lose it:
            # answer first, then switch networks in the background.
            async def later() -> None:
                await asyncio.sleep(1.5)
                try:
                    await self.system.helper("wifi-connect", ssid, stdin=password, timeout=90)
                except HelperError as exc:
                    log.warning("wifi-connect failed: %s", exc)
            asyncio.create_task(later())
            return _json({"ok": True, "pending": True})
        try:
            result = await self.system.helper_json("wifi-connect", ssid, stdin=password, timeout=90)
        except HelperError as exc:
            return _err(502, "connect_failed", str(exc))
        return _json(result or {"ok": True})

    # -- updates & system ---------------------------------------------------------
    async def update_status(self, _r: web.Request) -> web.Response:
        return _json(self.system.update_status())

    async def update_check(self, _r: web.Request) -> web.Response:
        try:
            await self.system.helper("update-check", timeout=60)
        except HelperError as exc:
            return _err(502, "check_failed", str(exc))
        return _json(self.system.update_status())

    async def update_apply(self, _r: web.Request) -> web.Response:
        try:
            await self.system.helper("update-apply")
        except HelperError as exc:
            return _err(502, "apply_failed", str(exc))
        return _json({"ok": True})

    async def system_action(self, request: web.Request) -> web.Response:
        action = request.match_info["action"]
        mapping = {"reboot": "reboot", "poweroff": "poweroff", "restart-player": "restart-librespot",
                   "forget-spotify": "forget-spotify"}
        if action not in mapping:
            return _err(404, "unknown_action")
        try:
            await self.system.helper(mapping[action])
        except HelperError as exc:
            return _err(502, "failed", str(exc))
        return _json({"ok": True})

    # -- static ----------------------------------------------------------------
    async def index(self, _r: web.Request) -> web.StreamResponse:
        return web.FileResponse(self.cfg.web_dir / "index.html", headers={"Cache-Control": "no-cache"})

    def build(self) -> web.Application:
        app = web.Application(middlewares=[self.security_headers, self.captive_portal],
                              client_max_size=64 * 1024)
        a = self.require_auth
        r = app.router
        r.add_get("/api/health", self.health)
        r.add_get("/api/info", self.info)
        r.add_get("/api/events", self.events)
        r.add_get("/api/cover", self.cover)
        r.add_get("/api/player/status", self.player_status)
        r.add_get("/api/player/queue", self.player_queue)
        r.add_post("/api/player/{action}", self.player_action)
        r.add_get("/api/settings", self.get_settings)
        r.add_post("/api/settings", a(self.post_settings))
        r.add_post("/api/setup", self.setup)
        r.add_post("/api/auth/login", self.login)
        r.add_post("/api/auth/logout", self.logout)
        r.add_post("/api/auth/password", a(self.set_password))
        r.add_get("/api/wifi/networks", a(self.wifi_scan))
        r.add_post("/api/wifi/connect", a(self.wifi_connect))
        r.add_get("/api/update", self.update_status)
        r.add_post("/api/update/check", a(self.update_check))
        r.add_post("/api/update/apply", a(self.update_apply))
        r.add_post("/api/system/{action}", a(self.system_action))
        r.add_get("/", self.index)
        r.add_static("/", self.cfg.web_dir, show_index=False, follow_symlinks=False)
        app.on_startup.append(self.on_startup)
        app.on_cleanup.append(self.on_cleanup)
        return app
