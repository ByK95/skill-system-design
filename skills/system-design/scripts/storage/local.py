"""Folder backend: a plain directory (works with Dropbox/iCloud/Drive-for-desktop synced folders)."""
import hashlib
import os
from pathlib import Path

from .base import StorageBackend, StorageError, register


@register("local")
class LocalFolderBackend(StorageBackend):
    def __init__(self, env):
        super().__init__(env)
        d = env.get("SYSDESIGN_LOCAL_DIR")
        if not d:
            raise StorageError("local storage needs SYSDESIGN_LOCAL_DIR")
        self.path = Path(d).expanduser() / self.filename

    @property
    def id(self):
        return f"local:{self.path}"

    @staticmethod
    def _hash(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()[:16]

    def revision(self):
        return self._hash(self.path.read_bytes()) if self.path.exists() else None

    def download(self, dest):
        if not self.path.exists():
            return None
        data = self.path.read_bytes()
        Path(dest).write_bytes(data)
        return self._hash(data)

    def upload(self, src, expected_revision=None, check=True):
        self._check(self.revision(), expected_revision, check)
        data = Path(src).read_bytes()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".uploading")
        tmp.write_bytes(data)
        os.replace(tmp, self.path)  # atomic on the same filesystem
        return self._hash(data)
