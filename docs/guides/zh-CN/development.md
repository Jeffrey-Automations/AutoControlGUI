# 开发

[README](../../../README/README_zh-CN.md) · [文档](../../README.md)

- [准备环境](#准备环境)
- [测试与检查](#测试与检查)
- [修改时的规则](#修改时的规则)
- [认识项目](#认识项目)
- [Python 本身在 CI 中崩溃时](#python-本身在-ci-中崩溃时)

## 准备环境

```bash
git clone https://github.com/Jeffrey-Automations/AutoControlGUI.git
cd AutoControlGUI
pip install -r dev_requirements.txt
pip install -e ".[gui,webrtc,signaling]"
```

`uv sync` 则会安装锁文件中的确切版本。

## 测试与检查

```bash
python -m pytest test/unit_test/headless/test_cli.py       # 与你的修改相关的测试
python -m pytest test/unit_test/headless                   # 所有不需要屏幕的测试
python -m pytest test/integrated_test                      # 多个部分一起测试

ruff check je_auto_control/
pylint je_auto_control/
bandit -c pyproject.toml -r je_auto_control/
python test/verify/typing_contract_verify.py               # Windows、macOS 与 Linux 的类型
python -m sphinx -b html -W docs/source docs/_build/html   # 手册；警告视为错误
```

名称为 `*_test.py` 的文件不是测试，而是手动试用的脚本，一加载就会移动真正的鼠标与键盘。

测量覆盖率时，请先安装 `[webrtc]`，运行 `python -m coverage run -m pytest`，再运行 `python -m coverage report`。
`pytest --cov` 可能在模块加载后才开始，量到的数字会偏低。

`test_doc_examples.py` 会拿指南与手册里的示例和程序比对：命令、参数、导入、函数签名与链接。修改文档后，请运行它以及
`test_doc_counts.py` 与 `test_actions_menu_gui.py`。

## 修改时的规则

完整流程请看 [CONTRIBUTING.md](../../../CONTRIBUTING.md)。以下规则大多由 CI 检查：

1. `import je_auto_control` 不得导入 PySide6。
2. 新功能不需要窗口也能使用。逻辑放在 `utils/` 或 `wrapper/`，并在 `je_auto_control/__init__.py` 导出名称、提供 `AC_*` 命令，
   窗口中的页面只调用这些逻辑，页面的命令放在“操作”菜单。
3. 三份 README、指南与手册要和代码在同一个提交中更新，[architecture_explore.md](../../../architecture_explore.md) 也是：
   `python test/unit_test/headless/test_doc_line_counts.py --fix` 会更新其中的行数。
4. 函数的圈复杂度不超过 10，文件不超过 750 行，每行不超过 120 个字符。

## 认识项目

| 位置 | 内容 |
|---|---|
| [`examples/`](../../../examples/README.md) | 45 个自包含脚本，每个功能一个 |
| [architecture.md](../../../architecture.md) | 分层、主要流程，以及其他项目依赖的部分 |
| [architecture_explore.md](../../../architecture_explore.md) | 每个模块与它的用途 |
| [Read the Docs](https://autocontrol.readthedocs.io/en/latest/) | 手册与 API 参考，有英文与中文 |
| [CAPABILITY_MATRIX.md](../../CAPABILITY_MATRIX.md) | 每个部分的稳定程度，以及 CI 在哪里测试它 |
| [API_LIFECYCLE.md](../../API_LIFECYCLE.md) | 版本之间可能改变什么 |
| [Progress.md](../../../Progress.md) | 还没完成的工作 |
| [docs/updates](../../updates/README.md)、[CHANGELOG.md](../../../CHANGELOG.md) | 做过什么与原因，以及对用户的改变 |

## Python 本身在 CI 中崩溃时

原生库崩溃时，Python 会直接结束，没有一般的错误消息。因此无屏幕测试会保留名为 `native-<system>-<python>` 的文件七天，
内含输出、版本、结束状态与每个线程的堆栈。在自己的电脑上可以这样取得：

```bash
python scripts/ci_native_diagnostics.py --artifact-dir test-artifacts -- python -m pytest -v --timeout=120
```

在装有 GDB 的 Linux 上，于 `--` 前加上 `--native` 可以取得原生堆栈。Wayland 输入测试在自己的容器中运行
（`.github/workflows/ei-lifecycle.yml`）。
