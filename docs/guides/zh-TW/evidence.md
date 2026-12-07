# 完成驗證與證據移交

[README](../../../README/README_zh-TW.md) · [文件總索引](../../README.md)

本文件說明受管 Agent 任務在「提前停止」、「原始來源權限過期」或「由其他呼叫端執行復原任務」時，如何以安全、可稽核的方式完成驗證並移交完成證據。

> **核心原則：** 證據移交與唯讀驗證任務**絕不重播桌面輸入**、**絕不啟動新的操作型 helper**，也**不會轉讓任務擁有權或輸入權限**，僅傳遞有界的獨立驗證證明（ID、雜湊摘要與驗證結果）。

---

## 1. 本機 DAG 證據移交

當本機 DAG 節點中斷，並由另一位呼叫端完成其復原子任務時，可將該完成證據明確移交回原始 DAG，而不開放一般任務讀寫權限。

### 操作流程

1. **檢視移交（Review）：** 呼叫 `manage_agent_recovery("review_handoff", {"task_id": "<最終證據任務ID>", "batch_id": "<批次ID>", "node_id": "<節點ID>"})`。服務會依真實原始 DAG 核准紀錄推導接收者，並回傳 `handoff_review` 權杖。
2. **建立授權（Create）：** 具權限的管理者以相同 ID、`review: "<handoff_review>"` 與非空 `note` 呼叫 `create_handoff`。
3. **於 DAG 續跑採用：** 在 `review_continuation` 的節點決策中一併填寫 `handoff_id`、`node_id`、`action` 與 `task_id`，再明確核准並啟動續跑。
4. **查詢或撤銷：** 使用 `get_handoff`／`revoke_handoff`（依 `handoff_id`）及 `list_handoffs`（依 `batch_id` + `node_id`）。

### 安全保證
- 最多支援 **16 層真實復原鏈**（含私密核准的永久唯讀驗證子任務）。
- 簽發、核准、啟動與相依檢查時皆會重新驗證擁有者、核准者、來源根目錄見證、接收端權限上限、固定範圍、效果快照、獨立完成與輸入回收。
- 移交授權最遲於最早保留終止見證的 **30 天** 期限失效；撤銷後的 ID 永不重新啟用。
- 回傳內容僅含 ID、雜湊與狀態，不含私密任務參數、畫面擷取或使用者儲存庫路徑。

---

## 2. 唯讀完成驗證的授權續期

當已停止任務原本的來源路徑參考（origin policy）過期或失效時，可透過明確審查在「等寬或更窄」的根目錄下建立**永久唯讀**驗證子任務：

1. **審查：** 呼叫 `manage_agent_recovery("review_completion_authorization", {"task_id": "<來源任務ID>"})`，檢視由伺服器自動推導的 `verification_spec` 與保留／替換／目前的來源權限。
2. **建立：** 以 `task_id`、回傳的 `snapshot`、`authorization_review` 與非空 `note` 呼叫 `create_authorized_completion`（若選用 `owner_policy="source_owner"` 須一併附上 `ownership_review`）。呼叫端不可自行指定 `verification_spec`。

### 規則與限制
- 子任務為**永久唯讀**，僅依已確認的原始效果重新查驗目前條件，不送輸入、不重播動作、不還原截圖，也不修改舊見證。
- 新根目錄取「原始上限、前代驗證上限與目前工作階段」之**交集**；來源或效果證據若已變動一律拒絕。
- 任務核准與最終完成皆在各自的 SQLite 寫入交易內重驗即時權限，異常即回滾。
- 成功且已回收的唯讀驗證任務可再次續期，並繼承既有更窄的上限與限制。
- 以 `completion_task_id` 錄製技能草稿時，草稿仍必須通過自己獨立的新驗證試跑。

---

## 3. 續期唯讀驗證者的證據移交

既有的 `review_handoff`／`create_handoff` 同樣支援將「已續期的永久唯讀驗證任務」證據移交回原始本機 DAG：

- 指定續期驗證者的 `task_id` 與原始 `batch_id`／`node_id`，檢視結果會附上 `evidence.completion_authorization`（含驗證任務／審查 ID、摘要、核准根目錄數量與來源 ID，不含路徑與擷取資料）。
- 授權僅沿用該驗證者實際已驗證的根目錄交集；若交集變更須重新驗證。
- 最多 16 層復原鏈可混合已審查的可執行後繼任務與私密唯讀驗證者，整條鏈的快照、核准與權限在同一寫入交易內綁定。
- 來源過期後，歷史 `get`／`list`／`revoke` 仍可供稽核查詢，但不再提供有效完成或輸入授權。

---

## 4. 獨立任務（非 DAG）證據移交

相同的五個移交操作也支援非 DAG 來源任務，只要改傳 `source_task`（與 `batch_id`／`node_id` 互斥）：

| 操作 | 必要參數 |
|---|---|
| `review_handoff` | `source_task`、最終證據 `task_id` |
| `create_handoff` | 相同 ID + `review: <handoff_review>` + 非空 `note` |
| `list_handoffs` | `source_task` |
| `get_handoff`／`revoke_handoff` | `handoff_id` |

### 搭配受管技能使用
在既有技能操作中明確指定 `handoff_id`：
- **`record` + `completion_task_id`：** 依原始已確認語意動作建立草稿（仍須獨立試跑驗證）。
- **`accept` + `completion_task_id`：** 發布已通過驗證的候選版本，同時保留原始驗證試跑 ID。
- **`review_execution`／`accept` + `execution_task_id`（可選 `completion_task_id`）：** 驗證橫跨多筆真實執行復原鏈的完整原始語意計畫，必要時搭配獨立唯讀驗證者。唯讀驗證者不可冒充執行任務或試跑紀錄。

---

## 共用介面、範例範本與目前範圍

- **共用介面：** Python（`manage_agent_recovery`）、`AC_agent_task_recovery`、MCP、已驗證 REST、CLI、Script Builder，以及 Agent Tasks 的 **Handoffs**／**Recovery** 分頁（GUI Actions 僅準備可編輯 JSON，不會自動送出同意或發布）。
- **`examples/` 可編輯範本：**
  - 本機 DAG 移交：`agent_handoff_*.json`（5 份）
  - 唯讀驗證續期：`agent_completion_authorization_review.json`、`agent_completion_authorization_create.json`
  - 獨立任務與技能移交：`agent_task_handoff_*.json`、`agent_skill_*_handoff*.json`
- **REST 靜態資源：** 安裝版套件皆包含 REST Dashboard 與 Swagger 靜態檔案，受相同的本機驗證規則保護，提供靜態頁面不會授予任務或桌面輸入權限。
- **待完成項目：** 跨主機移交、遠端唯讀驗證者、實體裝置／瀏覽器／桌面原生驗收與 24 小時穩定度測試皆追蹤於 [Progress.md](../../../Progress.md)。
