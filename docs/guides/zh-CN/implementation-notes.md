# 历史实现记录

[README](../../../README/README_zh-CN.md) · [文档总索引](../../README.md)

本文件整理了此前从 `README.md` 迁出的子系统实现备忘与内部不变量记录，用于保留各迭代阶段的工程背景，**并非当前验收清单**。

最新状态与正式规范请参阅：
- **未完成项与待验收清单：** [Progress.md](../../../Progress.md)
- **按月记录的更新日志：** [docs/updates/](../../updates/README.md)
- **当前技术文档：** [受管 Agent 任务](../../AGENT_TASKS.md)、[能力验证矩阵](../../CAPABILITY_MATRIX.md)、[API 生命周期](../../API_LIFECYCLE.md)、[进程内存契约](../../process_memory_contract.md)、[媒体回收契约](../../media_retirement_contract.md)

---

## 1. 跨主机成果传输与可移植证据

- **统一传输入口：** `manage_agent_transfer`、`AC_agent_transfer`、`ac_agent_transfer`、认证 `POST /agent/transfer`、CLI `agent-task transfer`、Script Builder 与 GUI **Transfers** 页面共享导出、导入与可移植证据操作。审查返回令牌后，创建必须同时携带该令牌、原请求键和非空备注。
- **协调器路由管理：** 已注册源主机操作通过协调器不透明审查路由，绑定本地调用方、主机指纹、对端审查、清单摘要与原键（待审与路由记录各上限 128 条）。批准意图在转发前落盘，丢包或重启可安全重试同一授权，且本地身份与来源头绝不跨主机透传。
- **源端导出隔离：** 导出前自动排除 runtime / transfer 数据库、用户存储、服务连接文件与私有证据缓存。请求上限 1 MiB、分块上限 256 KiB（规范 base64），有效期固定为 `source.updated + 30 天`。
- **目的端导入生命周期：** 目的端按自有主机簿解析源端，以文件系统标识记录分块暂存，在确认发布前复核完整文件清单与 SHA-256（不符时留在 `requires_review` 保留用户修改），并在生产者清理完成前保留容量配额。
- **可移植证据授权：** `review_evidence` / `create_evidence` / `get_evidence` / `revoke_evidence` / `list_evidence` 签发 `evidence_only=true` / `input_authorized=false` 证明，供协调器 DAG 续跑与源端技能操作使用。
- **当前状态：** 已通过受控双主机与三主机独立进程测试；完整故障矩阵与生产部署仍记录在 `Progress.md`。

---

## 2. 受管 DAG 批次与恢复链

- **持久化批次标识：** `manage_agent_dag`（`register`/`get`/`list`/`begin`/`claim`/`record`/`finish`/`inspect`，以及 `pause_batch`、`review_continuation`、`approve_continuation`、`start_continuation`、`validate_node`、`run_background`、`local_task`）固定拓扑、节点契约、主机配置与并发度（1–64）。声明（claim）在联系目的端前提交；下游仅在匹配规格、`completion_contract=1` 且输入确认回收后推进。
- **后台与绑定运行：** 调用方绑定模式通过 `AgentRuntimeClient.bound()` 锁定本地服务路径、端点、凭据指纹与代际。服务后台批次通过 `WorkQueue`（4 个 worker、64 条待派发）执行；重启会将旧尝试围栏为 `waiting_review`，绝不重放未知派发。
- **本地准入与原所有者恢复：** 本地 DAG 节点通过封闭 `local_task` 通道以原所有者准入并原子记录实际操作者。恢复支持 `owner_policy="source_owner"` 与 `ownership_review` 令牌，使恢复子任务对原所有者可见同时审计实际审查者。
- **只读验证、续期与清理：** 支持创建永久只读验证子任务（`preview_completion`/`create_completion`）、对任务/技能/触发器显式续期过期权限（`review_authorization`/`create_authorized`），并由 `prune_agent_tasks()` 与每小时维护清理过期未使用/已完结批次（单轮上限 1,000）。HTTP 停止控制路由配有独立按 IP 限流桶（120 次/分、突发 30），避免状态轮询阻塞紧急停止。

---

## 3. 受管浏览器、桌面与移动端目标

- **受管浏览器（`kind: browser`）：** 专责委托 `je_web_runner` SDK（`ManagedBrowserSession.contract_version == 1`，完整读回上限 8,000 UTF-16 码元）。配置固定 `settings.allowed_origins` 与可选 `settings.helper_python`（以 `-I` 启动）；`manage_agent_target("probe", ...)` 在隔离 helper 中检查依赖而不启动浏览器。
- **浏览器动作、传输与保留验证：** 提供 `AC_browser_navigate/click/fill/select/check/read/wait/link/download/upload`（4 MiB 上传、16 MiB 原子下载与 SHA-256 清单）及精确 `browser` 完成条件。已停止且效果确认的浏览器任务可冻结输入与网络，最多保留 16 个只读 context 最长 300 秒用于事后验证（见 `examples/agent_browser_retained_completion.py`）。并支持声明最多 64 个 `semantic_fields` 且自动隐藏标记 `data-secret` 的文本。
- **上下文连续性围栏：** 有限步骤的桌面与浏览器技能均要求延续原活动 helper 上下文；暂停、清理、崩溃或重启后进入人工审查，防止对未知表单盲目续跑。任务也可通过 `resume_conditions` 声明首次动作前必须通过的新鲜条件。
- **Android 与 iOS 内部适配：** `AndroidRemoteAdapter` 结合本地 ADB、`AndroidCommandLease`、单次焦点提取、输入窗口/锁屏校验与设备端 helper（`HelperControlProvider` 与 `android` profile）。`IosRemoteAdapter` 封装 WebDriverAgent；iOS 模拟器通过 `use_ios_simulator(udid)` / `list_ios_simulators()` 经 `xcrun simctl` 操作。真机硬件验收仍待完成。

---

## 4. 证据缓存、真人存在检测与观测 Fixture

- **数据库绑定证据缓存（`.agent-evidence-cache/`）：** 绑定完整规范数据库路径与持久数据库标识；在新路径还原数据库时自动建立新的归属分段（`artifact_cache_state = owned | historical`），不改动历史文件。升级或回滚前请务必比对源码与产物哈希（见 `docs/superpowers/plans/2026-11-01-deployment-rollback.md`）。
- **真人存在检测与输入租约：**
  - Windows 持久存在源检查活动控制台与 WTS 会话状态，配有 0.25 秒 watchdog 与仅执行暂停的接管回调。
  - Linux（`LinuxListener` / `LinuxChannel` 搭配内核 `pidfd`）与 macOS（用户专属 Unix socket + audit token + `kqueue` 退出监听）提供内部存在通道；X11 使用 XInput2 + `logind`，Wayland 直接读取物理 `evdev`（拒绝非 `ydotoold` 的虚拟键鼠重映射器），macOS 使用只读 session event tap。
- **观测坐标动作与人工审查：** 受管点击/移动支持用 `element_index` 或 `image_point` 指向最新帧并核对几何与新鲜度（过期抛出 `AgentObservationStale`）。`AgentHumanReview` 遇到未保存提示或未知对话框时暂停到 `waiting_user`。
- **进程内存、UIA 与服务观测 Fixture：** 内部受审观测接口（`fixture`、`uia_fixture`、`service` profile）仅接受本地磁盘路径（拒绝 UNC / pipe / 设备路径与他账户可写目录）、输出版本 3 多源 `ObservationReport`，并以 Windows NT 大写折叠表对齐 SCM 服务锁。完整契约见 [docs/process_memory_contract.md](../../process_memory_contract.md)。
