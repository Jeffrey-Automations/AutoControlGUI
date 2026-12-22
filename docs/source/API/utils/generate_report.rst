=======
Reports
=======

Guide: :doc:`/Eng/doc/generate_report/generate_report_doc`. Turn recording on first, with
``test_record_instance.set_record_enable(True)``.

.. function:: generate_html_report(html_name="default_name")

   Writes ``<name>.html``.

.. function:: generate_json_report(json_file_name="default_name")

   Writes ``<name>_success.json`` and ``<name>_failure.json``.

.. function:: generate_xml_report(xml_file_name="default_name")

   Writes ``<name>_success.xml`` and ``<name>_failure.xml``.

.. function:: generate_html()

   The HTML as text.

.. function:: generate_json()

   Two dictionaries, for the steps that worked and those that failed.

.. function:: generate_xml()

   Two XML texts, for the steps that worked and those that failed.
