"""MCP tools for hidden Windows desktops an agent tests applications on without touching the user's."""
import base64
import json
from pathlib import Path
from typing import Any, Dict, List

from je_auto_control.utils.mcp_server.tools._base import (
    DESTRUCTIVE, MCPContent, MCPTool, READ_ONLY, SIDE_EFFECT_ONLY, schema,
)

_SESSION = {"type": "string", "description": "The session ac_background_desktop_open returned."}
_WINDOW = {"type": ["integer", "string"],
           "description": "A window handle from ac_background_desktop_windows, text its title contains, "
                          "or omitted for the frontmost titled window."}


_CLIPBOARD_TIMEOUT = {"type": "number", "minimum": 0, "maximum": 60,
                      "description": "Seconds the program has to do it; 5 unless given."}


def _commands() -> Any:
    from je_auto_control.utils.background_desktop import commands
    return commands


def open_desktop(name: Any = None, mode: str = "hidden", wake_display: bool = False) -> Dict[str, Any]:
    """Open a background desktop."""
    return _commands().ac_open(name, mode, wake_display)


def close_desktop(session: str) -> Dict[str, Any]:
    """Close a background desktop and kill what was launched on it."""
    return _commands().ac_close(session)


def list_desktops() -> Dict[str, Any]:
    """The open background desktops."""
    return _commands().ac_list()


def glance(session: str, width: int = 240) -> List[MCPContent]:
    """What a desktop is doing, as text, with a small picture of its front window when it could be looked at."""
    result = _commands().ac_glance(session, width)
    image = result.pop("png_base64")
    facts = MCPContent.text_block(", ".join(f"{key}={value}" for key, value in result.items()))
    return [facts] if image is None else [MCPContent.image_block(image), facts]


def batch(actions: Any, rows: Any, max_parallel: int = 4, mode: str = "hidden",
          record_path: Any = None, only_failed: bool = False) -> Dict[str, Any]:
    """Run an action list for every row of a data list, each on a desktop of its own."""
    return _commands().ac_batch(actions, rows, max_parallel, mode, record_path, only_failed)


def launch(session: str, argv: List[str], working_directory: Any = None, chromium: bool = False,
           electron: bool = False, unmodified: bool = False) -> Dict[str, Any]:
    """Start a program on a background desktop."""
    return _commands().ac_launch(session, argv, working_directory, chromium, electron, unmodified)


def windows(session: str) -> Dict[str, Any]:
    """The visible windows of a background desktop."""
    return _commands().ac_windows(session)


def wait(session: str, window: Any = None, gone: bool = False, control_text: Any = None,
         timeout: float = 10.0) -> Dict[str, Any]:
    """Wait for a window, or for text in one of its controls."""
    return _commands().ac_wait(session, window, gone, control_text, timeout)


def state(session: str, expect: Any = None, timeout: float = 10.0, program: Any = None,
          probe: Any = None) -> Dict[str, Any]:
    """The state a launched program publishes about itself, or a probe finds in it."""
    return _commands().ac_state(session, expect, timeout, 0.1, program, probe)


def control(session: str, fields: Any, program: Any = None, schema: str = "control",
            version: int = 1) -> Dict[str, Any]:
    """Write a command to a launched program that reads its control page."""
    return _commands().ac_control(session, fields, program, schema, version)


def capture(session: str, window: Any = None) -> List[MCPContent]:
    """One window's picture as an image block, and its facts as text."""
    result = _commands().ac_capture(session, window, None, True)
    image = result.pop("png_base64")
    facts = ", ".join(f"{key}={value}" for key, value in result.items())
    if result.get("blank"):
        facts += _blank_hint(result.get("screen"))
    return [MCPContent.image_block(image), MCPContent.text_block(facts)]


def _blank_hint(screen: Any) -> str:
    """Why a capture came back blank, and what to do: from the session's screen state when it has one."""
    if not screen:
        return (" -- the window did not paint for the capture. On a hidden desktop a program drawing through "
                "OpenGL, Direct3D 9 to 12 or Vulkan is pictured from inside itself, and GDI painting as it is, so "
                "this one paints some other way. Read "
                "ac_background_desktop_controls, or open the desktop with mode=offscreen.")
    if screen.get("session_locked"):
        return (" -- the user's session is locked, and a window created while locked is not composed. A program "
                "drawing through OpenGL, Direct3D or Vulkan is pictured from inside itself, so this one paints "
                "some other way; a browser or Electron app launched with chromium/electron=true is pictured "
                "through DevTools. Typing, clicks, ac_background_desktop_controls, set_text and invoke still work.")
    if screen.get("display") == "off":
        return (" -- the user's display is off, so Windows composes nothing, and this window is not one pictured "
                "from inside its program (OpenGL, Direct3D, Vulkan); reopen with wake_display=true (the desktop "
                "is then on show) or wait for it, and read the controls meanwhile.")
    return (" -- the window drew nothing yet; capture again in a moment, or read the controls. An OpenGL program "
            "on a machine without a GPU driver (Windows' software OpenGL) draws nothing parked off-screen: open "
            "the desktop with mode=hidden for it.")


def click(session: str, x: int, y: int, window: Any = None, button: str = "left",
          double: bool = False) -> Dict[str, Any]:
    """Click at (x, y) of a window's picture."""
    return _commands().ac_click(session, x, y, window, button, double)


def type_text(session: str, text: str, window: Any = None) -> Dict[str, Any]:
    """Type text into a window's focused control."""
    return _commands().ac_type(session, text, window)


def press_key(session: str, key: str, window: Any = None) -> Dict[str, Any]:
    """Press one named key in a window's focused control."""
    return _commands().ac_key(session, key, window)


def paste(session: str, text: str, window: Any = None, key: str = "ctrl+v", timeout: float = 5.0) -> Dict[str, Any]:
    """Paste text into a background desktop's window; the user's own clipboard is given back."""
    return _commands().ac_paste(session, text, window, key, timeout)


def copy(session: str, window: Any = None, key: str = "ctrl+c", timeout: float = 5.0) -> Dict[str, Any]:
    """The text a background desktop's window copies; the user's own clipboard is given back."""
    return _commands().ac_copy(session, window, key, timeout)


def set_text(session: str, x: int, y: int, text: str, window: Any = None) -> Dict[str, Any]:
    """Set a control's text through UI Automation."""
    return _commands().ac_set_text(session, x, y, text, window)


def invoke(session: str, x: int, y: int, window: Any = None) -> Dict[str, Any]:
    """Press, flip or choose a control through UI Automation."""
    return _commands().ac_invoke(session, x, y, window)


def controls(session: str, window: Any = None, max_depth: int = 8, max_nodes: int = 400) -> Dict[str, Any]:
    """A window's controls through UI Automation."""
    return _commands().ac_controls(session, window, max_depth, max_nodes)


def regression(spec: Any, output_directory: Any = None, update_baseline: bool = False) -> List[MCPContent]:
    """Run a background regression; the report as text, and the run's last picture."""
    from je_auto_control.utils.background_regression import run_background_regression
    report = run_background_regression(spec, output_directory, bool(update_baseline))
    blocks = [MCPContent.text_block(json.dumps(report, ensure_ascii=False, default=str))]
    folder = report.get("folder")
    final = Path(folder) / "final.png" if folder else None
    if final is not None and final.is_file():
        blocks.append(MCPContent.image_block(base64.b64encode(final.read_bytes()).decode("ascii")))
    return blocks


_REGRESSION_DESCRIPTION = (
    "Run a whole regression on a background desktop, unseen: launch the program, let an agent drive it "
    "through the background window tools alone (a model asked through its own CLI in print mode -- claude -p, "
    "codex exec, agy -p -- with each picture of the program attached and its controls in that picture's "
    "pixels, its API with via=api, or scripted decisions; each decision may carry a short note shown again on "
    "later turns) or replay a "
    "trajectory an earlier run wrote, film the program's windows into recording.mp4 the whole time (its dialogs "
    "and menus composed into one picture, input going to the window shown at a point; a program that closes "
    "leaves the run going), then check the run: the agent said the goal was met (a model's stop must carry "
    "success: true), the film plays back and is not blank, the controls hold the expected text, the steps "
    "meet a rubric, the pictures match a baseline folder, with program_exits the program has exited (true) or "
    "still runs (false), and with state the state the program publishes holds those values. Writes steps.mp4 "
    "(each step captioned), trajectory.jsonl, report.json and step-NN.png / final.png into the run's folder, "
    "closes the desktop, and returns the report and the last picture. spec is the JSON object (name, mode, "
    "launch {argv}, window, agent {goal, backend: scripted|anthropic|openai|google, via: cli|api, decisions, "
    "model, max_steps, executable, timeout_s} or replay, record {fps, "
    "min_frames, max_blank_ratio, min_motion}, checks {controls_contain, trajectory, baseline, compare: "
    "final|steps, tolerance_pct, masks, program_exits, state}) or the path of a JSON file holding one. "
    "update_baseline=true records this run as the baseline instead of comparing with it.")


def background_desktop_tools() -> List[MCPTool]:
    """Open a hidden desktop, launch an application there, and see and drive it by window messages."""
    return [
        MCPTool(
            name="ac_background_desktop_open",
            description=("Open a background desktop for testing an application without touching the "
                         "user's screen, cursor or keyboard focus. Returns {session}. Windows, or Linux with "
                         "Xvfb (there every window, GPU-drawn ones included, draws on the session's own Xvfb "
                         "display, and mode must be hidden). "
                         "mode=hidden (default): a desktop of its own; OpenGL, Direct3D 9 to 12 and Vulkan "
                         "programs, 64-bit or 32-bit, HDR included, are pictured from inside themselves there. "
                         "mode=offscreen: for a window that still captures blank when hidden; programs run on the "
                         "user's desktop parked past the screens' edge, off the taskbar, and focus is handed back "
                         "if they take it. Off-screen pictures need the user's display on; wake_display=true turns "
                         "a display that is off back on (the user's desktop is then on show)."),
            input_schema=schema({"name": {"type": "string"},
                                 "mode": {"type": "string", "enum": ["hidden", "offscreen"]},
                                 "wake_display": {"type": "boolean"}}),
            handler=open_desktop, annotations=SIDE_EFFECT_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_close",
            description="Close a background desktop, killing every program launched on it.",
            input_schema=schema({"session": _SESSION}, required=["session"]),
            handler=close_desktop, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_list",
            description="List the open background desktops and the programs launched on each.",
            input_schema=schema({}), handler=list_desktops, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_glance",
            description=("A cheap look at a background desktop: whether it is ready, busy with a call or stuck (a "
                         "program there does not answer), how many programs run and windows show, the front "
                         "window's title, and a small picture of it (width: 16 to 1280 pixels, 240 by default). "
                         "It never waits behind another call; a desktop that is not ready is reported without a "
                         "picture. ac_background_desktop_capture gives the picture at full size."),
            input_schema=schema({"session": _SESSION, "width": {"type": "integer", "minimum": 16, "maximum": 1280}},
                                required=["session"]),
            handler=glance, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_batch",
            description=("Run one AC_* action list for every row of a data list, each row on a background desktop of "
                         "its own, max_parallel at a time (1 to 8). The actions read ${row.column} and "
                         "${row_number}, and pass ${session} to the AC_background_desktop_* commands; a row's "
                         "desktop is closed after it with everything launched there. rows is a list of objects, a "
                         "data source ({kind: csv|json|sqlite|excel|inline, ...}) or the path of a .csv, .json or "
                         ".xlsx file. Returns {total, passed, failed, results: [{row, passed, seconds, error}]}; "
                         "one failing row stops no other. record_path names a new file that keeps the outcomes; "
                         "only_failed=true with that file runs again only the rows that have not passed."),
            input_schema=schema({"actions": {"type": ["array", "string"],
                                             "description": "An action list, or the path of an action file."},
                                 "rows": {"type": ["array", "object", "string"],
                                          "description": "A list of objects, a data source, or a file's path."},
                                 "max_parallel": {"type": "integer", "minimum": 1, "maximum": 8},
                                 "mode": {"type": "string", "enum": ["hidden", "offscreen"]},
                                 "record_path": {"type": "string", "format": "path"},
                                 "only_failed": {"type": "boolean"}}, required=["actions", "rows"]),
            handler=batch, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_launch",
            description=("Start a program on a background desktop from an argv list (no shell); its windows "
                         "open there. Returns {pid}. chromium=true for Chrome, Edge or another Chromium "
                         "browser: it is then driven through DevTools, never takes the focus, and shows its "
                         "pages on a hidden desktop too (no offscreen mode needed). electron=true for an app "
                         "built on Electron (VS Code, Discord ...): driven through DevTools the same way; use "
                         "the hidden mode for it. unmodified=true loads no library into the program: needed to "
                         "read it with a probe, but what it draws with the GPU then has no picture when hidden."),
            input_schema=schema({"session": _SESSION, "argv": {"type": "array", "items": {"type": "string"}},
                                 "working_directory": {"type": "string", "format": "path"},
                                 "chromium": {"type": "boolean"}, "electron": {"type": "boolean"},
                                 "unmodified": {"type": "boolean"}},
                                required=["session", "argv"]),
            handler=launch, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_windows",
            description=("List the visible windows of a background desktop, front to back: window handle, "
                         "title, class, pid and rect."),
            input_schema=schema({"session": _SESSION}, required=["session"]),
            handler=windows, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_wait",
            description=("Wait until a window of a background desktop shows and its program answers, instead of "
                         "guessing how long it takes: use it after launching, and after anything that opens or "
                         "closes a window. gone=true waits until it no longer shows; control_text waits for a "
                         "control of the window whose name or value contains that text (with gone=true, until "
                         "none does). Returns {waited, window, control}, or an error after timeout seconds that "
                         "says what was showing and whether the program still runs."),
            input_schema=schema({"session": _SESSION, "window": _WINDOW, "gone": {"type": "boolean"},
                                 "control_text": {"type": "string"},
                                 "timeout": {"type": "number", "minimum": 0, "maximum": 600}},
                                required=["session"]),
            handler=wait, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_state",
            description=("What a program launched on a background desktop says about itself: named fields and a "
                         "revision that grows with every change. Only programs that publish a state have one "
                         "(je_auto_control.publish_state or ac_state_page.h). expect waits until those fields hold "
                         "exactly those values; an empty object waits for the first state. For a program that "
                         "publishes none, probe names a description of where it keeps its fields, which whoever "
                         "manages the computer has put into the probe folder (Windows; launch with "
                         "unmodified=true). Its revision is null: good for waiting, no proof of being done."),
            input_schema=schema({"session": _SESSION,
                                 "expect": {"type": "object", "description": "Fields and the values to wait for."},
                                 "timeout": {"type": "number", "minimum": 0, "maximum": 600},
                                 "program": {"type": "integer", "description": "The pid ac_background_desktop_launch "
                                             "returned, when several programs here publish."},
                                 "probe": {"type": "string", "description": "A probe's name, not a path."}},
                                required=["session"]),
            handler=state, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_control",
            description=("Write a command to a program launched here that reads its control page "
                         "(je_auto_control.read_control). fields is the named values in force, e.g. "
                         "{\"speed\": 5, \"paused\": true}: 1 to 64 text, whole-number, true/false or null "
                         "values. The program keeps only the fields it declared writable, within the ranges "
                         "it declared, and decides what to do; its own memory is never touched, and a program "
                         "that does not read its page is unaffected. Returns revision: a program that publishes the "
                         "last one it applied confirms this very command (wait for it with "
                         "ac_background_desktop_state and expect). program names one of several here; schema "
                         "and version name the contract the program checks."),
            input_schema=schema({"session": _SESSION,
                                 "fields": {"type": "object", "description": "The named values to put in force."},
                                 "program": {"type": "integer", "description": "The pid ac_background_desktop_launch "
                                             "returned, when several run here."},
                                 "schema": {"type": "string", "description": "The contract name the program checks."},
                                 "version": {"type": "integer", "minimum": 0}},
                                required=["session", "fields"]),
            handler=control, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_capture",
            description=("Picture of one window of a background desktop. Click coordinates are in this "
                         "picture. blank=true means the window does not paint for captures there: read "
                         "ac_background_desktop_controls instead."),
            input_schema=schema({"session": _SESSION, "window": _WINDOW}, required=["session"]),
            handler=capture, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_desktop_click",
            description=("Click at (x, y) of a window's captured picture (or a control's center from "
                         "ac_background_desktop_controls), by posted window messages. Presses Win32, Tk and "
                         "Qt controls and the items of Qt popup menus; on a title bar its close, minimize and "
                         "maximize buttons work and the result names the area clicked."),
            input_schema=schema({"session": _SESSION, "x": {"type": "integer"}, "y": {"type": "integer"},
                                 "window": _WINDOW,
                                 "button": {"type": "string", "enum": ["left", "right", "middle"]},
                                 "double": {"type": "boolean"}},
                                required=["session", "x", "y"]),
            handler=click, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_type",
            description="Type text into the focused control of a background desktop's window.",
            input_schema=schema({"session": _SESSION, "text": {"type": "string"}, "window": _WINDOW},
                                required=["session", "text"]),
            handler=type_text, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_key",
            description=("Press one named key (enter, tab, escape, f5, left, space ...) or chord (ctrl+s, alt+f4, "
                         "ctrl+shift+tab) in the focused control of a background desktop's window. Modifiers "
                         "are held in the program's own keyboard state, never the user's."),
            input_schema=schema({"session": _SESSION, "key": {"type": "string"}, "window": _WINDOW},
                                required=["session", "key"]),
            handler=press_key, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_paste",
            description=("Paste text into the focused control of a background desktop's window, for a program that "
                         "takes no typed or set text. The user's own clipboard is put back once the program has "
                         "read the text, or the call is refused, touching nothing, when it could not be."),
            input_schema=schema({"session": _SESSION, "text": {"type": "string"}, "window": _WINDOW,
                                 "key": {"type": "string", "description": "What makes the program paste; "
                                                                          "ctrl+v unless given."},
                                 "timeout": _CLIPBOARD_TIMEOUT},
                                required=["session", "text"]),
            handler=paste, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_copy",
            description=("Press the copy key in a background desktop's window and return the text its program "
                         "copied. The user's own clipboard is put back afterwards; ctrl+c sent through "
                         "ac_background_desktop_key replaces it instead."),
            input_schema=schema({"session": _SESSION, "window": _WINDOW,
                                 "key": {"type": "string", "description": "What makes the program copy; "
                                                                          "ctrl+c unless given."},
                                 "timeout": _CLIPBOARD_TIMEOUT},
                                required=["session"]),
            handler=copy, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_set_text",
            description=("Set the text of the control at (x, y) of a window's picture through UI Automation "
                         "(a control's center from ac_background_desktop_controls). Moves no focus; use it "
                         "where typing does not land, as in a Chromium page."),
            input_schema=schema({"session": _SESSION, "x": {"type": "integer"}, "y": {"type": "integer"},
                                 "text": {"type": "string"}, "window": _WINDOW},
                                required=["session", "x", "y", "text"]),
            handler=set_text, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_invoke",
            description=("Press the button, flip the check box or choose the item at (x, y) of a window's "
                         "picture through UI Automation. Unlike a click it activates nothing, so the program "
                         "does not take the keyboard focus."),
            input_schema=schema({"session": _SESSION, "x": {"type": "integer"}, "y": {"type": "integer"},
                                 "window": _WINDOW},
                                required=["session", "x", "y"]),
            handler=invoke, annotations=DESTRUCTIVE,
        ),
        MCPTool(
            name="ac_background_desktop_controls",
            description=("Read a window's controls through UI Automation: role, name, value, enabled, and "
                         "rect/center in the window's picture coordinates."),
            input_schema=schema({"session": _SESSION, "window": _WINDOW,
                                 "max_depth": {"type": "integer", "minimum": 0, "maximum": 32},
                                 "max_nodes": {"type": "integer", "minimum": 1, "maximum": 2000}},
                                required=["session"]),
            handler=controls, annotations=READ_ONLY,
        ),
        MCPTool(
            name="ac_background_regression",
            description=_REGRESSION_DESCRIPTION,
            input_schema=schema({"spec": {"type": ["object", "string"],
                                          "description": "The regression spec, or the path of its JSON file."},
                                 "output_directory": {"type": "string", "format": "path"},
                                 "update_baseline": {"type": "boolean"}},
                                required=["spec"]),
            handler=regression, annotations=DESTRUCTIVE,
        ),
    ]
