import json

import httpx
import pytest

from qa_board import cli, coverage
from qa_board.tracker import CoverageTracker, httpx_event_hook, track, tracker

SPEC = {
    "openapi": "3.0.3",
    "servers": [{"url": "https://api.example.com/api/v3"}],
    "paths": {
        "/pet": {"post": {"tags": ["pet"], "responses": {"200": {}, "400": {}, "default": {}}}},
        "/pet/findByStatus": {"get": {"tags": ["pet"], "responses": {"200": {}, "400": {}}}},
        "/pet/{petId}": {
            "get": {"tags": ["pet"], "responses": {"200": {}, "404": {}}},
            "delete": {"tags": ["pet"], "responses": {"400": {}}},
        },
        "/store/order/{orderId}/items/{itemId}": {"get": {"tags": ["store"], "responses": {"200": {}}}},
    },
}


def call(method, path, status, count=1):
    return {"service": "petstore", "method": method, "path": path, "status": status, "count": count}


def test_literal_route_wins_over_template():
    matcher = coverage.PathMatcher(list(SPEC["paths"]))
    assert matcher.match("/pet/findByStatus") == "/pet/findByStatus"
    assert matcher.match("/pet/42") == "/pet/{petId}"
    assert matcher.match("/store/order/1/items/2") == "/store/order/{orderId}/items/{itemId}"
    assert matcher.match("/store/order/1") is None


def test_real_paths_with_base_path_and_gateway_prefix_are_matched():
    calls = [call("GET", "/gw/api/v3/pet/7", 200), call("GET", "/api/v3/pet/8", 404), call("GET", "/pet/{petId}", 200)]

    report = coverage.compute(SPEC, calls, strip_prefix="/gw")

    get_pet = next(e for e in report["endpoints"] if e["method"] == "GET" and e["path"] == "/pet/{petId}")
    assert get_pet["calls"] == 3
    assert get_pet["covered"] == [200, 404]
    assert report["unmatched_calls"] == {}


def test_percentages_drift_and_unmatched_calls():
    calls = [call("POST", "/pet", 200, 3), call("DELETE", "/pet/1", 200), call("GET", "/unknown", 200)]

    report = coverage.compute(SPEC, calls)

    assert report["operations"] == {"covered": 2, "total": 5, "percent": 40.0}
    assert report["status_codes"] == {"covered": 1, "total": 8, "percent": 12.5}  # "default" is not a status code
    delete = next(e for e in report["endpoints"] if e["method"] == "DELETE")
    assert delete["undocumented"] == [200]
    assert report["unmatched_calls"] == {"GET /unknown": 1}


def test_exclude_endpoints():
    report = coverage.compute(SPEC, [], exclude=[r"^DELETE "])
    assert report["operations"]["total"] == 4


def test_tracker_decorator_and_dump(tmp_path):
    class Resp:
        status_code = 201

    @track("POST", "/pet", service="petstore")
    def add_pet():
        return Resp()

    tracker.clear()
    add_pet()
    add_pet()
    file = tracker.dump(tmp_path)

    assert json.loads(file.read_text()) == [call("POST", "/pet", 201, 2)]
    tracker.clear()


def test_httpx_event_hook_tracks_real_path():
    own = CoverageTracker()
    transport = httpx.MockTransport(lambda request: httpx.Response(404))
    with httpx.Client(transport=transport, base_url="https://api.example.com/api/v3") as http:
        http.event_hooks["response"] = [lambda r: own.track_response(r, service="petstore")]
        http.get("/pet/5", params={"x": 1})
    assert own.rows() == [call("GET", "/api/v3/pet/5", 404)]
    assert callable(httpx_event_hook("petstore"))


def test_cli_run_builds_board_and_keeps_history(tmp_path):
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(SPEC))
    calls_dir = tmp_path / "calls"
    calls_dir.mkdir()
    (calls_dir / "calls-1.json").write_text(json.dumps([call("POST", "/api/v3/pet", 200)]))
    config = tmp_path / "qa-board.json"
    config.write_text(json.dumps({"coverage_target": 50, "services": [{"key": "petstore", "name": "Petstore", "openapi": str(spec_file)}]}))
    out = tmp_path / "site"
    args = ["run", "--config", str(config), "--calls", str(calls_dir), "--out", str(out)]

    assert cli.main(args) == 0
    assert cli.main([*args, "--history", str(out / "history.json")]) == 0
    assert cli.main([*args, "--fail-below-target"]) == 1  # 1/5 operations < 50 %

    data = json.loads((out / "data.json").read_text())
    assert data["services"][0]["coverage"]["operations"]["covered"] == 1
    assert (out / "index.html").read_text().startswith("<!DOCTYPE html>")
    assert (out / "coverage" / "petstore" / "badge.json").is_file()


@pytest.mark.parametrize("history", [None, "/does/not/exist.json", "http://127.0.0.1:9/history.json"])
def test_missing_history_is_not_an_error(history):
    assert cli._load_history(history) == []
