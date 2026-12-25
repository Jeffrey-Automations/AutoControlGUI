# Agents and integrations

[README](../../../README.md) · [Documentation](../../README.md)

How to let an AI agent, another program or another computer use AutoControl.

- [Connect an AI agent](#connect-an-ai-agent)
- [Let a model work from Python](#let-a-model-work-from-python)
- [Test a program without using your screen](#test-a-program-without-using-your-screen)
- [Control AutoControl from another program](#control-autocontrol-from-another-program)
- [Decide who may do what](#decide-who-may-do-what)
- [Set further limits](#set-further-limits)
- [Remote desktop](#remote-desktop)
- [pytest, BDD and editors](#pytest-bdd-and-editors)

## Connect an AI agent

`je_auto_control_mcp` is an [MCP](https://modelcontextprotocol.io) server with 843 tools for looking at the screen,
finding things, clicking, typing and running flows. Claude Desktop, Claude Code, Codex and other MCP clients start it
themselves:

```bash
claude mcp add autocontrol -- je_auto_control_mcp       # Claude Code
```

```json
{"mcpServers": {"autocontrol": {"command": "je_auto_control_mcp", "args": ["--read-only"]}}}
```

The second form is for clients with a settings file, such as `claude_desktop_config.json`. Start with `--read-only`
and take it out once the agent should act: the agent can then only look things up.

| To | Start it with |
|---|---|
| Offer nothing that changes anything | `--read-only` |
| Send few tools at first and let the agent search for more | `--tool-mode progressive` |
| Offer a fixed list only | `--tool-mode static --tool-profile ac_screen_size,ac_list_windows` |
| Leave out the short names such as `click` and `type` | `JE_AUTOCONTROL_MCP_ALIASES=0` in its environment |
| Try it without touching the computer | `--fake-backend` |

[AI.md](../../../AI.md) is written for the agent: which way of finding things to prefer and how to work in a loop.
[The MCP chapter](../../source/Eng/doc/mcp_server/mcp_server_doc.rst) describes the tools, the HTTP transport,
cancelling and subscriptions.

## Let a model work from Python

```python
import je_auto_control as ac

result = ac.run_computer_use("Open the calculator and compute 12 * 7", max_steps=15, wall_seconds=120)
print(result.succeeded, result.final_message)
```

This needs `pip install anthropic` and `ANTHROPIC_API_KEY`, and it uses the real mouse and keyboard. `run_agent` runs
the same loop with a backend of your choice, and [`05_agent_loop.py`](../../../examples/05_agent_loop.py) with a
scripted one that needs no model.

To give another framework some of the commands as tools, export only those it needs. Providers limit the number of
tools, and a short list is safer:

```python
from je_auto_control.utils.tool_use_schema import export_openai_tools

tools = export_openai_tools(only=["AC_screenshot", "AC_click_mouse", "AC_write", "AC_click_text"])
```

Tasks that have to survive a restart, wait for a person or run on several computers use the agent service. See
[Managed agent tasks](../../AGENT_TASKS.md).

## Test a program without using your screen

On Windows, and on Linux with Xvfb, a program can run on a background desktop. It gets clicks and keys there and can be
pictured, and your pointer, keyboard and screen stay yours:

```json
[
  ["AC_background_desktop_open", {"name": "notes-test"}],
  ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
  ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
  ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
  ["AC_background_desktop_close", {"session": "notes-test"}]
]
```

`AC_background_regression` runs a whole test there from a JSON file. An agent works towards the goal, every window is
filmed, and the run is checked against the film, the controls and pictures of an earlier run:

```json
{
  "name": "editor-typing",
  "launch": {"argv": ["python", "editor.py"]},
  "window": "My Editor",
  "agent": {"goal": "Type hello into the editor and press Enter", "backend": "anthropic", "max_steps": 15},
  "checks": {"controls_contain": ["hello"]}
}
```

| `backend` | Program it asks | You need |
|---|---|---|
| `anthropic` | `claude -p` | Claude Code, signed in |
| `openai` | `codex exec` | Codex, signed in |
| `google` | `agy -p` | Antigravity CLI, signed in |

`"via": "api"` uses an API key instead. Once a run is good, record it and repeat it without a model.
[The background desktop chapter](../../source/Eng/doc/background_desktop/background_desktop_doc.rst) explains that and
which programs can be pictured.

A program you can change can say how it is, so a script waits for that and not for a picture. Call
`publish_state({"saved": True})` in the program, then wait for it:

```json
["AC_background_desktop_state", {"session": "notes-test", "expect": {"saved": true}}]
```

The same program can listen too. It says with a `ControlSpec` which fields may be written and in what range, and reads
the commands that fit with `read_control`; its memory is never touched. Each command has a `revision`, and a program that
publishes the last one it applied has answered it:

```json
["AC_background_desktop_control", {"session": "notes-test", "fields": {"zoom": 150}}]
```

Several programs can run this way at once, each as a managed task on a hidden desktop of its own:
see [Programs on hidden desktops](../../AGENT_TASKS.md#programs-on-hidden-desktops-background_desktop).
If the program publishes its state, a task can run named steps and is done when the program says so:
see [Steps](../../AGENT_TASKS.md#steps-in-a-program-that-publishes-its-state).

A program you cannot change can still be read on Windows, if you know where it keeps a value: describe the place in a
[program probe](../../source/Eng/doc/background_desktop/background_desktop_doc.rst) and give its name as `probe`.

## Control AutoControl from another program

Each of these listens on this computer only until you give it another address, and each asks for a token.

### REST

```bash
je_auto_control start-rest --port 9939
```

It names a file with the token when it starts. Only you can read that file, and it is gone when the server stops.

```bash
TOKEN=$(cat ~/.je_auto_control/rest_server_9939.token)
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
     -d '{"actions": [["AC_write", {"write_string": "hello"}]]}' http://127.0.0.1:9939/execute
```

`--token` or `AC_TOKEN` sets the token yourself. In a browser, `/dashboard` shows what the server does and `/docs`
every endpoint.

### TCP

```bash
je_auto_control start-server --port 9938
```

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))
ac.send_socket_command("quit_server", port=9938)
```

`send_socket_command` reads the token file by itself. A client in another language sends `AUTH <token>`, waits for
`AUTH_OK`, sends the flow as JSON and a line break, and reads lines until `Return_Data_Over_JE`. Each step answers with
its result; one that holds line breaks takes several lines. See
[the socket chapter](../../source/Eng/doc/socket_driver/socket_driver_doc.rst).

### MCP over HTTP

```python
import je_auto_control as ac

server = ac.start_mcp_http_server(port=9940, auth_token="a long random token")
```

For agents that cannot start a program themselves. The server runs as long as this Python program does.

## Decide who may do what

With one token, everybody who has it may do everything. Give people tokens of their own instead:

```bash
je_auto_control users --users users.json add alice --role operator
JE_AUTOCONTROL_RBAC_USERS=users.json je_auto_control start-rest
```

| Role | May |
|---|---|
| `viewer` | look at the screen |
| `operator` | also read data and act |
| `admin` | also manage users and servers, read the audit log and sign flows |

The token of a new user is shown once. This works for REST, TCP and MCP over HTTP, and the shared token stops working.
A job, trigger or macro keeps the rights of whoever made it, and runs only while that person still has them.

## Set further limits

| To | Use |
|---|---|
| Allow a flow to load a Python package | `--allow-package NAME`, or `JE_AUTOCONTROL_ALLOWED_PACKAGES`; none is allowed otherwise |
| Keep agents to certain folders | `JE_AUTOCONTROL_MCP_PATH_ROOTS` |
| Ask before an agent changes something | `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE=1` |
| Keep a record of what agents did | `JE_AUTOCONTROL_MCP_AUDIT=calls.jsonl` |
| Run only flows you signed | `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS=1` with a public key |

[Settings](setup.md#settings) lists them all, and [SECURITY.md](../../../SECURITY.md) says how to report a problem.

## Remote desktop

One computer shows its screen, another sees and controls it:

```python
# The computer to control
import je_auto_control as ac

host = ac.RemoteDesktopHost(token="a long random token", bind="0.0.0.0", port=9950)
host.start()
```

```python
# The other computer
from pathlib import Path
import je_auto_control as ac

viewer = ac.RemoteDesktopViewer(host="192.168.1.20", port=9950, token="a long random token",
                                on_frame=Path("screen.jpg").write_bytes)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

`0.0.0.0` lets other computers connect. The token itself is never sent, but pictures and input are not encrypted
unless you pass an `ssl_context`. `ip_allowlist` limits who may connect, and `totp_secret` asks for a one-time code as
well. Files, the clipboard and sound can be shared too.

The window's Remote Desktop page does the same without code. With `[webrtc]` it can also connect across routers and
share USB devices.

## pytest, BDD and editors

- **pytest** finds AutoControl's plugin by itself. The `autocontrol` fixture is the library, and a test marked
  `@pytest.mark.autocontrol` leaves a picture of the screen in `autocontrol_screenshots` when it fails. Steps for
  `pytest-bdd` and `behave` are in
  [`26_pytest_plugin_and_bdd.py`](../../../examples/26_pytest_plugin_and_bdd.py).
- **Editors** can complete and check `AC_*` commands in JSON files with the
  [language server](../../../autocontrol-lsp/README.md).
- **Browsers**: for pages alone, [WebRunner](https://github.com/Jeffrey-Automations/WebRunner) is the better tool.
  `AC_open_path` and the managed browser use it.
