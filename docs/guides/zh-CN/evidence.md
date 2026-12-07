# 完成验证与证据移交

[README](../../../README/README_zh-CN.md) · [文档总索引](../../README.md)

本文说明受管 Agent 任务在“提前停止”、“原始来源权限过期”或“由其他调用方执行恢复任务”时，如何以安全、可审计的方式验证完成并移交完成证据。

> **核心原则：** 证据移交与只读验证任务**绝不重放桌面输入**、**绝不启动新的操作型 helper**，也**不转移任务所有权或输入权限**，仅传递有界的独立验证证明（ID、哈希摘要与验证状态）。

---

## 1. 本地 DAG 证据移交

当本地 DAG 节点中断且另一调用方完成了其恢复子任务时，可显式将该完成证明移交回原 DAG，而无需开放普通任务读写权限。

### 操作流程

1. **审查移交（Review）：** 调用 `manage_agent_recovery("review_handoff", {"task_id": "<最终证据任务ID>", "batch_id": "<批次ID>", "node_id": "<节点ID>"})`。服务依据真实原始 DAG 准入记录推导接收方并返回 `handoff_review` 令牌。
2. **创建授权（Create）：** 有权限的管理者使用相同 ID、`review: "<handoff_review>"` 及非空 `note` 调用 `create_handoff`。
3. **在 DAG 续跑中采纳：** 在 `review_continuation` 的节点决策中填入 `handoff_id`、`node_id`、`action` 与 `task_id`，再显式批准并启动续跑。
4. **查询或撤销：** 使用 `get_handoff` / `revoke_handoff`（按 `handoff_id`）及 `list_handoffs`（按 `batch_id` + `node_id`）。

### 安全保障
- 最多支持 **16 层真实恢复链**（包含私密准入的永久只读验证者）。
- 签发、批准、启动和依赖检查时均重新校验所有者、批准者、来源根目录见证、消费端上限、固定范围、效果快照、独立完成与输入回收。
- 授权最迟在最早保留终止见证的 **30 天** 期限失效；已撤销 ID 永不重新激活。
- 返回内容仅含 ID、哈希与状态，不含私密任务参数、截图或用户存储路径。

---

## 2. 只读完成验证的授权续期

当已停止任务的原始来源路径引用过期或不可用时，可经显式审查在“等宽或更窄”的根目录下创建**永久只读**验证子任务：

1. **审查：** 调用 `manage_agent_recovery("review_completion_authorization", {"task_id": "<源任务ID>"})`，查看服务端自动推导的 `verification_spec` 及保留/替换/当前来源上下文。
2. **创建：** 传入 `task_id`、返回的 `snapshot`、`authorization_review` 与非空 `note` 调用 `create_authorized_completion`（若使用 `owner_policy="source_owner"` 须附带 `ownership_review`）。调用方不可自填 `verification_spec`。

### 规则与限制
- 子任务为**永久只读**，仅针对已确认的原始效果检查当前条件，不发输入、不重放动作、不恢复截图，也不修改旧见证。
- 新根目录为“原始上限、前代验证上限与当前会话”的**交集**；源或效果证据发生变动一律拒绝。
- 准入与最终完成各自在 SQLite 写事务内重验实时权限，变动即回滚。
- 成功且已回收的只读验证任务可再次续期，延续其更窄的上限与继承约束。
- 用 `completion_task_id` 录制技能草稿时，草稿仍需通过自身独立的新验证试跑。

---

## 3. 续期只读验证者的证据移交

`review_handoff` / `create_handoff` 同样支持将“已续期的永久只读验证任务”证据移交回原本地 DAG：

- 指定续期验证者的 `task_id` 与原 `batch_id` / `node_id`，审查结果包含 `evidence.completion_authorization`（验证任务/审查 ID、摘要、批准根目录数量与来源 ID，不含路径与截图）。
- 授权仅沿用该验证者已实际验证的根目录交集；交集变化须重新验证。
- 最多 16 层恢复链可混合已审查的可执行后继任务与私密只读验证者，整条链的快照、准入与权限在同一写事务内绑定。
- 来源过期后，历史 `get` / `list` / `revoke` 仍可用于审计，但不再授予有效完成或输入权限。

---

## 4. 独立任务（非 DAG）证据移交

相同的五个移交操作也支持非 DAG 源任务，只需改传 `source_task`（与 `batch_id` / `node_id` 互斥）：

| 操作 | 关键参数 |
|---|---|
| `review_handoff` | `source_task`、最终证据 `task_id` |
| `create_handoff` | 相同 ID + `review: <handoff_review>` + 非空 `note` |
| `list_handoffs` | `source_task` |
| `get_handoff` / `revoke_handoff` | `handoff_id` |

### 配合受管技能使用
在既有技能操作中显式传入 `handoff_id`：
- **`record` + `completion_task_id`：** 依据原已确认语义动作生成草稿（仍需独立试跑验证）。
- **`accept` + `completion_task_id`：** 发布通过验证的候选版本，同时保留原始验证试跑 ID。
- **`review_execution` / `accept` + `execution_task_id`（可选 `completion_task_id`）：** 验证跨越真实执行恢复链的完整原始语义计划，必要时附加独立只读验证者。只读验证者不能替代执行任务或验证试跑。

---

## 共享接口、模板与当前范围

- **共享接口：** Python（`manage_agent_recovery`）、`AC_agent_task_recovery`、MCP、认证 REST、CLI、Script Builder，以及 Agent Tasks 的 **Handoffs** / **Recovery** 页面（GUI Actions 仅准备可编辑 JSON，不自动下发同意或发布）。
- **`examples/` 可编辑模板：**
  - 本地 DAG 移交：`agent_handoff_*.json`（5 份）
  - 只读验证续期：`agent_completion_authorization_review.json`、`agent_completion_authorization_create.json`
  - 独立任务与技能移交：`agent_task_handoff_*.json`、`agent_skill_*_handoff*.json`
- **REST 静态资源：** 安装包内置 REST Dashboard 与 Swagger 静态页面，遵循相同的本地认证规则，访问静态页不授予任务或桌面输入权限。
- **未完成项：** 跨主机移交、远程只读验证者、实体设备/浏览器/桌面原生验收与 24 小时稳定性测试均记录在 [Progress.md](../../../Progress.md)。
