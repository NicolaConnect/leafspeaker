"""go-librespot API client and event fan-out hub."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import OrderedDict
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

log = logging.getLogger("leafd.librespot")

COVER_HOSTS = ("i.scdn.co", "mosaic.scdn.co", "image-cdn-ak.spotifycdn.com", "image-cdn-fa.spotifycdn.com")


class Librespot:
    def __init__(self, base_url: str, allow_local_covers: bool = False):
        self.base = base_url
        self.allow_local_covers = allow_local_covers  # dev mock serves its own covers
        self.session: aiohttp.ClientSession | None = None
        self.clients: set[web.WebSocketResponse] = set()
        self.online = False
        self._task: asyncio.Task | None = None
        self._covers: OrderedDict[str, tuple[bytes, str]] = OrderedDict()

    async def start(self) -> None:
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        self._task = asyncio.create_task(self._relay_forever())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        for ws in list(self.clients):
            await ws.close()
        if self.session:
            await self.session.close()

    # -- HTTP ---------------------------------------------------------------
    async def request(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        assert self.session
        kwargs: dict[str, Any] = {}
        if body is not None:
            kwargs["json"] = body
        try:
            async with self.session.request(method, f"{self.base}{path}", **kwargs) as resp:
                text = await resp.text()
                data = None
                if text:
                    try:
                        data = json.loads(text)
                    except ValueError:
                        data = {"message": text.strip()}
                return resp.status, data
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            return 503, {"error": "player_unavailable", "message": str(exc)}

    async def cover(self, url: str) -> tuple[bytes, str] | None:
        parts = urlsplit(url)
        local = self.allow_local_covers and url.startswith(self.base + "/")
        if not local and (parts.scheme != "https" or parts.hostname not in COVER_HOSTS):
            return None
        if url in self._covers:
            self._covers.move_to_end(url)
            return self._covers[url]
        assert self.session
        try:
            async with self.session.get(url) as resp:
                if resp.status != 200:
                    return None
                data = await resp.read()
                ctype = resp.headers.get("Content-Type", "image/jpeg")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return None
        if not ctype.startswith("image/") or len(data) > 2_000_000:
            return None
        self._covers[url] = (data, ctype)
        while len(self._covers) > 24:
            self._covers.popitem(last=False)
        return data, ctype

    # -- events ---------------------------------------------------------------
    async def broadcast(self, message: dict[str, Any]) -> None:
        payload = json.dumps(message)
        for ws in list(self.clients):
            try:
                await ws.send_str(payload)
            except (ConnectionResetError, RuntimeError):
                self.clients.discard(ws)

    async def _set_online(self, online: bool) -> None:
        if online != self.online:
            self.online = online
            await self.broadcast({"type": "leaf_player", "data": {"online": online}})

    async def _relay_forever(self) -> None:
        assert self.session
        ws_url = self.base.replace("http", "ws", 1) + "/events"
        delay = 1.0
        while True:
            try:
                async with self.session.ws_connect(ws_url, heartbeat=30, timeout=10) as ws:
                    log.info("connected to go-librespot events")
                    await self._set_online(True)
                    delay = 1.0
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            try:
                                event = json.loads(msg.data)
                            except ValueError:
                                continue
                            await self.broadcast(event)
                        elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                            break
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - keep relaying no matter what
                log.debug("event relay: %s", exc)
            await self._set_online(False)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 15.0)
