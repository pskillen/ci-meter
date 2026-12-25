"""Loopback dashboard for one operator behind an authenticated reverse proxy."""

import argparse
import json
import logging
import os
import subprocess
import threading
import time
import tomllib
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from py_vapid import VapidException

from collect import Unavailable, load, refresh
from notify import Alerts
from usage import dashboard, warnings

WEB = Path(__file__).resolve().parent / "web"
MIME = {
    "index.html": "text/html",
    "style.css": "text/css",
    "app.js": "text/javascript",
    "sw.js": "text/javascript",
    "mark.svg": "image/svg+xml",
    "manifest.webmanifest": "application/manifest+json",
    "icon.png": "image/png",
}


def services(cfg):
    result = []
    for name, unit in cfg.get("local", {}).items():
        try:
            active = (
                subprocess.run(
                    ["systemctl", "--user", "is-active", "--", unit],
                    check=False,
                    capture_output=True,
                    timeout=3,
                ).returncode
                == 0
            )
        except (OSError, subprocess.TimeoutExpired):
            active = None
        result.append({"name": name, "active": active})
    return result


class Monitor:
    def __init__(self, root, cfg):
        self.root, self.cfg = root, cfg
        self.push = Alerts(root, cfg)
        self.busy = False
        self.error = None
        self.snapshot = {}
        self.wake = threading.Event()
        self.last = 0
        saved = load(root / "cache.json", None)
        if saved:
            self.publish(saved)

    def publish(self, state):
        data = dashboard(state, self.cfg, datetime.now(UTC))
        data.update(
            alerts=list(warnings(data["months"][0], self.cfg)), local=services(self.cfg)
        )
        self.snapshot = data

    def loop(self):
        while True:
            self.busy = True
            self.wake.clear()
            self.last = time.monotonic()
            try:
                refresh(self.cfg, self.root, self.publish)
                self.error = None
                self.push.dispatch(
                    self.snapshot["months"][0]["month"], self.snapshot["alerts"]
                )
            except Unavailable as e:
                self.error = str(e)
            except Exception as e:  # noqa: BLE001 - keep the last good snapshot on unexpected failures
                self.error = "Sync failed"
                logging.getLogger(__name__).error(
                    "Refresh failed (%s)", type(e).__name__
                )
            self.busy = False
            self.wake.wait(300)

    def status(self):
        return {
            **self.snapshot,
            "syncing": self.busy,
            "error": self.error,
            "pushKey": self.push.public,
            "webhook": bool(self.cfg.get("webhook")),
            "deliveryFailed": self.push.failed,
            "limits": self.cfg.get("limits", {}),
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def valid(self, write=False):
        host = self.headers.get("Host")
        origins = {
            f"{name}:{self.server.server_port}": "http"
            for name in ("localhost", "127.0.0.1")
        }
        if monitor.cfg.get("host"):
            origins[monitor.cfg["host"]] = "https"
        if host not in origins:
            return False
        if write:
            return (
                self.headers.get("Origin") == f"{origins[host]}://{host}"
                and self.headers.get("Content-Type") == "application/json"
                and self.headers.get("X-CI-Meter") == "1"
            )
        return True

    def reply(self, data, mime="application/json", status=200):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header(
            "Content-Type",
            mime + ("; charset=utf-8" if not mime.startswith("image/") else ""),
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.valid():
            return self.send_error(403)
        name = self.path.partition("?")[0][1:] or "index.html"
        if name == "api/status":
            return self.reply(monitor.status())
        if name in MIME:
            return self.reply((WEB / name).read_bytes(), MIME[name])
        self.send_error(404)

    def do_POST(self):
        if not self.valid(True):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 < size <= 4096:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/sync":
                if not monitor.busy and time.monotonic() - monitor.last >= 60:
                    monitor.wake.set()
                else:
                    return self.reply(
                        {"error": "Sync already requested. Try again in a minute."},
                        status=429,
                    )
            elif self.path in ("/api/subscribe", "/api/unsubscribe"):
                monitor.push.subscribe(data, self.path.endswith("/unsubscribe"))
            elif self.path == "/api/test":
                with monitor.push.lock:
                    sub = monitor.push.data["devices"].get(data["endpoint"])
                if sub is None:
                    raise ValueError
                monitor.push.send(
                    sub,
                    {"title": "CI Meter", "body": "Push notifications are working."},
                )
            else:
                return self.send_error(404)
        except VapidException:
            return self.reply(
                {"error": "Push signing failed. Check the server’s Web Push contact."},
                status=422,
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.reply(
                {"error": "Check the push subscription and try again."}, status=400
            )
        except Exception:  # noqa: BLE001 - never echo provider errors or credentials
            return self.reply({"error": "Push service unavailable."}, status=502)
        self.reply({"ok": True})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--port", default=8714, type=int)
    args = parser.parse_args()
    os.umask(0o077)
    config = tomllib.loads(args.config.read_text())
    args.state.mkdir(parents=True, exist_ok=True, mode=0o700)
    monitor = Monitor(args.state, config)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    threading.Thread(target=monitor.loop, daemon=True).start()
    server.serve_forever()
