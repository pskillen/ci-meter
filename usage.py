"""Keep billing figures and runner telemetry separate. All dates are UTC."""

import calendar
from collections import Counter
from datetime import datetime, timedelta
from math import ceil

from collect import accounts

CREDIT = {"free": 12, "pro": 18, "team": 18, "enterprise": 300, "enterprise cloud": 300}


def runner(job, local):
    labels = [s.lower() for s in job["labels"]]
    name = job.get("runner_name") or ""
    if name in local:
        return "local", 0
    if "self-hosted" in labels or (
        job.get("runner_group_name") in ("Default", "default") and name
    ):
        return "self", 0
    for label in labels:
        if label.startswith("ubuntu-"):
            return (
                "Linux",
                0.002 if "slim" in label else 0.005 if "arm" in label else 0.006,
            )
        if label.startswith("windows-"):
            return "Windows", 0.010
        if label.startswith("macos-"):
            return (
                "macOS",
                0.102 if "xlarge" in label else 0.077 if "large" in label else 0.062,
            )
    return "unknown", 0


def minutes(job, now):
    if not job.get("started_at") or job["conclusion"] == "skipped":
        return 0
    if not job.get("runner_name") and not job.get("runner_group_name"):
        return 0
    end = datetime.fromisoformat(job["completed_at"]) if job["completed_at"] else now
    return max(
        0, ceil((end - datetime.fromisoformat(job["started_at"])).total_seconds() / 60)
    )


def bucket():
    return {
        "hosted": 0,
        "self": 0,
        "local": 0,
        "unknown": 0,
        "paid": 0,
        "gross": 0,
        "net": 0,
        "covered": 0,
    }


def month_view(state, cfg, now, start):
    month = str(start)[:7]
    days = calendar.monthrange(start.year, start.month)[1]
    result = [
        account_view(state, cfg, now, owner, month, days) for owner in accounts(cfg)
    ]
    return {"month": month, "days": days, "accounts": result}


def account_view(state, cfg, now, owner, month, days):
    report = state["reports"].get(f"{owner}/{month}")
    plan = cfg.get("plans", {}).get(owner, state["plans"].get(owner))
    credit = cfg.get("credit", {}).get(owner, CREDIT.get((plan or "").lower(), 12))
    rows = {}

    def repo(name):
        if name not in rows:
            rows[name] = dict(
                name=name,
                **bucket(),
                days=[bucket() for _ in range(days)],
                runs=0,
                missing=0,
                last="",
                live=0,
                failed=0,
                jobs=[],
                hour=0,
                day=0,
                skus={},
                machines={},
                private=f"{owner}/{name}" in state["repos"],
            )
        return rows[name]

    def charge(name, date, sku, qty, gross, covered, net):
        row = repo(name)
        for dest in (
            row,
            row["days"][int(date[8:10]) - 1],
            row["skus"].setdefault(sku, bucket()),
        ):
            dest["hosted"] += qty
            dest["gross"] += gross
            dest["net"] += net
            if gross:
                dest["paid"] += qty * net / gross
            dest["covered"] += covered

    for full in state["repos"]:
        if full.startswith(owner + "/"):
            repo(full.split("/")[1])
    if report:
        for item in report["items"]:
            if item["date"].startswith(month):
                charge(
                    (item.get("repositoryName") or "Unassigned").split("/")[-1],
                    item["date"],
                    item["sku"],
                    item["quantity"],
                    item["grossAmount"],
                    item["discountAmount"],
                    item["netAmount"],
                )
    estimates = []
    for run in state["history"].values():
        if not run["repo"].startswith(owner + "/"):
            continue
        row = repo(run["repo"].split("/")[1])
        if run["created"].startswith(month):
            row["runs"] += 1
            row["missing"] += int("jobs" not in run)
            row["failed"] += int(run["conclusion"] == "failure")
            row["last"] = max(row["last"], run["created"])
            row["live"] += int(run["status"] != "completed")
        for job in run.get("jobs", []):
            at = job["started_at"] or run["created"]
            if not at.startswith(month):
                continue
            kind, price = runner(job, cfg.get("local", {}))
            qty = minutes(job, now)
            if not qty and job["status"] == "completed":
                continue
            row["jobs"].append(
                {
                    "at": at,
                    "kind": kind,
                    "minutes": qty,
                    "workflow": run["name"],
                    "job": job["name"],
                    "event": run["event"],
                    "id": run["id"],
                    "runner": job["runner_name"],
                    "status": job["conclusion"] or job["status"],
                }
            )
            if kind in ("self", "local") and job["runner_name"]:
                machine = row["machines"].setdefault(
                    job["runner_name"], {"minutes": 0, "jobs": 0, "live": 0}
                )
                machine["minutes"] += qty
                machine["jobs"] += 1
                machine["live"] += int(job["status"] == "in_progress")
            if price:
                estimates.append((at, row["name"], kind, qty, price * qty))
                age = now - datetime.fromisoformat(at)
                if age < timedelta(hours=1):
                    row["hour"] += qty
                if age < timedelta(hours=24):
                    row["day"] += qty
            else:
                for dest in (row, row["days"][int(at[8:10]) - 1]):
                    dest[kind] += qty
                    if kind == "local":
                        dest["self"] += qty
    if report is None:
        remaining = credit
        for at, name, kind, qty, cost in sorted(estimates):
            covered = min(remaining, cost)
            remaining -= covered
            charge(name, at, kind, qty, cost, covered, cost - covered)
    for row in rows.values():
        row["jobs"].sort(key=lambda j: j["at"], reverse=True)
        workflows = Counter()
        for j in row["jobs"]:
            if j["kind"] in ("Linux", "Windows", "macOS"):
                workflows[j["workflow"]] += j["minutes"]
        row["workflows"] = workflows.most_common()
        row["jobs"] = row["jobs"][:40]
    return dict(
        owner=owner,
        plan=plan,
        credit=credit,
        reported=report and report["at"],
        repos=[r for r in rows.values() if r["private"]],
        outside=[r for r in rows.values() if not r["private"]],
        **{k: sum(row[k] for row in rows.values() if row["private"]) for k in bucket()},
    )


def dashboard(state, cfg, now):
    start = now.date().replace(day=1)
    previous = (start - timedelta(days=1)).replace(day=1)
    views = [month_view(state, cfg, now, day) for day in (start, previous)]
    return {
        "months": views,
        "at": state["at"],
        "errors": list(dict.fromkeys(state["errors"])),
    }


def warnings(view, cfg):
    limits = {
        "hour": 60,
        "day": 240,
        "month": 500,
        "percent": 80,
        **cfg.get("limits", {}),
    }
    for account in view["accounts"]:
        owner = account["owner"]
        prefix = "" if account["reported"] else "Estimated "
        ratio = account["gross"] / account["credit"] * 100
        for other in account["outside"]:
            if other["net"] > 0:
                yield {
                    "key": f"{owner}/{other['name']}/outside",
                    "title": f"{owner}/{other['name']} · unexpected charge",
                    "body": f"${other['net']:.2f} charged outside the current private repo list. Review billing.",
                }
        if ratio >= limits["percent"] or account["net"] > 0:
            level = "overage" if account["net"] > 0 else "allowance"
            yield {
                "key": f"{owner}/{level}",
                "title": f"{owner} · {level}",
                "body": f"{prefix}usage at {ratio:.0f}% of included compute. "
                f"${account['net']:.2f} after discounts.",
            }
        for row in account["repos"]:
            if not row["private"]:
                continue
            for key, field, period in (
                ("hour", "hour", "the past hour"),
                ("day", "day", "24 hours"),
                ("month", "hosted", "this month"),
            ):
                if row[field] >= limits[key]:
                    name = owner + "/" + row["name"]
                    lead = (
                        row["workflows"][0][0]
                        if row["workflows"]
                        else "hosted workflows"
                    )
                    yield {
                        "key": f"{name}/{key}",
                        "title": f"Review {name}",
                        "body": f"{row[field]:,.0f} hosted min in {period}. "
                        f"Consider a local runner for {lead}.",
                    }
                    break
