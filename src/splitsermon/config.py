"""Per-project configuration stored as config.json in the project root."""

import json
import os
from pathlib import Path
from typing import Any

CONFIG_FILENAME = "config.json"
CONFIG_VERSION = 1

# Paths are relative to the project root unless they are absolute.
DEFAULTS: dict[str, Any] = {
    "recordings_dir": "recordings",
    "exports_dir": "exports",
    "temp_dir": "temp",  # raw recordings are written here until they are finished
    "recording_channels": "mono",  # "mono" or "stereo"
    "mp3_bitrate_kbps": 128,  # average bitrate of exported mp3 files
    # Default track titles by position; later tracks are named track_<number>. A date is added.
    "metadata_titles": ["sermonette", "announcements", "sermon"],
    "metadata_genre": "Speech",  # ID3v1 genre 101
}


class Config:
    """Settings that are written to disk every time one is changed."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._values = self._load()
        self._save()

    def _load(self) -> dict[str, Any]:
        loaded: dict[str, Any] = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = None
            if isinstance(data, dict):
                loaded = data
            else:
                # Keep the unreadable file instead of overwriting it.
                self.path.replace(self.path.with_name(self.path.name + ".corrupt"))
        values = {**DEFAULTS, **loaded}
        values.setdefault("config_version", CONFIG_VERSION)
        return values

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self._values, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, key: str) -> Any:
        return self._values[key]

    def set(self, key: str, value: Any) -> None:
        self._values[key] = value
        self._save()

    def default(self, key: str) -> Any:
        return DEFAULTS[key]

    def is_default(self, key: str) -> bool:
        return self._values[key] == DEFAULTS[key]

    def reset(self, key: str) -> None:
        self.set(key, DEFAULTS[key])
