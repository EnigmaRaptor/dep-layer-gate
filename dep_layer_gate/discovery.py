"""Select source files by tracked path, language and repository globs."""

import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from .config import EXTENSIONS, ConfigError, InputError


def listing(base):
    try:
        git = subprocess.run(["git", "ls-files", "-z"], cwd=base,
                             capture_output=True, env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        git = None
    if git is not None:
        if git.returncode == 0:
            return sorted(set(git.stdout.decode("utf-8").split("\0")) - {""})
        if b"not a git repository" not in git.stderr:
            raise InputError("git ls-files failed")

    def fail(error):
        raise error

    paths = []
    for directory, dirs, files in os.walk(base, onerror=fail):
        if ".git" in dirs:
            dirs.remove(".git")
        paths.extend((Path(directory) / f).relative_to(base).as_posix() for f in files)
    return sorted(paths)


@lru_cache(maxsize=4096)
def glob(pattern):
    parts = re.split(r"(\*\*/|\*\*|\*|\?)", pattern.removeprefix("./"))
    symbols = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(symbols.get(part, re.escape(part)) for part in parts), re.S)


def select(doc, paths):
    sources = {name: {} for name in EXTENSIONS}
    for file in paths:
        if any(glob(item["glob"]).fullmatch(file) for item in doc.get("exclude", [])):
            continue
        for root in doc["roots"]:
            adapter = root["adapter"]
            if ((root["path"] == "." or file.startswith(root["path"] + "/"))
                    and file.endswith(EXTENSIONS[adapter])):
                if file in sources[adapter]:
                    raise ConfigError(f"{file} is under multiple {adapter} roots")
                sources[adapter][file] = root
    return sources
