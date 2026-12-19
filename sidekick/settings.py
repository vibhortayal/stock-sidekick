"""Local settings from a .env file in the current folder (git-ignored). Values in the shell win."""

import os
from pathlib import Path


def load_env_file(path: Path | str = ".env") -> list[str]:
    """Set each NAME=value line that the environment does not have yet. Return the names that were set."""
    path = Path(path)
    if not path.is_file():
        return []
    added = []
    for line in path.read_text().splitlines():
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or line.lstrip().startswith("#") or not name.replace("_", "").isalnum():
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name not in os.environ:
            os.environ[name] = value
            added.append(name)
    return added
