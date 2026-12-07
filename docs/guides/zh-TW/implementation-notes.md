# 歷史實作紀錄

[README](../../../README/README_zh-TW.md) · [文件總索引](../../README.md)

本檔案整理先前由 `README.md` 移出的子系統實作備忘與內部不變量紀錄，反映各開發階段的工程細節，**並非現行驗收清單**。

最新狀態與正式規格請參閱：
- **未完成工作與待驗收項目：** [Progress.md](../../../Progress.md)
- **依日期紀錄的更新日誌：** [docs/updates/](../../updates/README.md)
- **現行技術文件：** [受管 Agent 任務](../../AGENT_TASKS.md)、[功能驗證矩陣](../../CAPABILITY_MATRIX.md)、[API 生命週期](../../API_LIFECYCLE.md)、[行程記憶體契約](../../process_memory_contract.md)、[媒體回收契約](../../media_retirement_contract.md)

---

## 1. 跨主機成果傳輸與可攜式證據

- **統一傳輸介面：** `manage_agent_transfer`、`AC_agent_transfer`、`ac_agent_transfer`、已驗證 `POST /agent/transfer`、CLI `agent-task transfer`、Script Builder 與 GUI **Transfers** 分頁共用匯出、匯入與可攜式證據操作。審查回傳權杖後，建立時須同時檢附該權杖、原請求鍵與非空備註。
- **協調器路由管理：** 已註冊來源主機的操作透過協調器不透明審查路由，綁定本機呼叫者、主機指紋、對方審查、清單摘要與原鍵（待審與路由紀錄各上限 128 筆）。核准意圖於轉發前落盤，確保掉包或協調器重啟可安全重試同一授權，且本機身分與來源標頭絕不跨主機傳遞。
- **來源匯出隔離：** 匯出前自動排除 runtime／transfer 資料庫、使用者儲存庫、服務連線檔與私有證據快取。傳輸請求上限 1 MiB、分塊上限 256 KiB（標準 base64），期限固定為 `source.updated + 30 天`。
- **目的端匯入生命週期：** 目的端依自有主機名冊解析來源，以檔案系統身分記錄分塊暫存，在確認發布前重新核對完整檔案清單與 SHA-256（不符時進入 `requires_review` 並保留使用者既有修改），並於生產者回收清理完成前保留容量配額。
- **可攜式證據授權：** `review_evidence`／`create_evidence`／`get_evidence`／`revoke_evidence`／`list_evidence` 核發 `evidence_only=true`／`input_authorized=false` 證明，供協調器 DAG 續跑與來源端技能操作使用。
- **現況：** 已通過受控雙主機與三主機獨立行程測試；完整故障矩陣與正式部署仍列於 `Progress.md`。

---

## 2. 受管 DAG 批次與復原鏈

- **持久化批次身分：** `manage_agent_dag`（`register`/`get`/`list`/`begin`/`claim`/`record`/`finish`/`inspect`，以及 `pause_batch`、`review_continuation`、`approve_continuation`、`start_continuation`、`validate_node`、`run_background`、`local_task`）固定拓撲、節點契約、主機設定與並行數（1–64）。宣告（claim）於接觸目的端前落盤；下游僅在精確匹配規格、`completion_contract=1` 且輸入已確認回收後才推進。
- **背景與綁定執行：** 呼叫端綁定模式透過 `AgentRuntimeClient.bound()` 鎖定本機服務路徑、端點、憑證指紋與世代。服務端背景批次經由 `WorkQueue`（4 個 worker、64 筆待派送）執行；重啟會將舊嘗試圍欄為 `waiting_review` 且不重播未知派送。
- **本機核准與原擁有者復原：** 本機 DAG 節點透過封閉的 `local_task` 通道以原擁有者身分核准並同步記錄實際執行者。復原支援 `owner_policy="source_owner"` 與 `ownership_review` 權杖，讓復原子任務對原擁有者可見同時稽核審查者。
- **唯讀驗證、續期與清理：** 支援建立永久唯讀驗證子任務（`preview_completion`/`create_completion`）、針對任務／技能／觸發器明確續期過期權限（`review_authorization`/`create_authorized`），並由 `prune_agent_tasks()` 與每小時維護批次回收過期的未使用／已完結批次（單輪上限 1,000）。HTTP 停止控制路由配有獨立每 IP 限流桶（120 次／分、突發 30），避免狀態輪詢阻塞緊急停止。

---

## 3. 受管瀏覽器、桌面與行動目標

- **受管瀏覽器（`kind: browser`）：** 專責委派予 `je_web_runner` SDK（`ManagedBrowserSession.contract_version == 1`，完整讀回上限 8,000 UTF-16 碼元）。設定檔鎖定 `settings.allowed_origins` 與可選的 `settings.helper_python`（以 `-I` 啟動）；`manage_agent_target("probe", ...)` 於隔離 helper 檢查相依性但不啟動瀏覽器。
- **瀏覽器動作、傳輸與保留驗證：** 提供 `AC_browser_navigate/click/fill/select/check/read/wait/link/download/upload`（4 MiB 上傳、16 MiB 原子下載與 SHA-256 清單）與精確 `browser` 完成條件。已停止且效果確認的瀏覽器任務可凍結輸入與網路，保留最多 16 個唯讀 context 最長 300 秒供事後驗證（見 `examples/agent_browser_retained_completion.py`）。另支援宣告最多 64 個 `semantic_fields` 並自動隱藏標記 `data-secret` 的文字。
- **情境連續性圍欄：** 有限步驟的桌面與瀏覽器技能皆要求沿用原活動 helper context；暫停、清理、崩潰或重啟後會進入人工審查，避免對不明表單狀態盲目續跑。任務亦可在 `resume_conditions` 宣告首次動作前必須通過的新鮮條件。
- **Android 與 iOS 內部介面：** `AndroidRemoteAdapter` 結合本機 ADB、`AndroidCommandLease`、單次焦點抽取、輸入視窗／鎖屏驗證與裝置端 helper（`HelperControlProvider` 與 `android` profile）。`IosRemoteAdapter` 封裝 WebDriverAgent；iOS 模擬器透過 `use_ios_simulator(udid)`／`list_ios_simulators()` 經 `xcrun simctl` 操作。真機硬體驗收仍待執行。

---

## 4. 證據快取、真人存在偵測與觀測 Fixture

- **資料庫綁定證據快取（`.agent-evidence-cache/`）：** 綁定完整正規資料庫路徑與持久資料庫身分；於新路徑還原資料庫時自動建立獨立快取區段（`artifact_cache_state = owned | historical`），不更動歷史檔案。升級或回滾前務必核對原始碼與產物雜湊（見 `docs/superpowers/plans/2026-11-01-deployment-rollback.md`）。
- **真人存在偵測與輸入租約：**
  - Windows 持久存在來源檢查主控台與 WTS 工作階段狀態，具 0.25 秒 watchdog 與僅執行暫停的接管回呼。
  - Linux（`LinuxListener`／`LinuxChannel` 搭配核心 `pidfd`）與 macOS（使用者專屬 Unix socket + audit token + `kqueue` 監控）提供內部存在通道；X11 使用 XInput2 + `logind`，Wayland 直接讀取實體 `evdev`（拒絕非 `ydotoold` 的虛擬鍵盤重映射程式），macOS 使用唯讀 session event tap。
- **觀測座標動作與人工審查：** 受管點擊／移動支援以 `element_index` 或 `image_point` 參照最新畫面並檢查幾何與新鮮度（過期拋出 `AgentObservationStale`）。`AgentHumanReview` 遇未存檔標記或未知對話框時暫停至 `waiting_user`。
- **行程記憶體、UIA 與服務觀測 Fixture：** 內部受審觀測介面（`fixture`、`uia_fixture`、`service` profile）僅接受本機磁碟路徑（拒絕 UNC／pipe／裝置路徑與他人可寫目錄）、輸出版本 3 多來源 `ObservationReport`，並以 Windows NT 大寫折疊表對齊 SCM 服務鎖。完整契約見 [docs/process_memory_contract.md](../../process_memory_contract.md)。
