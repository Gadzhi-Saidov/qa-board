"""QA Board: swagger coverage and test results dashboard, rebuilt by CI.

from qa_board import tracker, track
"""

from qa_board.tracker import CoverageTracker, httpx_event_hook, track, tracker

__all__ = ["CoverageTracker", "httpx_event_hook", "track", "tracker"]
__version__ = "1.0.0"
