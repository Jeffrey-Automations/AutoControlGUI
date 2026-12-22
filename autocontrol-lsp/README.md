# autocontrol-lsp

A Language Server Protocol (LSP) server and VS Code extension for **AutoControl action-JSON files** (`AC_*` commands).

## Current status

This package is a working scaffold:

- **Implemented:** command-name **completion** for every known `AC_*` command, **hover** documentation from live command docstrings, **signature help**, and diagnostics marked on the action they are about.
- **Planned:** checks of parameter names and of nested action lists, and go-to-definition.

## Quick start

### Run the LSP server standalone

Any LSP-capable editor (VS Code, Neovim, Helix, Emacs) can start the server over stdio:

```bash
python -m autocontrol_lsp.server
```

### Build & install the VS Code extension

```bash
cd autocontrol-lsp/vscode
npm install
npm run build          # bundles dist/extension.js via esbuild
vsce package           # builds a .vsix package
code --install-extension autocontrol-lsp-0.1.0.vsix
```

## Configuring which files are diagnosed

To avoid flagging unrelated JSON files (`package.json`, `tsconfig.json`, `settings.json`), the server only analyzes files matching `autocontrolLsp.actionFiles`:

- **Default globs:** `**/*.ac.json` and `**/actions/**/*.json`
- **Custom globs (VS Code):** add patterns such as `**/keyword/*.json` to `autocontrolLsp.actionFiles` and reload the window.
- **Other LSP clients:** pass `{"actionFiles": [...]}` in `initializationOptions` (omitting it falls back to the defaults).

## Project layout

```text
autocontrol-lsp/
├── README.md                # This file
├── server/                  # Stdlib JSON-RPC LSP server (stdio)
│   ├── server.py            # Entry point (`python -m server`)
│   ├── handlers.py          # initialize, completion, and hover handlers
│   └── commands.py          # Live AC_* command discovery via importlib
└── vscode/                  # VS Code extension wrapper
    ├── package.json         # Manifest, settings, and activation events
    └── src/extension.ts     # Launches the Python LSP server
```

## Why it lives outside `je_auto_control/`

The LSP server only inspects `je_auto_control` for command metadata—it does not need Qt or platform mouse/keyboard backends. Keeping it as a sibling directory isolates imports (the LSP never loads the GUI, and the GUI never loads the LSP) and makes it easy to publish independently as a PyPI package and VS Code Marketplace extension.
