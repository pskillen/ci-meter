import base64
import copy
import json
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import collect
from notify import Alerts, push_contact, validate
from usage import dashboard, runner, warnings

NOW = datetime(2026, 2, 5, 12, tzinfo=UTC)
CONFIG = {
    "personal": "dev",
    "orgs": ["tools"],
    "local": {"box": "local.service"},
    "contact": "https://example.org",
}


def run_row(owner, name, labels, machine):
    at = "2026-02-05T11:30:00Z"
    return {
        "repo": f"{owner}/{name}",
        "id": 123,
        "created": at,
        "status": "completed",
        "conclusion": "success",
        "name": "checks",
        "event": "push",
        "jobs": [
            {
                "name": "build",
                "labels": labels,
                "runner_name": machine,
                "status": "completed",
                "conclusion": "success",
                "started_at": at,
                "completed_at": "2026-02-05T11:31:01Z",
            }
        ],
    }


def state():
    return {
        "repos": {"dev/code": None, "tools/code": None},
        "errors": [],
        "at": NOW.isoformat(),
        "history": {
            "1": run_row("dev", "code", ["macos-14"], "host"),
            "2": run_row("tools", "code", ["self-hosted", "windows-latest"], "box"),
        },
        "plans": {"dev": "pro", "tools": "team"},
        "reports": {},
    }


class Accounting(unittest.TestCase):
    def test_fallback_mixed_runners_round_per_job(self):
        s = state()
        s["history"]["1"]["jobs"] *= 2
        p, o = dashboard(s, CONFIG, NOW)["months"][0]["accounts"]
        self.assertEqual((p["hosted"], p["covered"], p["credit"]), (4, 0.248, 18))
        self.assertEqual((o["hosted"], o["self"], o["local"], o["gross"]), (0, 2, 2, 0))
        self.assertEqual(o["repos"][0]["machines"]["box"]["jobs"], 1)
        self.assertEqual(runner({"labels": ["custom"]}, {}), ("unknown", 0))

    def test_reports_override_jobs_and_exclude_public(self):
        s = state()

        def line(name, qty, covered):
            return {
                "date": "2026-02-03",
                "repositoryName": name,
                "quantity": qty,
                "sku": "Linux",
                "grossAmount": qty * 0.006,
                "discountAmount": covered,
                "netAmount": qty * 0.006 - covered,
            }

        s["reports"]["dev/2026-02"] = {
            "at": "today",
            "items": [line("dev/code", 4000, 18), line("open", 5000, 30)],
        }
        view = dashboard(s, CONFIG, NOW)["months"][0]
        p, o = view["accounts"]
        self.assertEqual(
            (p["hosted"], p["net"], p["covered"], p["paid"]), (4000, 6, 18, 1000)
        )
        self.assertEqual(p["outside"][0]["hosted"], 5000)
        self.assertEqual(p["repos"][0]["days"][2]["hosted"], 4000)
        self.assertEqual(o["covered"], 0)
        self.assertEqual(
            [a["key"] for a in warnings(view, CONFIG)],
            ["dev/overage", "dev/code/month"],
        )

    def test_no_pooling_and_cost_order(self):
        s = state()
        s["history"]["1"]["jobs"] *= 200
        view, previous = dashboard(s, CONFIG, NOW)["months"]
        self.assertAlmostEqual(view["accounts"][0]["net"], 6.8)
        self.assertEqual(view["accounts"][1]["covered"], 0)
        self.assertEqual(previous["accounts"][0]["hosted"], 0)
        self.assertIn("dev/code/hour", [a["key"] for a in warnings(view, CONFIG)])

    def test_pagination(self):
        with patch(
            "collect.gh",
            side_effect=[
                {"total_count": 101, "jobs": [1] * 100},
                {"total_count": 101, "jobs": [2]},
            ],
        ) as api:
            self.assertEqual(
                list(collect.pages("path?filter=all", "jobs")), [1] * 100 + [2]
            )
            self.assertIn("&page=2", api.call_args.args[0])

    def test_cached_jobs_reused(self):
        s = state()
        for i, row in enumerate(s["history"].values(), 1):
            row.update(id=i, updated=row["created"])
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            collect.save(root / "cache.json", s)

            def api(url):
                if url == "user":
                    return {"login": "dev"}
                if url == "rate_limit":
                    return {"resources": {"core": {"remaining": 5000}}}
                if url.startswith("user/repos"):
                    return [
                        {
                            "full_name": k,
                            "owner": {"login": k.split("/")[0]},
                            "pushed_at": None,
                        }
                        for k in s["repos"]
                    ]
                return {"usageItems": []}

            with (
                patch("collect.datetime") as dates,
                patch("collect.gh", side_effect=api),
                patch("collect.runs") as runs,
                patch("collect.fetch_jobs") as jobs,
            ):
                dates.now.return_value = NOW
                runs.side_effect = lambda repo, *args: [
                    {k: v for k, v in r.items() if k != "jobs"}
                    for r in s["history"].values()
                    if r["repo"] == repo
                ]
                collect.refresh(CONFIG, root, lambda _: None)
                jobs.assert_not_called()


class Push(unittest.TestCase):
    def test_webhook_cooldown_is_durable(self):
        messages = []

        class Hook(BaseHTTPRequestHandler):
            def do_POST(self):
                messages.append(
                    json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                )
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        with (
            HTTPServer(("127.0.0.1", 0), Hook) as server,
            tempfile.TemporaryDirectory() as path,
        ):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cfg = dict(CONFIG, webhook=f"http://127.0.0.1:{server.server_port}/")
            alert = {"key": "dev/overage", "title": "Threshold", "body": "Check usage"}
            for _ in range(2):
                Alerts(Path(path), cfg).dispatch("2026-02", [alert])
            server.shutdown()
            self.assertEqual(messages, [alert])

    def test_normalize_contact(self):
        self.assertEqual(
            push_contact("https://example.org/u?x=1"), "https://example.org"
        )
        self.assertEqual(
            push_contact("mailto:ops@example.org"), "mailto:ops@example.org"
        )

    def test_push_restricts_targets_and_encrypts(self):
        def b64(raw):
            return base64.urlsafe_b64encode(raw).decode().rstrip("=")

        point = (
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        )
        sub = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/example",
            "keys": {"p256dh": b64(point), "auth": b64(b"a" * 16)},
        }
        with self.assertRaises(ValueError):
            validate(dict(sub, endpoint="https://localhost/fcm/send/example"))
        with (
            tempfile.TemporaryDirectory() as path,
            patch("requests.Session.post") as send,
        ):
            push = Alerts(
                Path(path), dict(CONFIG, contact="https://example.org/profile")
            )
            response = requests.Response()
            response.status_code = 201
            send.return_value = response
            push.subscribe(sub)
            push.send(copy.deepcopy(sub), {"body": "private project"})
            self.assertNotIn(b"private project", send.call_args.kwargs["data"])
            self.assertFalse(send.call_args.kwargs["allow_redirects"])
