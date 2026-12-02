"""Coverage tracker: records (method, path, status) of every API call made by the tests.

`path` may be a template (/pet/{petId}) or a real path (/api/v3/pet/42): real paths are matched
to the OpenAPI templates when the report is built, so any HTTP client can be tracked.

Output format (calls-<worker>.json), the only contract between tests and QA Board:
    [{"service": "petstore", "method": "GET", "path": "/pet/{petId}", "status": 200, "count": 3}, ...]
Tests in other languages (Java/TestNG, JS, Postman/Newman) only need to write the same JSON.
"""

from __future__ import annotations

import functools
import json
import os
import threading
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_DIR = os.getenv("QA_BOARD_CALLS_DIR", "qa-board-results/calls")
DEFAULT_SERVICE = os.getenv("QA_BOARD_SERVICE", "default")


class CoverageTracker:
    def __init__(self) -> None:
        self._calls: Counter[tuple[str, str, str, int]] = Counter()
        self._lock = threading.Lock()

    def track(self, method: str, path: str, status: int, service: str | None = None) -> None:
        key = (service or DEFAULT_SERVICE, method.upper(), path.split("?")[0], int(status))
        with self._lock:
            self._calls[key] += 1

    def track_response(self, response: Any, path: str | None = None, service: str | None = None) -> None:
        """Track an httpx / requests response; pass `path` to record the template instead of the real path."""
        request = response.request
        url_path = path or _url_path(request.url)
        self.track(request.method, url_path, response.status_code, service)

    def clear(self) -> None:
        with self._lock:
            self._calls.clear()

    def rows(self) -> list[dict]:
        return [{"service": s, "method": m, "path": p, "status": st, "count": c} for (s, m, p, st), c in sorted(self._calls.items())]

    def dump(self, directory: str | os.PathLike = DEFAULT_DIR) -> Path | None:
        if not self._calls:
            return None
        out_dir = Path(directory)
        out_dir.mkdir(parents=True, exist_ok=True)
        worker = os.getenv("PYTEST_XDIST_WORKER", "main")
        out_file = out_dir / f"calls-{worker}-{os.getpid()}.json"
        out_file.write_text(json.dumps(self.rows(), indent=2))
        return out_file


def _url_path(url: Any) -> str:
    raw = getattr(url, "path", None)
    if raw is not None:
        return raw
    from urllib.parse import urlparse

    return urlparse(str(url)).path


tracker = CoverageTracker()


def track(method: str, path: str, service: str | None = None):
    """Decorator for API client methods that return a response object with .status_code.

    @track("GET", "/pet/{petId}", service="petstore")
    def get_pet(self, pet_id): return self.http.get(f"/pet/{pet_id}")
    """

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            response = func(*args, **kwargs)
            tracker.track(method, path, response.status_code, service)
            return response

        return wrapper

    return decorator


def httpx_event_hook(service: str | None = None):
    """httpx.Client(event_hooks={"response": [httpx_event_hook("petstore")]}) tracks every call automatically."""

    def hook(response) -> None:
        tracker.track_response(response, service=service)

    return hook
