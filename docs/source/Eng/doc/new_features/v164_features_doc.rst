Match a Picture without Choosing a Threshold
============================================

``match_template_all`` needs a ``min_score``. Too low returns look-alikes, too high misses a target in another theme or
size, and the right value differs per picture and per screen. ``match_auto`` derives it from the screen:

.. code-block:: python

    from je_auto_control import auto_threshold, match_auto

    for hit in match_auto("save_button.png", floor=0.5):
        print(hit.center, hit.score)

    info = auto_threshold("save_button.png")
    # {"threshold": 0.8, "separability": 0.36, "n_above": 2}
    if info["separability"] < 0.25:
        print("probably not on the screen")

It takes the best score near each place of the screen and puts the threshold into the widest gap between two of them. The
targets are above the gap, everything else is below.

``match_auto`` returns one ``Match`` per place, best first, at most ``max_results``. The threshold never goes below
``floor``, so a screen without the target does not return noise. Where two targets look very different, one plain and one
highlighted for example, the gap can fall between them: give ``match_template_all`` a ``min_score`` then.

``separability`` is the share of the score range the gap takes, from 0 to 1. Around 0.35 is usual for a target that is
there; below 0.25, do not trust the threshold. ``n_above`` is the number of places above it.

``haystack`` searches a picture instead of the screen, ``region`` a part of the screen.

Executor commands
-----------------

``AC_match_auto`` (``template`` / ``floor`` / ``max_results`` / ``region`` / ``method``) returns ``{count, matches}`` and
``AC_auto_threshold`` (``template`` / ``region`` / ``method``) returns ``{found, info}``. The MCP tools are ``ac_match_auto``
and ``ac_auto_threshold`` (read-only), and the Script Builder has both under **Image**.
