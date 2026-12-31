"""A project is a folder with its own configuration. All paths are based on its root."""

from pathlib import Path

from splitservice.config import CONFIG_FILENAME, Config


class Project:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.config = Config(self.root / CONFIG_FILENAME)

    @property
    def name(self) -> str:
        return self.root.name

    def resolve(self, key: str) -> Path:
        """Return the absolute path for a directory setting such as recordings_dir."""
        path = Path(self.config.get(key))
        return path if path.is_absolute() else self.root / path

    def set_dir(self, key: str, directory: Path) -> None:
        """Store a directory, relative to the project root when it is inside it."""
        directory = Path(directory).resolve()
        try:
            stored = directory.relative_to(self.root).as_posix()
        except ValueError:
            stored = str(directory)
        self.config.set(key, stored)
