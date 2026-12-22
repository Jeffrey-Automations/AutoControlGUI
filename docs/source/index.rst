===========
AutoControl
===========

**AutoControl** controls the mouse and keyboard, finds things on the screen by name, picture, text or description, and
runs flows written in JSON or Python. It works on Windows, macOS and Linux (X11 and Wayland), and with Android and iOS
devices connected to the computer.

.. code-block:: bash

   python -m pip install je_auto_control

.. code-block:: python

   import je_auto_control as ac

   ac.click_accessibility_element(name="Save")
   ac.write("Hello")

New here? Start with :doc:`getting_started/installation` and :doc:`getting_started/quickstart`. The user guide is ordered by
what you want to do.

中文讀者請從 :doc:`安裝 <Zh/doc/installation/installation_doc>` 與 :doc:`快速開始 <Zh/doc/quickstart/quickstart_doc>` 開始。

.. toctree::
   :maxdepth: 1
   :caption: Getting started

   getting_started/installation
   getting_started/quickstart
   getting_started/run_in_ci

.. toctree::
   :maxdepth: 1
   :caption: User guide

   Eng/eng_index

.. toctree::
   :maxdepth: 1
   :caption: 繁體中文

   Zh/zh_index

.. toctree::
   :maxdepth: 1
   :caption: API reference

   API/api_index

Links
=====

* `PyPI <https://pypi.org/project/je_auto_control/>`_
* `GitHub <https://github.com/Jeffrey-Automations/AutoControlGUI>`_
* :ref:`genindex` and :ref:`search`
