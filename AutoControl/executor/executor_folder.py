from pathlib import Path

from je_auto_control import execute_files, get_dir_files_as_list

# Resolved from this script's location, so the project still runs after it is moved.
KEYWORD_DIR = Path(__file__).resolve().parent.parent / "keyword"

# bad_*.json files are refused on purpose; executor_bad_file.py shows what that looks like.
execute_files([
    file for file in get_dir_files_as_list(str(KEYWORD_DIR))
    if not Path(file).name.startswith("bad_")
])
