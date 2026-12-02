"""qa-board CLI.

  qa-board run       --config qa-board.json --calls DIR [--allure-summary F] [--history F_OR_URL] --out DIR
  qa-board coverage  --spec URL_OR_FILE --calls DIR --service KEY --out DIR [--min N]
  qa-board build     --config qa-board.json --coverage F [--coverage F ...] [--allure-summary F] [--history F] --out DIR

`run` does everything for every service of the catalog: it is what the GitHub Action and the GitLab template call.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

from qa_board import board, coverage


def _load_history(source: str | None) -> list:
    if not source:
        return []
    try:
        if source.startswith(("http://", "https://")):
            with urllib.request.urlopen(source, timeout=20) as resp:  # noqa: S310
                return json.loads(resp.read())
        return board.read_json(source, [])
    except Exception as exc:  # noqa: BLE001 - first run: no published board yet
        print(f"qa-board: no previous history ({exc.__class__.__name__}), starting a new one")
        return []


def _coverage_for(service: dict, calls_dir: str, out: Path) -> dict:
    spec = coverage.load_spec(service["openapi"])
    report = coverage.compute(
        spec,
        coverage.load_calls(calls_dir, service["key"]),
        strip_prefix=service.get("strip_prefix", ""),
        exclude=service.get("exclude_endpoints"),
    )
    report = {"service": service["key"], "spec": service["openapi"], **report}
    coverage.write_outputs(report, out)
    ops, codes = report["operations"], report["status_codes"]
    print(
        f"qa-board: {service['key']}: operations {ops['percent']:g}% ({ops['covered']}/{ops['total']}), status codes {codes['percent']:g}%"
    )
    if report["unmatched_calls"]:
        print(f"qa-board: {service['key']}: {len(report['unmatched_calls'])} call(s) match no operation of the spec")
    return report


def cmd_run(args) -> int:
    config = board.read_json(args.config, None)
    if not config:
        print(f"qa-board: config {args.config} not found", file=sys.stderr)
        return 2
    out = Path(args.out)
    reports, below = [], []
    for service in config.get("services", []):
        if not service.get("openapi"):
            continue
        report = _coverage_for(service, args.calls, out / "coverage" / service["key"])
        reports.append(report)
        target = service.get("coverage_target", config.get("coverage_target", 0))
        if report["operations"]["percent"] < target:
            below.append(f"{service['key']} {report['operations']['percent']:g}% < {target}%")
    if (out / "allure" / "index.html").is_file():
        config.setdefault("allure", "allure/")
    summary = board.read_json(args.allure_summary, {})
    board.build(config, reports, summary, _load_history(args.history), out)
    print(f"qa-board: board written to {out}/index.html")
    if below and args.fail_below_target:
        print("qa-board: coverage below target: " + "; ".join(below), file=sys.stderr)
        return 1
    return 0


def cmd_coverage(args) -> int:
    report = _coverage_for(
        {"key": args.service, "openapi": args.spec, "strip_prefix": args.strip_prefix, "exclude_endpoints": args.exclude},
        args.calls,
        Path(args.out),
    )
    return 1 if report["operations"]["percent"] < args.min else 0


def cmd_build(args) -> int:
    reports = [r for r in (board.read_json(p, None) for p in args.coverage) if r]
    board.build(
        board.read_json(args.config, {}), reports, board.read_json(args.allure_summary, {}), _load_history(args.history), Path(args.out)
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qa-board", description="Swagger coverage + test results dashboard")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="coverage for every service in the config + the board")
    run.add_argument("--config", default="qa-board.json")
    run.add_argument("--calls", default="qa-board-results/calls")
    run.add_argument("--allure-summary", help="allure-report/widgets/summary.json")
    run.add_argument("--history", help="previous history.json: a file or the URL of the published board")
    run.add_argument("--out", default="qa-board-site")
    run.add_argument("--fail-below-target", action="store_true", help="exit 1 if a service is below its target")
    run.set_defaults(func=cmd_run)

    cov = sub.add_parser("coverage", help="coverage report for one service")
    cov.add_argument("--spec", required=True)
    cov.add_argument("--calls", default="qa-board-results/calls")
    cov.add_argument("--service", default="default")
    cov.add_argument("--strip-prefix", default="")
    cov.add_argument("--exclude", action="append", default=[], help="regex on 'METHOD /path' (repeatable)")
    cov.add_argument("--out", default="qa-board-site/coverage")
    cov.add_argument("--min", type=float, default=0)
    cov.set_defaults(func=cmd_coverage)

    bld = sub.add_parser("build", help="board from existing coverage reports")
    bld.add_argument("--config", default="qa-board.json")
    bld.add_argument("--coverage", action="append", default=[])
    bld.add_argument("--allure-summary")
    bld.add_argument("--history")
    bld.add_argument("--out", default="qa-board-site")
    bld.set_defaults(func=cmd_build)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
