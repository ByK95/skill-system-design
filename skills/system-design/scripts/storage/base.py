"""Storage backend interface.

A backend stores ONE opaque file (the SQLite database) somewhere remote and
exposes an opaque `revision` string that changes whenever the remote file
changes. The sync resolver uses revisions for optimistic concurrency:
download -> merge -> upload(expected_revision) and retry on ConflictError.

To add a backend (S3, WebDAV, Dropbox API, ...):

    from storage.base import StorageBackend, register

    @register("s3")
    class S3Backend(StorageBackend):
        def __init__(self, env): ...          # read config from env mapping
        @property
        def id(self): return f"s3:{bucket}/{key}"
        def revision(self): ...               # ETag / version id, or None if absent
        def download(self, dest): ...         # write file to dest, return revision (None if absent)
        def upload(self, src, expected_revision=None, check=True): ...

and import the module in storage/__init__.py.
"""
import abc
import os
from pathlib import Path
from typing import Mapping, Optional

_REGISTRY = {}


class ConflictError(RuntimeError):
    """The remote changed between download and upload."""


class StorageError(RuntimeError):
    """Misconfiguration or remote failure."""


class StorageBackend(abc.ABC):
    name = "base"

    def __init__(self, env: Mapping[str, str]):
        self.env = env
        self.filename = env.get("SYSDESIGN_REMOTE_NAME") or "systems.db"

    @property
    @abc.abstractmethod
    def id(self) -> str:
        """Stable identifier of the remote location (used to remember the last synced revision)."""

    @abc.abstractmethod
    def revision(self) -> Optional[str]:
        """Current remote revision, or None if the remote file does not exist."""

    @abc.abstractmethod
    def download(self, dest: Path) -> Optional[str]:
        """Write the remote file to `dest`; return its revision, or None (nothing written) if absent."""

    @abc.abstractmethod
    def upload(self, src: Path, expected_revision: Optional[str] = None, check: bool = True) -> str:
        """Replace the remote file with `src`; return the new revision.

        With check=True, raise ConflictError if the remote revision is not
        `expected_revision` (None means "expect the remote to be absent").
        """

    def _check(self, current: Optional[str], expected: Optional[str], check: bool):
        if check and current != expected:
            raise ConflictError(f"{self.id}: remote revision is {current!r}, expected {expected!r}")


def register(name):
    def deco(cls):
        cls.name = name
        _REGISTRY[name] = cls
        return cls
    return deco


def available():
    return sorted(_REGISTRY)


def get_backend(name: Optional[str] = None, env: Optional[Mapping[str, str]] = None) -> StorageBackend:
    env = env if env is not None else os.environ
    name = name or env.get("SYSDESIGN_STORAGE")
    if not name:
        raise StorageError(f"no storage configured: set SYSDESIGN_STORAGE to one of {available()}")
    if name not in _REGISTRY:
        raise StorageError(f"unknown storage {name!r}; available: {available()}")
    return _REGISTRY[name](env)
