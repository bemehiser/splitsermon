"""Per-user state that is not part of any project: which project was open last."""

import json
from pathlib import Path

LAST_PROJECT_FILENAME = "last_project.json"


def load_last_project(user_dir: Path) -> Path | None:
    """Return the most recently opened project folder, if it still exists."""
    try:
        data = json.loads((Path(user_dir) / LAST_PROJECT_FILENAME).read_text(encoding="utf-8"))
        root = Path(data["last_project"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return None
    return root if root.is_dir() else None


def save_last_project(user_dir: Path, root: Path) -> None:
    user_dir = Path(user_dir)
    user_dir.mkdir(parents=True, exist_ok=True)
    (user_dir / LAST_PROJECT_FILENAME).write_text(
        json.dumps({"last_project": str(root)}, indent=2) + "\n", encoding="utf-8"
    )
