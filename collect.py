"""Incremental GitHub collector. Only store the metadata needed to explain usage."""

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, data):
    temp = path.with_suffix(".part")
    temp.write_text(json.dumps(data, separators=(",", ":")))
    temp.replace(path)


class Unavailable(Exception):
    pass


def gh(path):
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", path],
            timeout=35,
            check=False,
            capture_output=True,
            env={**os.environ, "GH_PROMPT_DISABLED": "1"},
        )
    except subprocess.TimeoutExpired:
        raise Unavailable("GitHub timeout") from None
    if result.returncode:
        error = result.stderr.decode(errors="replace")
        if '"user" scope' in error:
            raise Unavailable("Personal billing needs the gh user scope")
        if "rate limit" in error.lower():
            raise Unavailable("GitHub rate limit")
        raise Unavailable(
            next(
                (
                    c
                    for c in ("HTTP 401", "HTTP 403", "HTTP 404", "HTTP 422")
                    if c in error
                ),
                "GitHub unavailable",
            )
        )
    return json.loads(result.stdout)


def pages(path, key=None):
    sep = "&" if "?" in path else "?"
    page = 1
    while True:
        body = gh(f"{path}{sep}per_page=100&page={page}")
        items = body[key] if key else body
        yield from items
        if len(items) < 100 or key and page * 100 >= body["total_count"]:
            break
        page += 1


def runs(repo, start, end):
    url = f"repos/{repo}/actions/runs?created={start.isoformat()}..{end.isoformat()}"
    result = list(pages(url, "workflow_runs"))
    if len(result) >= 1000:
        if start == end:
            raise Unavailable("Daily run limit reached")
        mid = start + (end - start) // 2
        yield from runs(repo, mid + timedelta(days=1), end)
        yield from runs(repo, start, mid)
        return
    for row in result:
        yield {
            "repo": repo,
            "id": row["id"],
            "name": row["name"] or "Workflow",
            "attempt": row["run_attempt"],
            "status": row["status"],
            "created": row["created_at"],
            "updated": row["updated_at"],
            "conclusion": row["conclusion"],
            "event": row["event"],
        }


def fetch_jobs(run):
    url = f"repos/{run['repo']}/actions/runs/{run['id']}/jobs?filter=all"
    fields = (
        "id",
        "name",
        "labels",
        "runner_name",
        "runner_group_name",
        "started_at",
        "completed_at",
        "status",
        "conclusion",
    )
    try:
        return [{k: j.get(k) for k in fields} for j in pages(url, "jobs")]
    except Unavailable as e:
        return str(e)


def accounts(cfg):
    return [cfg["personal"], *cfg.get("orgs", [])]


def refresh(cfg, root, publish, budget=150):
    now = datetime.now(UTC)
    today = now.date()
    start = today.replace(day=1)
    previous = (start - timedelta(days=1)).replace(day=1)
    state = load(root / "cache.json", {})
    errors = []
    owners = accounts(cfg)
    if gh("user")["login"].lower() != cfg["personal"].lower():
        raise Unavailable("Check the active gh account")
    quota = gh("rate_limit")["resources"]["core"]
    if quota["remaining"] < 400:
        raise Unavailable("GitHub quota low, pausing collection")
    repos = {
        r["full_name"]: r["pushed_at"]
        for r in pages(
            "user/repos?visibility=private&affiliation=owner,organization_member&sort=pushed"
        )
        if r["owner"]["login"] in owners
    }
    state.update(repos=repos, errors=errors, at=now.isoformat())
    reports = state.setdefault("reports", {})
    plans = state.setdefault("plans", {})
    for owner in owners:
        personal = owner == cfg["personal"]
        target = f"users/{owner}" if personal else f"orgs/{owner}"
        try:
            plan = (gh("user" if personal else target).get("plan") or {}).get("name")
            if plan:
                plans[owner] = plan
        except Unavailable:
            pass
        for month in (start, previous):
            key = f"{owner}/{month:%Y-%m}"
            if month == previous and key in reports and today.day > 2:
                continue
            try:
                data = gh(
                    f"{target}/settings/billing/usage?year={month.year}&month={month.month}"
                )
                reports[key] = {
                    "at": now.isoformat(),
                    "items": [
                        row
                        for row in data["usageItems"]
                        if row["product"].lower() == "actions"
                        and row["unitType"].lower() in ("minute", "minutes")
                    ],
                }
            except Unavailable as e:
                errors.append(f"{owner} · {e}")
                break
    state["reports"] = {
        k: v
        for k, v in reports.items()
        if k.split("/")[0] in owners and k.split("/")[1] >= str(previous)[:7]
    }
    history = state["history"] = {
        k: r
        for k, r in state.get("history", {}).items()
        if r["repo"] in repos and r["created"][:10] >= str(previous)
    }
    checks = state.setdefault("checks", {})

    def scan(repo):
        last = checks.get(repo, {})
        full = last.get("day") != str(today)
        if (
            not full
            and last.get("pushed") == repos[repo]
            and time.time() - last["at"] < 900
        ) and not any(
            r["repo"] == repo and r["status"] != "completed" for r in history.values()
        ):
            return None
        try:
            return list(
                runs(repo, previous if full else today - timedelta(days=1), today)
            )
        except Unavailable as e:
            return str(e)

    with ThreadPoolExecutor(3) as pool:
        for repo, rows in zip(repos, pool.map(scan, repos)):
            if rows is None:
                continue
            if isinstance(rows, str):
                errors.append(f"{repo} · {rows}")
                continue
            checks[repo] = {"day": str(today), "at": time.time(), "pushed": repos[repo]}
            for row in rows:
                old = history.get(str(row["id"]), {})
                if (
                    old.get("updated") == row["updated"]
                    and "jobs" in old
                    and old["status"] == "completed"
                ):
                    row["jobs"] = old["jobs"]
                history[str(row["id"])] = row
    pending = sorted(
        (r for r in history.values() if "jobs" not in r),
        key=lambda r: (r["status"] != "completed", r["created"]),
        reverse=True,
    )
    limit = min(budget, max(0, quota["remaining"] - 500), len(pending))
    for pos in range(0, limit, 50):
        save(root / "cache.json", state)
        publish(state)
        batch = pending[pos : min(limit, pos + 50)]
        with ThreadPoolExecutor(3) as pool:
            for row, jobs in zip(batch, pool.map(fetch_jobs, batch)):
                if isinstance(jobs, str):
                    errors.append(f"{row['repo']} · jobs · {jobs}")
                else:
                    row["jobs"] = jobs
        if len(errors) > 15 or any("rate limit" in e for e in errors):
            break
    save(root / "cache.json", state)
    publish(state)
