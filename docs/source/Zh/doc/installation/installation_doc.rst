====
安裝
====

需要 Python 3.11 或更新版本。

.. code-block:: bash

   python -m pip install je_auto_control            # 除了視窗以外的全部功能
   python -m pip install "je_auto_control[gui]"     # 包含視窗

匯入套件時不會載入視窗的函式庫，所以腳本與伺服器不需要 ``[gui]``。開啟視窗：

.. code-block:: bash

   python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"

各平台說明
==========

**Windows 10 與 11** 不論 x64 或 ARM64，都不需要安裝其他東西。以系統管理員身分執行的程式，只接受同樣以系統管理員身分執行的腳本輸入。
遇到會忽略模擬輸入的程式時，安裝 `Interception <https://github.com/oblitum/Interception>`_ 驅動程式，並把
``JE_AUTOCONTROL_WIN32_BACKEND`` 設為 ``interception``。

**macOS 10.15 或更新版本** 需要兩項權限。請在「系統設定 → 隱私權與安全性」中，允許執行 Python 的程式使用 **輔助使用** （輸入與錄製）與
**螢幕錄製** （擷取畫面），然後重新開啟該程式。

**Linux，X11。** 在 Debian 與 Ubuntu 上，安裝前先執行：

.. code-block:: bash

   sudo apt-get install cmake libssl-dev

遇到會忽略模擬輸入的程式時，把 ``JE_AUTOCONTROL_LINUX_BACKEND`` 設為 ``uinput``。你的帳號需要 ``/dev/uinput`` 的寫入權限。

**Linux，Wayland** 會限制程式能做的事，所以有些地方和 X11 不同：

- *輸入* 經由桌面入口（``libei``），桌面會詢問你一次。如果拒絕，輸入就會停止，也不會改用其他方式送出；``reset_native_input()``
  會再詢問一次。沒有 ``libei`` 時，使用 ``ydotool`` 1.0 或更新版本與 ``wtype``。
- *擷取畫面* 需要 ``grim``、``gnome-screenshot`` 或 ``spectacle``。沒有這些程式時會使用桌面入口，可能每次都會詢問。
- *錄製* 預設關閉，直到用 ``JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES`` 指定允許讀取的裝置。
- *其他程式的視窗* 無法列出或移動。

如果要操作的程式可以在 XWayland 下執行，``JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11`` 會把它當作 X11 處理。

**FreeBSD、OpenBSD 與 NetBSD** 經由 X11 運作。圖片、OCR 與加密功能需要從 ports 安裝 Pillow、OpenCV 與 cryptography。

**Android 與 iOS** 裝置從電腦控制，請看 :doc:`/Zh/doc/mobile/mobile_doc`。

選用功能
========

``python -m pip install "je_auto_control[gui,webrtc]"`` 可以一次加入多項。

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - 名稱
     - 加入的功能
   * - ``gui``
     - 桌面視窗（PySide6），請看 :doc:`/Zh/doc/gui/gui_doc`
   * - ``webrtc``
     - 經由 WebRTC 的遠端桌面與 USB 共用（aiortc、av）
   * - ``signaling``
     - 讓 WebRTC 兩端找到彼此並同步設定的伺服器（fastapi、uvicorn）
   * - ``discovery``
     - 在區域網路上尋找遠端桌面主機（zeroconf）
   * - ``pdf``、``office``
     - 讀取 PDF、Excel、Word 與 PowerPoint 檔案
   * - ``fuzzy``、``locale``
     - 近似文字比對，以及其他語言的日期與數字
   * - ``s3``、``audio``
     - 把結果存到 S3，以及控制系統音量
   * - ``accessibility``
     - 在 Windows 上更快讀取控制項名稱（comtypes）

OCR 引擎與模型供應商要另外安裝。辨識文字需要 Tesseract、EasyOCR 或 PaddleOCR（請看
:doc:`/Zh/doc/ocr_backends/ocr_backends_doc`）；用描述尋找東西需要 ``anthropic`` 或 ``openai`` 與它的 API 金鑰。

檢查哪些功能可用
================

.. code-block:: python

   import je_auto_control as ac
   from je_auto_control.api import BackendContext, probe_capabilities

   print(probe_capabilities(BackendContext.current()).to_dict())    # 不會要求權限，也不會擷取畫面
   print(ac.run_diagnostics().to_dict())                            # 會實際試用

接下來
======

:doc:`/Zh/doc/quickstart/quickstart_doc` 說明最初的幾個步驟，:doc:`/Zh/doc/configuration/configuration_doc` 列出所有設定。
