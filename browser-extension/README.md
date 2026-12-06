# AutoControl Web Recorder (Browser Extension)

A Manifest V3 browser extension that records clicks, typing, page navigation, and form submissions in a browser tab and exports them as an AutoControl JSON action file (`AC_web_open` / `AC_web_run` / `WR_*`).

## Installation (unpacked)

1. Open `chrome://extensions` in Chrome/Edge (or `about:debugging` in Firefox).
2. Turn on **Developer mode**.
3. Click **Load unpacked** and select the `browser-extension/` directory.
4. Pin the **AutoControl Recorder** icon to your toolbar.

## Recording & exporting

1. Open the page you want to automate, click the extension icon, and press **Start**.
2. Interact with the page normally (click, type, submit forms, navigate).
3. Click **Stop**, then click **Download JSON** to save `autocontrol-recording.json`.

### Example exported JSON

```json
[
  ["AC_web_open", { "url": "https://example.com" }],
  ["AC_web_run", {
    "action": "WR_left_click",
    "params": { "element_name": "#login" }
  }],
  ["AC_web_run", {
    "action": "WR_send_keys_to_element",
    "params": { "element_name": "#username", "keys": "alice" }
  }]
]
```

You can run the exported file from any AutoControl surface: `ac.execute_action([...])`, `AC_execute_files`, the CLI, REST API, scheduler, or chat-ops bot.

## Directory layout

```text
browser-extension/
├── manifest.json         # Manifest V3 configuration
├── background.js         # Service worker & recording state machine
├── content_script.js     # DOM event capture & CSS-selector builder
├── popup.html / popup.js # Toolbar UI (Start / Stop / Reset / Export)
└── icons/                # 16, 48, and 128 px toolbar icons
```

> **Testing:** The `actionFor()` helper in `background.js` is a pure function covered by Python unit tests in `test/unit_test/headless/test_browser_extension_scaffold.py`.
