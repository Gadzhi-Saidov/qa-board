"""Swagger coverage: compares tracked calls with an OpenAPI 3 / Swagger 2 spec.

Real paths are matched to the spec templates: /api/v3/pet/42 -> /pet/{petId}. The base path of the
spec (servers[0].url or basePath) and an optional gateway prefix (--strip-prefix) are removed first.
Literal routes win over templated ones: /pet/findByStatus is never counted as /pet/{petId}.
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def load_spec(source: str) -> dict:
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=30) as resp:  # noqa: S310 - URL comes from CI config
            text = resp.read().decode()
    else:
        text = Path(source).read_text()
    try:
        return json.loads(text)
    except ValueError:
        import yaml

        return yaml.safe_load(text)


def spec_base_path(spec: dict) -> str:
    if spec.get("basePath"):  # Swagger 2
        return spec["basePath"].rstrip("/")
    servers = spec.get("servers") or []
    return urlparse(servers[0]["url"]).path.rstrip("/") if servers else ""


@dataclass
class Operation:
    method: str
    path: str
    summary: str
    tag: str
    documented: list[int]
    hits: dict[int, int] = field(default_factory=dict)

    @property
    def calls(self) -> int:
        return sum(self.hits.values())

    @property
    def covered(self) -> list[int]:
        return sorted(c for c in self.documented if c in self.hits)

    @property
    def missing(self) -> list[int]:
        return sorted(c for c in self.documented if c not in self.hits)

    @property
    def undocumented(self) -> list[int]:
        return sorted(c for c in self.hits if c not in self.documented)

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "path": self.path,
            "summary": self.summary,
            "tag": self.tag,
            "documented": self.documented,
            "covered": self.covered,
            "undocumented": self.undocumented,
            "calls": self.calls,
        }


class PathMatcher:
    def __init__(self, templates: list[str]) -> None:
        def key(t: str) -> tuple[int, int]:
            return (t.count("{"), -len(t))  # fewer params first, then the most specific

        self._rules = [(t, re.compile("^" + re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(t)) + "/?$")) for t in sorted(templates, key=key)]

    def match(self, path: str) -> str | None:
        for template, rule in self._rules:
            if path == template or rule.match(path):
                return template
        return None


def load_calls(calls_dir: str | Path, service: str | None = None) -> list[dict]:
    rows = []
    for file in sorted(Path(calls_dir).glob("*.json")):
        for row in json.loads(file.read_text()):
            if service is None or row.get("service", service) in (service, "default"):
                rows.append(row)
    return rows


def compute(spec: dict, calls: list[dict], strip_prefix: str = "", exclude: list[str] | None = None) -> dict:
    exclude_rules = [re.compile(p) for p in (exclude or [])]
    ops: dict[tuple[str, str], Operation] = {}
    for path, item in spec.get("paths", {}).items():
        for method, op in item.items():
            if method not in HTTP_METHODS:
                continue
            if any(r.search(f"{method.upper()} {path}") for r in exclude_rules):
                continue
            codes = sorted(int(c) for c in op.get("responses", {}) if str(c).isdigit())
            tag = (op.get("tags") or ["other"])[0]
            ops[(method.upper(), path)] = Operation(method.upper(), path, op.get("summary", ""), tag, codes)

    matcher = PathMatcher(sorted({p for _, p in ops}))
    prefixes = [p for p in (strip_prefix.rstrip("/"), spec_base_path(spec)) if p]
    unmatched: dict[str, int] = defaultdict(int)
    for row in calls:
        path = row["path"]
        for prefix in prefixes:
            if path.startswith(prefix + "/"):
                path = path[len(prefix) :]
        template = matcher.match(path)
        op = ops.get((row["method"].upper(), template)) if template else None
        if op is None:
            unmatched[f"{row['method'].upper()} {row['path']}"] += row.get("count", 1)
            continue
        op.hits[row["status"]] = op.hits.get(row["status"], 0) + row.get("count", 1)

    rows = list(ops.values())
    ops_covered = sum(1 for o in rows if o.calls)
    codes_total = sum(len(o.documented) for o in rows)
    codes_covered = sum(len(o.covered) for o in rows)
    return {
        "operations": {"covered": ops_covered, "total": len(rows), "percent": _pct(ops_covered, len(rows))},
        "status_codes": {"covered": codes_covered, "total": codes_total, "percent": _pct(codes_covered, codes_total)},
        "endpoints": [o.to_dict() for o in rows],
        "unmatched_calls": dict(sorted(unmatched.items())),
    }


def _pct(part: int, total: int) -> float:
    return round(100 * part / total, 1) if total else 0.0


def badge_color(value: float) -> str:
    return "brightgreen" if value >= 90 else "green" if value >= 75 else "yellow" if value >= 50 else "red"


def write_outputs(report: dict, out: Path) -> None:
    """coverage-report.json (for the board), badge.json (shields.io), summary.md (CI job summary), index.html."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage-report.json").write_text(json.dumps(report, indent=2))
    op_pct, code_pct = report["operations"]["percent"], report["status_codes"]["percent"]
    badge = {"schemaVersion": 1, "label": "swagger coverage", "message": f"{op_pct:g}%", "color": badge_color(op_pct)}
    (out / "badge.json").write_text(json.dumps(badge))

    ops, codes = report["operations"], report["status_codes"]
    md = [
        f"## Swagger coverage: {report['service']}",
        f"**Operations:** {ops['covered']}/{ops['total']} ({op_pct:g}%) · "
        f"**Documented status codes:** {codes['covered']}/{codes['total']} ({code_pct:g}%)",
        "",
        "| Method | Path | Covered codes | Missing codes | Not in spec | Calls |",
        "|---|---|---|---|---|---|",
    ]
    for e in report["endpoints"]:
        missing = sorted(set(e["documented"]) - set(e["covered"]))
        md.append(
            f"| {e['method']} | `{e['path']}` | {_join(e['covered'])} | {_join(missing)} | {_join(e['undocumented'])} | {e['calls']} |"
        )
    if report["unmatched_calls"]:
        md += ["", "**Calls that match no operation of the spec** (wrong path in the tracker or an undocumented endpoint):"]
        md += [f"- `{k}` × {v}" for k, v in report["unmatched_calls"].items()]
    (out / "summary.md").write_text("\n".join(md) + "\n")
    (out / "index.html").write_text(_html(report))


def _join(codes: list[int]) -> str:
    return ", ".join(map(str, codes)) or "—"


def _html(report: dict) -> str:
    def cell(codes: list[int], cls: str) -> str:
        return " ".join(f'<span class="{cls}">{c}</span>' for c in codes) or "—"

    body = "\n".join(
        f"<tr class='{'hit' if e['calls'] else 'miss'}'><td class='m {e['method'].lower()}'>{e['method']}</td>"
        f"<td><code>{html.escape(e['path'])}</code><br><small>{html.escape(e['summary'])}</small></td>"
        f"<td>{cell(e['covered'], 'ok')}</td>"
        f"<td>{cell(sorted(set(e['documented']) - set(e['covered'])), 'no')}</td>"
        f"<td>{cell(e['undocumented'], 'warn')}</td><td>{e['calls']}</td></tr>"
        for e in report["endpoints"]
    )
    ops, codes = report["operations"], report["status_codes"]
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Swagger coverage · {html.escape(report["service"])}</title>
<style>
body{{font:14px/1.5 system-ui,sans-serif;margin:32px auto;max-width:1100px;padding:0 16px;color:#1f2328}}
.kpi{{display:flex;gap:16px;margin:16px 0 24px}} .kpi div{{border:1px solid #d0d7de;border-radius:8px;padding:12px 16px}}
.kpi b{{font-size:24px;display:block}} table{{border-collapse:collapse;width:100%}}
th,td{{border-bottom:1px solid #d0d7de;padding:8px;text-align:left}} tr.miss{{background:#fff5f5}}
.m{{font-weight:700;width:70px}} .get{{color:#0969da}} .post{{color:#1a7f37}} .put{{color:#9a6700}} .delete{{color:#cf222e}}
span{{border-radius:4px;padding:1px 6px;margin-right:4px}} .ok{{background:#dafbe1}} .no{{background:#ffebe9}}
.warn{{background:#fff8c5}} small{{color:#59636e}}
</style></head><body>
<h1>Swagger coverage: {html.escape(report["service"])}</h1><div>Spec: {html.escape(report["spec"])}</div>
<div class="kpi"><div><b>{ops["percent"]:g}%</b>operations ({ops["covered"]}/{ops["total"]})</div>
<div><b>{codes["percent"]:g}%</b>documented status codes ({codes["covered"]}/{codes["total"]})</div></div>
<table><tr><th>Method</th><th>Path</th><th>Covered</th><th>Not covered</th><th>Not in spec</th><th>Calls</th></tr>
{body}</table></body></html>"""
