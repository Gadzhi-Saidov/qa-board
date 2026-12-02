"""QA Board: static dashboard (index.html + data.json + history.json), rebuilt by CI after every run."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

HISTORY_LIMIT = 60


def read_json(path: str | Path | None, default):
    if path and Path(path).is_file():
        return json.loads(Path(path).read_text())
    return default


def run_meta() -> dict:
    """Run metadata from GitHub Actions or GitLab CI variables (falls back to a local run)."""
    env = os.getenv
    meta = _ci_meta(env)
    if env("QA_BOARD_RUN_NUMBER"):  # any other CI (Jenkins, TeamCity...) or a fixed number for demos
        meta["number"] = int(env("QA_BOARD_RUN_NUMBER"))
    return meta


def _ci_meta(env) -> dict:
    if env("GITLAB_CI"):
        return {
            "number": int(env("CI_PIPELINE_IID", "0")),
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": env("CI_COMMIT_SHORT_SHA", "local"),
            "branch": env("CI_COMMIT_REF_NAME", "local"),
            "trigger": env("CI_PIPELINE_SOURCE", "manual"),
            "url": env("CI_PIPELINE_URL"),
        }
    repo, run_id = env("GITHUB_REPOSITORY"), env("GITHUB_RUN_ID")
    server = env("GITHUB_SERVER_URL", "https://github.com")
    return {
        "number": int(env("GITHUB_RUN_NUMBER", "0")),
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": (env("GITHUB_SHA") or "local")[:7],
        "branch": env("GITHUB_REF_NAME", "local"),
        "trigger": env("GITHUB_EVENT_NAME", "manual"),
        "url": f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else None,
    }


def test_stats(allure_summary: dict) -> dict:
    stat = allure_summary.get("statistic", {})
    stats = {k: int(stat.get(k, 0)) for k in ("passed", "failed", "broken", "skipped", "unknown", "total")}
    stats["duration_ms"] = int(allure_summary.get("time", {}).get("duration", 0))
    executed = stats["total"] - stats["skipped"]
    stats["pass_rate"] = round(100 * stats["passed"] / executed, 1) if executed else 0.0
    return stats


def build(config: dict, reports: list[dict], allure_summary: dict, history: list[dict], out: Path) -> dict:
    by_key = {r["service"]: r for r in reports}
    services = [{**svc, "coverage": by_key.get(svc["key"]), "connected": svc["key"] in by_key} for svc in config.get("services", [])]
    # a report for a service that is not in the catalog is still shown: nothing tracked is lost
    known = {s["key"] for s in services}
    services += [
        {"key": k, "name": k, "description": "not in qa-board.json", "env": "", "mark": "", "coverage": r, "connected": True}
        for k, r in by_key.items()
        if k not in known
    ]

    run = run_meta()
    tests = test_stats(allure_summary)
    entry = {
        **run,
        "tests": tests,
        "coverage": {
            k: {"operations": r["operations"]["percent"], "status_codes": r["status_codes"]["percent"]} for k, r in by_key.items()
        },
    }
    history = [h for h in history if not (h.get("number") == run["number"] and h.get("number"))]
    history = (history + [entry])[-HISTORY_LIMIT:]

    out.mkdir(parents=True, exist_ok=True)
    data = {"config": config, "run": run, "tests": tests, "services": services}
    (out / "data.json").write_text(json.dumps(data, indent=2))
    (out / "history.json").write_text(json.dumps(history, indent=2))
    template = resources.files("qa_board").joinpath("templates/board.html").read_text()
    (out / "index.html").write_text(template)
    return data
