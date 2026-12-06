# 开发与相关资源

[README](../../../README/README_zh-CN.md) · [文档总索引](../../README.md)

## 项目核心资源

| 资源 | 内容说明 |
|---|---|
| [`examples/`](../../../examples) | 45 个自包含脚本：截图点击、OCR、调度器、远程桌面、Agent 循环、可观测性、录制、变量、热键、触发器、报告、MCP、REST、密钥库、插件、Computer Use、Wayland、跨主机 DAG、Chat-Ops、pytest / BDD、锚点定位、动作日志与配置同步。 |
| [Read the Docs](https://autocontrol.readthedocs.io/en/latest/) | 完整使用手册与 API 参考（English 与中文）。 |
| [architecture_explore.md](../../../architecture_explore.md) | 逐层逐模块的完整架构地图。 |
| [docs/CAPABILITY_MATRIX.md](../../CAPABILITY_MATRIX.md) | 稳定性分级与各平台 CI 实测矩阵。 |
| [docs/API_LIFECYCLE.md](../../API_LIFECYCLE.md) | 语义化版本策略、通信格式版本与弃用规范。 |
| [docs/AGENT_TASKS.md](../../AGENT_TASKS.md) | 受管 Agent 任务、工作流、技能与恢复完整规范。 |
| [docs/updates/](../../updates/README.md) | 按月归档的完成事项与技术决策日志。 |
| [CHANGELOG.md](../../../CHANGELOG.md) | 版本兼容性变更记录。 |
| [SECURITY.md](../../../SECURITY.md) | 安全策略与漏洞上报方式。 |

---

## 本地开发环境配置

```bash
git clone https://github.com/Integration-Automation/AutoControlGUI.git
cd AutoControlGUI
pip install -r dev_requirements.txt
pip install -e ".[gui,webrtc,signaling]"
# 或使用锁文件复现环境：
uv sync
```

## 测试与质量门禁

```bash
# 测试套件
python -m pytest test/unit_test/headless                  # 无头单元测试
python -m pytest test/integrated_test/                    # 跨模块集成测试
python -m coverage run -m pytest                          # 覆盖率测量（切勿使用 `pytest --cov`）
python -m coverage report                                 # 校验 pyproject.toml 的 fail_under 下限

# 静态分析与安全扫描
ruff check je_auto_control/
pylint je_auto_control/
bandit -c pyproject.toml -r je_auto_control/

# 类型与文档构建门禁
python test/verify/typing_contract_verify.py              # 三平台严格 mypy 检查
python test/verify/typing_contract_verify.py --extras     # 结合真实 PySide6 / aiortc 类型检查
python -m sphinx -b html -W docs/source docs/_build/html  # Sphinx 文档构建（警告视为错误）
```

> **为何统一使用 `coverage run -m pytest`？** 本包注册了 `pytest11` 入口点；直接运行 `coverage run` 可避免插件加载顺序影响覆盖率统计，与 CI 保持一致。测量时请安装 `[webrtc]` 扩展以覆盖 WebRTC 模块。

### 原生崩溃诊断与 Wayland EI 生命周期 CI

- **原生诊断（`native-<os>-<python>` 产物，保留 7 天）：** 无头 CI 保存合并输出、版本信息、退出码和 Python `faulthandler`（Linux 额外通过批处理 GDB 收集全线程回溯）。本地复现命令：
  ```bash
  python scripts/ci_native_diagnostics.py --artifact-dir test-artifacts -- python -m pytest -v --tb=short --timeout=120
  ```
  *（已安装 GDB 的 Linux 环境可在 `--` 前添加 `--native`。）*
- **Wayland EI 生命周期（`.github/workflows/ei-lifecycle.yml`，保留 14 天）：** 在隔离 `libei` / `libeis` 容器中验证半开/活动清理与越界坐标拒绝（不回退 CLI）。物理合成器授权与多显示器验收仍在 [Progress.md](../../../Progress.md) 跟踪。

---

## 贡献规范

欢迎提交 PR 和问题反馈，请先阅读 [CONTRIBUTING.md](../../../CONTRIBUTING.md) 与 [CODE_OF_CONDUCT.md](../../../CODE_OF_CONDUCT.md)。CI 强制执行的关键规则包括：

1. **顶层导入绝不加载 Qt：** `import je_auto_control` 不得导入 `PySide6`。
2. **所有功能同时提供无头 API 与 GUI：** 核心逻辑放在无 Qt 依赖的 `utils/` 或 `wrapper/`，导出至门面与 `AC_*` 命令，GUI 标签页保持薄封装并将操作放入 **Actions** 菜单。
3. **代码与文档同步更新：** 同步更新 `architecture_explore.md`（用 `python test/unit_test/headless/test_doc_line_counts.py --fix` 重算行数）、三语 README 与 `docs/`。
4. **浏览器自动化统一委托 WebRunner（`je_web_runner`）：** 打开 URL（`open_path` / `AC_open_path`）与受管浏览器配置均委托 `je_web_runner`，不静默回退系统浏览器。

---

## 链接与许可证

- **主页：** <https://github.com/Integration-Automation/AutoControlGUI>
- **PyPI：** <https://pypi.org/project/je_auto_control/>
- **在线文档：** <https://autocontrol.readthedocs.io/en/latest/>
- **许可证：** [MIT License](../../../LICENSE) © JE-Chen。第三方组件许可证详见 [Third_Party_License.md](../../../Third_Party_License.md)。
