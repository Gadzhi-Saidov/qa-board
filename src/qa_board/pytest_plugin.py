"""pytest plugin (auto-loaded after `pip install qa-board`): saves the tracked calls when the session ends."""

from qa_board.tracker import DEFAULT_DIR, tracker


def pytest_addoption(parser):
    group = parser.getgroup("qa-board")
    group.addoption(
        "--qa-board-dir",
        default=DEFAULT_DIR,
        help="where to write calls-*.json for QA Board (default: %(default)s, env QA_BOARD_CALLS_DIR)",
    )


def pytest_sessionfinish(session):
    path = tracker.dump(session.config.getoption("--qa-board-dir"))
    if path and not hasattr(session.config, "workerinput"):
        session.config.pluginmanager.get_plugin("terminalreporter").write_line(f"qa-board: calls saved to {path}")
