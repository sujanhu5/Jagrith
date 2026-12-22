"""Safe, read-only access to the files of the project being checked."""
from __future__ import annotations

from pathlib import Path

from .model import ToolError

MAX_FILE_BYTES = 1_000_000
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "tests", "test", ".pytest_cache"}


class Project:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ToolError(f"{root} is not a folder")

    def _inside(self, path: Path) -> bool:
        # Links that lead outside the project are never followed.
        return path.resolve().is_relative_to(self.root)

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def exists(self, rel: str) -> bool:
        path = self.root / rel
        return path.is_file() and self._inside(path)

    def is_dir(self, rel: str) -> bool:
        path = self.root / rel
        return path.is_dir() and self._inside(path)

    def read(self, rel: str) -> str:
        path = self.root / rel
        if not self.exists(rel):
            raise ToolError(f"{rel} was not found")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"{rel} is too large to check safely")
        try:
            return path.read_text("utf-8-sig")
        except UnicodeDecodeError:
            raise ToolError(f"{rel} is not a UTF-8 text file") from None

    def find(self, folder: str, suffix: str) -> list[str]:
        """Files under a folder. Test code and installed packages are skipped."""
        base = (self.root / folder).resolve()
        if not base.is_dir() or not base.is_relative_to(self.root):
            return []
        found = []
        for path in base.rglob(f"*{suffix}"):
            inner = path.relative_to(base).parts
            if path.is_file() and self._inside(path) and not SKIP_DIRS & set(inner[:-1]):
                found.append(path.relative_to(self.root).as_posix())
        return sorted(found)
