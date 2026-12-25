"""Private Web Push subscriptions and optional outbound JSON webhook."""

import base64
import hashlib
import json
import threading
import time
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from collect import load, save


class Direct(requests.Session):
    def post(self, url, **kwargs):
        return super().post(url, **kwargs, allow_redirects=False)


def validate(sub):
    url = urlsplit(sub["endpoint"])
    if (
        url.scheme != "https"
        or url.netloc
        not in (
            "fcm.googleapis.com",
            "updates.push.services.mozilla.com",
            "web.push.apple.com",
        )
        or len(url.path) < 10
    ):
        raise ValueError("Unsupported push provider")
    for key, size in (("p256dh", 65), ("auth", 16)):
        if len(base64.urlsafe_b64decode(sub["keys"][key] + "==")) != size:
            raise ValueError("Bad key")


def push_contact(contact):
    # py-vapid validates HTTPS subjects as bare origins. Keep older configs
    # containing a profile URL working without sending its path or query.
    url = urlsplit(contact)
    if url.scheme == "https" and url.hostname:
        return f"https://{url.hostname}"
    return contact


class Alerts:
    def __init__(self, root, cfg):
        self.path = root / "push.json"
        self.cfg = cfg
        self.lock = threading.Lock()
        self.data = load(self.path, {"devices": {}, "sent": {}})
        self.key = Vapid.from_file(str(root / "push.pem"))
        point = self.key.public_key.public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )
        self.public = base64.urlsafe_b64encode(point).decode().rstrip("=")
        self.failed = False

    def subscribe(self, sub, remove=False):
        validate(sub)
        with self.lock:
            devices = self.data["devices"]
            if remove:
                devices.pop(sub["endpoint"], None)
            else:
                if len(devices) >= 20 and sub["endpoint"] not in devices:
                    raise ValueError("Too many devices")
                devices[sub["endpoint"]] = sub
            save(self.path, self.data)

    def send(self, sub, alert):
        if sub is None:
            response = Direct().post(self.cfg["webhook"], json=alert, timeout=10)
        else:
            response = webpush(
                subscription_info=sub,
                data=json.dumps(alert),
                timeout=10,
                ttl=3600,
                vapid_private_key=self.key,
                requests_session=Direct(),
                vapid_claims={"sub": push_contact(self.cfg.get("contact", ""))},
            )
        if not 200 <= response.status_code < 300:
            raise ValueError("Delivery failed")

    def dispatch(self, month, alerts):
        with self.lock:
            targets = dict(self.data["devices"])
        if self.cfg.get("webhook"):
            targets["webhook"] = None
        now = time.time()
        sent = self.data["sent"]
        self.failed = False
        for endpoint, sub in targets.items():
            tag = hashlib.sha256(endpoint.encode()).hexdigest()
            for alert in alerts:
                ident = f"{month}/{tag}/{alert['key']}"
                interval = 21600 if ident.endswith(("/hour", "/day")) else 32 * 86400
                if now - sent.get(ident, 0) < interval:
                    continue
                try:
                    self.send(sub, alert)
                except WebPushException as exc:
                    if exc.response is not None and exc.response.status_code in (
                        404,
                        410,
                    ):
                        self.subscribe(sub, remove=True)
                    else:
                        self.failed = True
                    break
                except Exception:  # noqa: BLE001 - isolate delivery errors per destination
                    self.failed = True
                    break
                with self.lock:
                    sent[ident] = now
                    save(self.path, self.data)
