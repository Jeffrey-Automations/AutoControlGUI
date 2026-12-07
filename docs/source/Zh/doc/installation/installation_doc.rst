==========
安裝指南
==========

從 PyPI 安裝
============

.. code-block:: bash

   pip install je_auto_control

系統需求
========

* Python 3.11 以上版本
* pip 19.3 以上版本

安裝桌面 GUI 支援
=================

.. code-block:: bash

   pip install "je_auto_control[gui]"
   python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"

GUI（ ``start_autocontrol_gui()`` ）開啟期間會暫停自動循環垃圾回收，改由 GUI 主執行緒計時器定期執行，
並於程式關閉時還原，以避免背景執行緒在 Windows 上觸發 PySide6 6.12 的延後刪除中止問題。
單純 ``import je_auto_control`` 完全不受影響，也不會載入 Qt。

選配擴充套件
============

.. code-block:: bash

   pip install "je_auto_control[webrtc,signaling,discovery]"
   pip install "je_auto_control[pdf,office,fuzzy,locale,s3,audio]"
   pip install "je_auto_control[accessibility]"   # Windows UIA (comtypes)

Linux 與 Wayland 前置套件
=========================

在 Debian／Ubuntu 上請先安裝編譯前置套件：

.. code-block:: bash

   sudo apt-get install cmake libssl-dev

Wayland 環境下建議安裝對應合成器的截圖工具（ ``grim`` 、 ``gnome-screenshot`` 或 ``spectacle`` ）
或確認 ``xdg-desktop-portal`` 運作中；原生輸入請安裝 ``libei`` ／ ``liboeffis`` （或 ``ydotool >= 1.0`` ＋ ``wtype`` ）。

支援平台總覽
============

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - 平台
     - 說明
   * - Windows 10 / 11
     - 完整支援（Win32 ctypes ＋ 選配 Interception；ARM64 暫缺 ``cryptography`` 相關功能）
   * - macOS 10.15+
     - pyobjc / Quartz（錄製功能需授予「輔助使用」權限）
   * - Linux (X11 / Wayland)
     - X11 完整支援；Wayland 支援輸入與截圖（不支援跨視窗管理）
   * - FreeBSD / BSD
     - 經 ``python-Xlib`` 支援 X11 輸入、錄製與視窗管理
   * - Android / iOS
     - 實驗性橋接（ADB / ``uiautomator2`` 與 WebDriverAgent / ``simctl`` ）
