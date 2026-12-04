# AutoControlGUI 全專案程式碼審查

2026-11-27，分支 `dev`，基準 `19c3e298`。審查開始時工作樹乾淨。

**結論：已全數處理。** 審查時共 28 項發現（P1 12 項、P2 13 項、P3 3 項），結論為需修正；28 項均已修正，逐項表格已依下方規則刪除，處理去向見文末〈處理狀態〉。

P1 表示可能洩漏敏感資料、造成資料損失、違反明確的安全保證，或使主要交付流程無法使用。P2 表示特定設定或操作下會產生錯誤結果。P3 表示影響限於範例、文件或編輯輔助。

## 範圍與驗證紀錄

本次以整個 Git 工作樹的 3,969 個追蹤檔為範圍。Python 全庫做語法與名稱檢查，人工深讀按照資料流及失敗影響取樣。原生服務、WebRTC、瀏覽器錄製、Python 執行器、CLI、GUI、VS Code、Docker、Helm、發布腳本與 CI 均有追到跨檔案的呼叫或部署契約。文件、範例、測試、benchmark、exe 入口與其餘平台後端做盤點或抽查。圖檔、翻譯及第三方授權沒有逐一人工審閱。

| 驗證 | 觀察結果 |
|---|---|
| Windows，Python 3.14.7，以 compile 解析所有追蹤的 .py 與 .pyi | 3,100 個模組及一個型別存根均通過。另解析三個 TOML、54 個 JSON 與一個 webmanifest。唯一無法解析的 JSON 為已提交的零位元組測試檔 test/unit_test/execute_action/test.json。 |
| Ruff，套件與 pytest 外掛使用專案設定；所有追蹤的 Python 原始碼另查 F821、F822、E9 | 兩種範圍皆無診斷。 |
| Bandit，依 pyproject.toml 掃描 je_auto_control 與 je_auto_control_pytest.py | JSON 結果為 0 個發現、0 個掃描錯誤；僅代表設定啟用的 Python 規則。 |
| scripts/generate_facade_exports.py --check | 頂層 1,516 個匯出、1,514 個 lazy bindings，以及 remote_desktop 的 72 個匯出、70 個 lazy bindings 核對通過。 |
| pytest：LSP scaffold/complete、Docker、Helm、dev/stable release 共六個模組 | 106 passed。現有 Docker 測試會檢查模式名稱，LSP 測試會檢查自己的 schema；D01、E02 說明這兩類測試仍缺跨元件驗證。 |
| pytest：test/unit_test/flow_control | 66 passed。 |
| pytest：driver_build、ios_simctl_extension、windows_window_message | 25 passed。使用替身另核對驅動程式的失敗退出；這些測試沒有執行發布的驅動二進位檔。 |
| pytest：usb_loopback、usb_request_correlation、config_sync_causal_store、browser_extension_scaffold、signaling_badhost、sync_asset_http | 68 passed、7 skipped。瀏覽器 scaffold 測試沒有啟動瀏覽器，也未逐一核對 manifest 圖示。 |

四批選定的測試合計 **265 passed、7 skipped**。未執行完整 pytest 套件或量測本版覆蓋率。未建置 Android APK、執行 Linux guardian、啟動實體行動裝置、安裝瀏覽器擴充套件、建立真實 WebRTC 連線或部署 Kubernetes。涉及上述環境的發現依據原始碼契約及明列的替身測試，驗收欄列出修正後需要補做的檢查。

## 處理狀態

本文件只列尚未處理的發現：**一項處理完，就從上方刪除該列**，並在 `docs/updates/` 留下 `#done` 紀錄、在本節登記去向。目前沒有未處理項目。

| 編號 | 處理紀錄 | 修正提交 |
|---|---|---|
| R01、R02、R03、R08 | [U-20261127-07](docs/updates/2026-11-c.md) | `2d7f5074`、`6f91b193`、`342c623b`、`88b2a382`、`4e416fba`、`7d35f97e` |
| R04、R05、R07、D04 | [U-20261127-03](docs/updates/2026-11-c.md) | `0380712d`、`0f4e46fc`、`b6ffde37`、`7e0ab871`、`39387d7b` |
| R06、D01、D05、D07 | [U-20261127-05](docs/updates/2026-11-c.md) | `ae8ca83c`、`34b0d17f`、`8a8778ad`、`d3f31048`、`d572c9ae` |
| D02、D03、D06 | [U-20261127-02](docs/updates/2026-11-c.md) | `4e3aaa8c`、`2ef703aa`、`5da76162` |
| N01–N04 | [U-20261127-01](docs/updates/2026-11-c.md) | `e5274d77`、`c54c0aa3`、`3de6c561`、`6aabc896`、`9bd3da3d` |
| N05、N06、N07、E05、E06 | [U-20261127-06](docs/updates/2026-11-c.md) | `4492350d`、`f921d9cc`、`c7ff7641`、`ef72c388`、`bec6aaee` |
| E01–E04 | [U-20261127-04](docs/updates/2026-11-c.md) | `ff7bc338`、`8a7402a8`、`f2e1be53`、`ac9257a6` |

2026-12-04 複驗：上述修正附帶的 19 個回歸測試檔在 Windows 執行，272 passed、4 skipped（guardian journal 限 Linux；缺 `fastapi`、`setuptools`）。Android 的 Kotlin 測試（N02–N04）由 CI 的 `android-helper.yml` 執行，本機未跑；瀏覽器、Docker 映像與實體裝置仍未實測。
