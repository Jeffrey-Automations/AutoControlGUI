# AutoControl

[English](README.md) | [繁體中文](README/README_zh-TW.md) | [简体中文](README/README_zh-CN.md)

AutoControl (`je_auto_control`) operates a computer the way a person does: it moves the mouse, types, reads the
screen and finds the thing to click. You can drive it from Python, from JSON files that need no Python, from a
desktop window, or from an AI agent. It runs on Windows, macOS, Linux and the BSDs, and can control Android and iOS
devices.

## What it is for

- **Automate programs that have no API.** Click, type, drag, use shortcuts and the clipboard, and arrange windows.
- **Find things on the screen in four ways:** by picture, by the text shown (OCR), by the name a program gives a
  button (accessibility), or by a description such as "the green Submit button" (vision model).
- **Write a flow once and run it anywhere.** The same JSON file runs from the command line, the window, a schedule,
  a hotkey, a trigger or a server. It can have variables, loops, retries, checks and reports.
- **Work in the background.** On Windows, and on Linux with Xvfb, programs can run on a desktop of their own, so they
  never take your mouse or keyboard.
- **Let an AI agent use the computer** through the built-in MCP server.
- **Use another computer** over a remote desktop with file transfer.

If everything you automate is a web page, a browser tool such as Playwright or Selenium is the better choice.

## Install

You need Python 3.11 or later.

```bash
python -m pip install je_auto_control            # everything except the window
python -m pip install "je_auto_control[gui]"     # with the window
```

On Linux, install the build tools first: `sudo apt-get install cmake libssl-dev`. macOS asks you to allow
*Accessibility* and *Screen Recording* the first time. [Installation](docs/guides/en/setup.md) covers each platform
and the other optional parts.

Check that it works. This only reads the screen size:

```bash
python -c "import je_auto_control as ac; print(ac.screen_size())"
```

## Your first script

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.write("Hello from AutoControl")
ac.hotkey(["ctrl", "s"])               # on macOS: ["command", "s"]
ac.screenshot("after.png")
```

Fixed positions break when a window moves, so look for the thing instead:

```python
ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)   # a picture of the button
ac.click_accessibility_element(name="Save")                           # the button's own name
ac.click_text("Save")                                                 # the text on it (needs an OCR engine)
ac.click_by_description("the blue Save button")                       # a description (needs a vision model)
```

## Your first flow without Python

Save this as `hello.json`:

```json
[
  ["AC_sleep", {"seconds": 3}],
  ["AC_write", {"write_string": "Hello ${who}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

Check it, see what it would do, then run it. You have three seconds to click into a text editor:

```bash
je_auto_control validate hello.json
je_auto_control run hello.json --var who=world --dry-run
je_auto_control run hello.json --var who=world
```

`je_auto_control list-commands` lists every command a file can use, and `je_auto_control record out.json` writes
one from what you do. [Using AutoControl](docs/guides/en/usage.md) goes on from here.

## The window

```bash
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

Record what you do, edit the steps in the Script Builder, and run or schedule them. Home shows where to start and
every feature by purpose. Ctrl+K finds any feature or command, and Ctrl+4 stops whatever is running. The window
speaks English, Traditional Chinese, Simplified Chinese and Japanese.
[The desktop window](docs/source/Eng/doc/gui/gui_doc.rst) describes the rest.

## AI agents

`je_auto_control_mcp` is an MCP server for Claude Code, Claude Desktop, Codex and other MCP clients. Add it to the
client's configuration:

```json
{"mcpServers": {"autocontrol": {"command": "je_auto_control_mcp", "args": ["--read-only"]}}}
```

With `--read-only` the agent can find and read things on the screen, but cannot click, type or take screenshots.
Remove it once you want the agent to act.
The [MCP server manual](docs/source/Eng/doc/mcp_server/mcp_server_doc.rst) has the steps for each client,
[AutoControl for AI agents](AI.md) says how an agent should work with it, and
[Agents and integrations](docs/guides/en/integrations.md) covers the REST and socket servers and the remote desktop.

## Platforms

| Platform | Input and screen | Recording | Windows | Good to know |
|---|:---:|:---:|:---:|---|
| Windows 10, 11 (x64, ARM64) | Yes | Yes | Yes | Background desktops also show programs that draw with the GPU. |
| macOS 10.15 or later | Yes | Yes | Yes | Needs the Accessibility and Screen Recording permissions. |
| Linux, X11 | Yes | Yes | Yes | Accessibility goes through AT-SPI2. |
| Linux, Wayland | Yes | Opt-in | No | Wayland asks before input is allowed and does not let programs manage each other's windows. |
| FreeBSD, OpenBSD, NetBSD | Yes | Yes | Yes | Pictures and OCR need Pillow and OpenCV from ports. |
| Android, iOS | Yes | No | No | Experimental, over ADB and WebDriverAgent. |

The [capability matrix](docs/CAPABILITY_MATRIX.md) says for each feature and platform whether it is tested and how.

## Safe by default

- Servers listen on this computer only (`127.0.0.1`) until you choose another address.
- The socket server asks for a token. Roles, read-only mode, allowed folders and signed action files can be turned on.
- Values from the secret vault are hidden in logs, reports and error messages.
- An action file is a program. Read one from somebody else before you run it.

[Installation and configuration](docs/guides/en/setup.md) lists every setting.

## Documentation

| Read this | To |
|---|---|
| [Installation and configuration](docs/guides/en/setup.md) | install on each platform, add optional parts, change settings |
| [Using AutoControl](docs/guides/en/usage.md) | find things, write flows, handle errors, use the command line |
| [Agents and integrations](docs/guides/en/integrations.md) | connect AI agents, servers and remote desktops |
| [Examples](examples/README.md) | start from a script that runs |
| [All documentation](docs/README.md) | find the full manual, the API reference and the contracts |
| [Changelog](CHANGELOG.md) | see what changed between versions |

The manual is also online at [autocontrol.readthedocs.io](https://autocontrol.readthedocs.io/en/latest/).

## Contributing

[Development](docs/guides/en/development.md) explains how to set up the project and run its checks, and
[architecture_explore.md](architecture_explore.md) says what each module does. Open work is in
[Progress.md](Progress.md).

The source is on [GitHub](https://github.com/Jeffrey-Automations/AutoControlGUI) and the package on
[PyPI](https://pypi.org/project/je_auto_control/).

## License

[MIT](LICENSE) © JE-Chen. [Third_Party_License.md](Third_Party_License.md) lists the licenses of the parts it uses.
