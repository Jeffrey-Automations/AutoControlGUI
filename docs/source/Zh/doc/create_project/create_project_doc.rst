========
建立專案
========

.. code-block:: bash

   python -m je_auto_control --create_project path/to/project

.. code-block:: python

   import je_auto_control as ac

   ac.create_project_dir("path/to/project")                     # 建立 path/to/project/AutoControl
   ac.create_project_dir("path/to/project", "MyFlows")          # 建立 path/to/project/MyFlows

.. code-block:: text

   AutoControl/
     keyword/
       keyword1.json           輸入文字並產生報告
       keyword2.json           移動滑鼠並產生報告
       bad_keyword_1.json      會被拒絕，用來示範被拒絕的樣子
     executor/
       executor_one_file.py    執行 keyword1.json
       executor_folder.py      執行 keyword/ 中除了 bad_*.json 以外的所有檔案
       executor_bad_file.py    執行 bad_keyword_1.json，並以錯誤結束

這些範例真的會移動滑鼠並輸入文字到最前面的視窗。執行之前，請先開啟一個空白的編輯器。

已經存在的檔案不會更動；``overwrite=True`` 會取代它們。函式會傳回寫入與略過的檔案。腳本從自己的位置尋找 ``keyword/``，所以專案可以移動。
