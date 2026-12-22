不必選門檻的圖片比對
====================

``match_template_all`` 需要 ``min_score``。太低會傳回相似的東西，太高會漏掉不同主題或大小的目標，而正確的值隨圖片與畫面而不同。
``match_auto`` 從畫面求出這個值：

.. code-block:: python

    from je_auto_control import auto_threshold, match_auto

    for hit in match_auto("save_button.png", floor=0.5):
        print(hit.center, hit.score)

    info = auto_threshold("save_button.png")
    # {"threshold": 0.8, "separability": 0.36, "n_above": 2}
    if info["separability"] < 0.25:
        print("可能不在畫面上")

它取畫面每個位置附近的最佳分數，把門檻放在這些分數之間最大的落差。目標在落差之上，其他東西在落差之下。

``match_auto`` 每個位置傳回一個 ``Match``\ ，分數高的在前，最多 ``max_results`` 個。門檻不會低於 ``floor``\ ，所以畫面上沒有目標時不會傳回雜訊。
兩個目標看起來差很多時，例如一個是一般狀態、一個是醒目狀態，落差可能落在它們之間；這時請給 ``match_template_all`` 一個 ``min_score``\ 。

``separability`` 是落差占分數範圍的比例，從 0 到 1。目標存在時通常在 0.35 左右；低於 0.25 時，不要相信這個門檻。``n_above`` 是高於門檻的位置數量。

``haystack`` 可改為搜尋一張圖片，\ ``region`` 只搜尋畫面的一部分。

執行器指令
----------

``AC_match_auto`` （\ ``template`` / ``floor`` / ``max_results`` / ``region`` / ``method``\ ）傳回 ``{count, matches}``\ ，
``AC_auto_threshold`` （\ ``template`` / ``region`` / ``method``\ ）傳回 ``{found, info}``\ 。MCP 工具是 ``ac_match_auto`` 與
``ac_auto_threshold`` （唯讀），腳本編輯器的 **Image** 分類下也有這兩個指令。
