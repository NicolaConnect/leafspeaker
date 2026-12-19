"""leafd — the LeafSpeaker control daemon.

Serves the web UI, proxies the go-librespot HTTP API, relays player events
over a WebSocket and exposes a small, authenticated system-management API
(Wi-Fi, audio output, updates, reboot).
"""

__all__ = ["__version__"]

__version__ = "0.1.0"
