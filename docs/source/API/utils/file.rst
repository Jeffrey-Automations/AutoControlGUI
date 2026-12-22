============
Action files
============

.. function:: read_action_json(json_file_path)

   Reads an action file and returns its steps.

.. function:: write_action_json(json_save_path, action_json)

   Writes steps to an action file.

.. function:: get_dir_files_as_list(dir_path=None, default_search_file_extension=".json")

   The full paths of the files with this ending, from the folder and the folders in it, in sorted order.

   :param str dir_path: the folder; without one, the current folder

   A link that leads out of the folder is not followed.

.. function:: create_project_dir(project_path=None, parent_name="AutoControl", overwrite=False)

   Makes a folder with example flows and scripts. See :doc:`/Eng/doc/create_project/create_project_doc`.
