"""Completion and skill review on the original page of a real headless Chromium.

The page can only satisfy the criteria while it is the page the task worked on: the server numbers
every load, and the filled field and the delayed result exist in that page's memory alone. Nothing
here uses the desktop, and only an owned loopback server is contacted. Skipped where WebRunner,
Playwright or its Chromium is not installed.
"""
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("je_web_runner", reason="needs WebRunner with managed browser sessions")
pytest.importorskip("playwright", reason="needs Playwright")

from je_auto_control.utils.agent_runtime import AgentRuntime, AgentTargetProfile, AgentTaskError  # noqa: E402
from je_auto_control.utils.agent_runtime import native_channel  # noqa: E402
from je_auto_control.utils.agent_runtime.runner import run_task  # noqa: E402

_TOOLS = ("AC_browser_navigate", "AC_browser_fill", "AC_browser_click", "AC_browser_read")
_RESULT_AFTER_MS = 8000
# The interpreter a deployment gives its browser helper; with it set, every test here checks that environment.
_CHOSEN = os.environ.get("AUTOCONTROL_BROWSER_HELPER_PYTHON", "")
_HELPER = os.path.abspath(_CHOSEN or sys.executable)
_PAGE = """<!doctype html><title>Order</title><h1>Order</h1>
<p id="visit">visit %d</p><label>Name <input id="field"></label><button id="save">Save</button>
<output id="status">open</output>
<script>
document.querySelector("#save").addEventListener("click", async () => {
  const status = document.querySelector("#status");
  await fetch("/save", {method: "POST", body: document.querySelector("#field").value});
  status.textContent = "saving";
  setTimeout(() => { status.textContent = "complete"; }, %d);
});
</script>"""
_PROBE = ("from je_web_runner.api.ai import BrowserOriginPolicy, ManagedBrowserSession as Session; "
          "Session.open(BrowserOriginPolicy(('http://127.0.0.1:9',))).close()")


@pytest.fixture(scope="module", autouse=True)
def chromium():
    probe = subprocess.run([_HELPER, "-I", "-c", _PROBE], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=90, check=False)
    if probe.returncode and "playwright install" in probe.stderr:
        pytest.skip("Playwright's Chromium is not installed")
    assert probe.returncode == 0, probe.stderr[-2000:]


@pytest.fixture
def site():
    seen, saved = Counter(), []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, body, kind="text/html; charset=utf-8"):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802  # reason: the name http.server dispatches on
            seen[self.path] += 1
            page = _PAGE % (seen["/form"], _RESULT_AFTER_MS) if self.path == "/form" else ""
            self._answer(page.encode("utf-8"))

        def do_POST(self):  # noqa: N802  # reason: the name http.server dispatches on
            seen[self.path] += 1
            saved.append(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
            self._answer(b"ok", "text/plain")

        def log_message(self, *_args):
            """Keep the request log out of the test output."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield SimpleNamespace(origin=f"http://127.0.0.1:{server.server_port}", seen=seen, saved=saved)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


@pytest.fixture
def helper_settings():
    """Host settings beyond the origins; a test overrides them to choose the helper's interpreter."""
    return {"helper_python": _HELPER} if _CHOSEN else {}


@pytest.fixture
def live(site, helper_settings, tmp_path, monkeypatch):
    helpers = []

    def launch(argv, **options):
        process = subprocess.Popen(argv, **options)
        helpers.append((argv, process))
        return process

    monkeypatch.setattr(native_channel, "subprocess", SimpleNamespace(**{**vars(subprocess), "Popen": launch}))
    profile = AgentTargetProfile(name="loopback-browser", kind="browser", allowed_tools=_TOOLS,
                                 settings={"allowed_origins": [site.origin], **helper_settings})
    runtime = AgentRuntime(tmp_path / "runtime.sqlite", targets={})
    runtime.target_profiles.control("register", profile.to_dict())
    try:
        yield SimpleNamespace(runtime=runtime, site=site, helpers=helpers)
    finally:
        runtime.close()
    assert all(process.poll() is not None for _argv, process in helpers)


def order(site, *extra):
    """A finite order task whose result appears in the page some time after the last click."""
    return {"goal": "Save the order and confirm its delayed result", "target": "loopback-browser", "mode": "skill",
            "allowed_tools": list(_TOOLS), "options": {"allowed_origins": [site.origin]},
            "actions": [{"tool": "AC_browser_navigate", "arguments": {"url": f"{site.origin}/form"}},
                        {"tool": "AC_browser_fill", "arguments": {"selector": "#field", "value": "reviewed"}},
                        {"tool": "AC_browser_click", "arguments": {"selector": "#save"}}],
            "success_criteria": [
                {"kind": "actions_complete"},
                {"kind": "browser", "operation": "value", "selector": "#field", "value": "reviewed"},
                {"kind": "browser", "operation": "text", "selector": "#status", "value": "complete"}, *extra]}


def stop_before_the_result(live, *extra):
    source = live.runtime.submit(order(live.site, *extra)).task_id
    result = run_task(live.runtime, source)
    assert result.state == "waiting_user", (result.reason, result.verification)
    return source


def review(runtime, source):
    preview = runtime.recovery.control("preview_completion", {"task_id": source})
    return runtime.recovery.control("create_completion", {
        "task_id": source, "snapshot": preview["snapshot"], "note": "Reviewed the original effects"})["task_id"]


def finish_when_complete(runtime, source, seconds=30):
    """Review again, each time from the review before it, until the page shows its result."""
    deadline = time.monotonic() + seconds
    while True:
        source = review(runtime, source)
        result = runtime.finish(source)
        if result.state == "succeeded" or time.monotonic() > deadline:
            return source, result
        threading.Event().wait(2)


# The second case is how a deployment starts the helper: a named interpreter that sees installed packages only.
@pytest.mark.parametrize("helper_settings", [{}, {"helper_python": _HELPER}], ids=["default", "named"])
def test_completion_reads_the_page_the_task_worked_on(live, helper_settings):
    first_visit = {"kind": "browser", "operation": "text", "selector": "#visit", "value": "visit 1"}
    source = stop_before_the_result(live, first_visit)
    effects = live.runtime.store.actions(source)
    requests = dict(live.site.seen)
    assert (live.site.saved, requests["/form"]) == (["reviewed"], 1)
    assert source not in live.runtime._leases
    child, result = finish_when_complete(live.runtime, source)
    assert result.state == "succeeded", (result.reason, result.verification)
    assert {item["status"] for item in result.verification} == {"passed"}
    assert live.runtime.store.actions(source) == effects
    assert live.runtime.store.actions(child) == []
    assert dict(live.site.seen) == requests
    (argv, _process), = live.helpers
    assert argv[-1].endswith(".native_worker")
    assert ("-I" in argv) == bool(helper_settings)
    assert argv[0] == helper_settings.get("helper_python", argv[0])


def test_the_same_page_opened_again_does_not_satisfy_the_review(live):
    first_visit = {"kind": "browser", "operation": "text", "selector": "#visit", "value": "visit 1"}
    stop_before_the_result(live)
    second = stop_before_the_result(live, first_visit)
    threading.Event().wait(_RESULT_AFTER_MS / 1000)
    result = live.runtime.finish(review(live.runtime, second))
    assert result.state == "waiting_user"
    assert [item["status"] for item in result.verification].count("passed") == 3
    assert len(live.helpers) == 2


def test_a_closed_page_cannot_be_reviewed(live):
    source = stop_before_the_result(live)
    live.runtime.target_profiles.control("disable", {"name": "loopback-browser"})
    live.runtime.maintain()
    assert live.helpers[0][1].poll() is not None
    with pytest.raises(AgentTaskError):
        review(live.runtime, source)
    assert (len(live.helpers), live.site.seen["/form"]) == (1, 1)


def test_a_skill_is_published_from_its_own_trial_and_that_trials_page(live):
    runtime = live.runtime
    source = stop_before_the_result(live)
    reader, result = finish_when_complete(runtime, source)
    assert result.state == "succeeded", (result.reason, result.verification)
    candidate = runtime.skills.control("record", {
        "task_id": source, "completion_task_id": reader, "name": "Save a reviewed order"})
    trial = runtime.skills.control("validate", {"candidate_id": candidate["id"]})["task_id"]
    assert run_task(runtime, trial).state == "waiting_user"
    trial_reader, result = finish_when_complete(runtime, trial)
    assert result.state == "succeeded", (result.reason, result.verification)
    accepted = runtime.skills.control("accept", {
        "candidate_id": candidate["id"], "task_id": trial, "completion_task_id": trial_reader,
        "expected_version": 0, "note": "Reviewed the trial and its own page"})
    assert (accepted["state"], accepted["publication"]["task_id"]) == ("accepted", trial)
    assert live.site.saved == ["reviewed", "reviewed"]
    assert len(live.helpers) == 2


def test_the_service_and_the_command_line_review_the_original_page(live, tmp_path, monkeypatch):
    import je_auto_control as ac
    from je_auto_control.cli import build_parser
    from je_auto_control.utils.agent_runtime.cli import run
    from je_auto_control.utils.rest_api.rest_server import RestApiServer
    source = stop_before_the_result(live)
    threading.Event().wait(_RESULT_AFTER_MS / 1000)
    server = RestApiServer(port=0, token="loopback-browser-review", agent_runtime=live.runtime,
                           enable_audit=False, use_environment_users=False)
    server.start()
    try:
        connection = tmp_path / "connection.json"
        connection.write_text(json.dumps({"url": server.base_url, "token": server.token,
                                          "generation": "loopback-browser-review"}), encoding="utf-8")
        monkeypatch.setattr("je_auto_control.utils.agent_runtime.client.default_connection_path", lambda: connection)
        preview = ac.manage_agent_recovery("preview_completion", {"task_id": source})
        approval = tmp_path / "approval.json"
        approval.write_text(json.dumps({"task_id": source, "snapshot": preview["snapshot"],
                                        "note": "Reviewed the original effects"}), encoding="utf-8")
        child = run(build_parser().parse_args(
            ["agent-task", "recovery", "create_completion", str(approval)]))["task_id"]
        result = ac.finish_agent_task(child)
    finally:
        server.stop()
    assert (result["state"], result["metadata"]["completion_review"]["effect_task"]) == ("succeeded", source)
    assert (live.site.saved, len(live.helpers)) == (["reviewed"], 1)
