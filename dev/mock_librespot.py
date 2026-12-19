"""A tiny stand-in for go-librespot's HTTP API, for UI development without a Pi.

Run:  python dev/mock_librespot.py   (listens on 127.0.0.1:3678)
"""

from __future__ import annotations

import asyncio
import json
import time

from aiohttp import web

TRACKS = [
    ("Morning Canopy", ["Fern & Moss"], "Understory", "#3f8f4f", "#c7e8a0", 214_000),
    ("Chlorophyll", ["Lumen Grove", "Ivy Lane"], "Photosynthesis", "#1f5f7a", "#9fd8e8", 187_000),
    ("Autumn Static", ["Rust Collective"], "Deciduous", "#9a4a1c", "#f2c27a", 243_000),
    ("Night Bloom", ["Velvet Petal"], "Nocturne Garden", "#4b2a6e", "#e0a8f0", 199_000),
]


class Player:
    def __init__(self) -> None:
        self.index = 0
        self.paused = False
        self.volume = 60
        self.shuffle = False
        self.repeat_context = False
        self.repeat_track = False
        self.started = time.monotonic()
        self.offset = 0
        self.clients: set[web.WebSocketResponse] = set()

    @property
    def position(self) -> int:
        if self.paused:
            return self.offset
        return self.offset + int((time.monotonic() - self.started) * 1000)

    def track(self, i: int | None = None) -> dict:
        i = self.index if i is None else i % len(TRACKS)
        name, artists, album, *_c, dur = TRACKS[i]
        return {
            "uri": f"spotify:track:mock{i}", "name": name, "artist_names": artists,
            "artist_uris": [], "album_name": album, "album_uri": f"spotify:album:mock{i}",
            "album_cover_url": f"http://127.0.0.1:3678/cover/{i}.svg",
            "position": min(self.position, dur), "duration": dur, "release_date": "2026",
            "track_number": 1, "disc_number": 1, "format": "OGG_VORBIS_320", "codec": "vorbis",
            "bitrate": 320000, "sample_rate": 44100, "bit_depth": 16,
        }

    def status(self) -> dict:
        return {
            "username": "leaf-dev", "device_id": "0" * 40, "device_type": "SPEAKER",
            "device_name": "LeafSpeaker", "play_origin": "your_library", "play_origin_device_id": None,
            "context_uri": "spotify:playlist:mock", "context_name": "Green Room",
            "stopped": False, "paused": self.paused, "buffering": False,
            "volume": self.volume, "volume_steps": 100,
            "repeat_context": self.repeat_context, "repeat_track": self.repeat_track,
            "shuffle_context": self.shuffle, "track": self.track(), "next_track": self.track(self.index + 1),
        }

    def seek(self, pos: int) -> None:
        self.offset = max(0, pos)
        self.started = time.monotonic()

    async def emit(self, type_: str, data: dict | None = None) -> None:
        msg = json.dumps({"type": type_, "data": data or {}})
        for ws in list(self.clients):
            try:
                await ws.send_str(msg)
            except (ConnectionResetError, RuntimeError):
                self.clients.discard(ws)

    async def skip(self, step: int) -> None:
        self.index = (self.index + step) % len(TRACKS)
        self.seek(0)
        t = self.track()
        await self.emit("metadata", {k: t[k] for k in ("uri", "name", "artist_names", "album_name",
                                                         "album_cover_url", "position", "duration")})
        await self.emit("playing", {"uri": t["uri"]})


P = Player()


async def status(_r):
    return web.json_response(P.status())


async def action(request: web.Request):
    path = request.match_info["path"]
    body = await request.json() if request.can_read_body else {}
    if path in ("playpause", "pause", "resume"):
        want_pause = {"playpause": not P.paused, "pause": True, "resume": False}[path]
        if want_pause != P.paused:
            P.offset, P.paused = P.position, want_pause
            P.started = time.monotonic()
        await P.emit("paused" if P.paused else "playing", {"uri": P.track()["uri"]})
    elif path == "next":
        await P.skip(1)
    elif path == "prev":
        await P.skip(0 if P.position > 3000 else -1)
    elif path == "seek":
        P.seek(int(body["position"]))
        await P.emit("seek", {"position": P.position, "duration": P.track()["duration"]})
    elif path == "volume":
        v = int(body["volume"]) + (P.volume if body.get("relative") else 0)
        P.volume = max(0, min(100, v))
        await P.emit("volume", {"value": P.volume, "max": 100})
    elif path == "shuffle_context":
        P.shuffle = bool(body["shuffle_context"])
        await P.emit("shuffle_context", {"value": P.shuffle})
    elif path == "repeat_context":
        P.repeat_context = bool(body["repeat_context"])
        await P.emit("repeat_context", {"value": P.repeat_context})
    elif path == "repeat_track":
        P.repeat_track = bool(body["repeat_track"])
        await P.emit("repeat_track", {"value": P.repeat_track})
    else:
        return web.json_response({"error": "unknown"}, status=404)
    return web.Response(status=200)


async def queue(_r):
    return web.json_response({
        "prev_tracks": [], "track": {"uri": P.track()["uri"], "provider": "context", "track": P.track()},
        "next_tracks": [{"uri": f"spotify:track:mock{i}", "provider": "context", "track": P.track(i)}
                        for i in range(P.index + 1, P.index + 4)],
    })


async def set_name(_r):
    return web.Response(status=200)


async def cover(request: web.Request):
    i = int(request.match_info["i"]) % len(TRACKS)
    _, _, album, c1, c2, _ = TRACKS[i]
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 640">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c2}"/>
<stop offset="1" stop-color="{c1}"/></linearGradient></defs>
<rect width="640" height="640" fill="url(#g)"/>
<circle cx="470" cy="180" r="120" fill="{c2}" opacity=".55"/>
<path d="M120 520 C 200 300, 380 260, 520 140 C 470 330, 330 470, 120 520 Z" fill="{c1}" opacity=".85"/>
<text x="48" y="600" font-family="sans-serif" font-size="44" font-weight="700" fill="#fff" opacity=".9">{album}</text>
</svg>"""
    return web.Response(text=svg, content_type="image/svg+xml")


async def events(request: web.Request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    P.clients.add(ws)
    async for _ in ws:
        pass
    P.clients.discard(ws)
    return ws


async def auto_advance(_app):
    async def loop():
        while True:
            await asyncio.sleep(1)
            if not P.paused and P.position >= P.track()["duration"]:
                await P.skip(0 if P.repeat_track else 1)
    task = asyncio.create_task(loop())
    yield
    task.cancel()


def main() -> None:
    app = web.Application()
    app.router.add_get("/status", status)
    app.router.add_get("/player/queue", queue)
    app.router.add_post("/player/{path}", action)
    app.router.add_post("/set_device_name", set_name)
    app.router.add_get("/cover/{i}.svg", cover)
    app.router.add_get("/events", events)
    app.cleanup_ctx.append(auto_advance)
    web.run_app(app, host="127.0.0.1", port=3678)


if __name__ == "__main__":
    main()
