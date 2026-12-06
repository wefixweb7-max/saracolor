"""Storage abstraction. The MVP uses local temp files; swap in S3/GCS by implementing StorageBackend."""
import os
import re
import shutil
import tempfile
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_NAME_RE = re.compile(r"^[a-z0-9_.]+$")


class StorageBackend(ABC):
    @abstractmethod
    def put(self, image_id: str, name: str, data: bytes) -> None: ...

    @abstractmethod
    def read(self, image_id: str, name: str) -> Optional[bytes]: ...

    @abstractmethod
    def exists(self, image_id: str, name: str) -> bool: ...

    @abstractmethod
    def touch(self, image_id: str) -> None: ...

    @abstractmethod
    def delete(self, image_id: str) -> None: ...

    @abstractmethod
    def purge_expired(self, ttl_seconds: float) -> int: ...

    @abstractmethod
    def healthcheck(self) -> bool: ...


class LocalTempStorage(StorageBackend):
    """One directory per image id under the configured temp root."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _dir(self, image_id: str) -> Path:
        if not _ID_RE.match(image_id):
            raise ValueError("invalid image id")
        return self.root / image_id

    @staticmethod
    def _check_name(name: str) -> str:
        if not _NAME_RE.match(name):
            raise ValueError("invalid blob name")
        return name

    def put(self, image_id: str, name: str, data: bytes) -> None:
        d = self._dir(image_id)
        d.mkdir(parents=True, exist_ok=True)
        target = d / self._check_name(name)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, target)       # atomic: readers never see half-written files
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def read(self, image_id: str, name: str) -> Optional[bytes]:
        try:
            return (self._dir(image_id) / self._check_name(name)).read_bytes()
        except FileNotFoundError:
            return None

    def exists(self, image_id: str, name: str) -> bool:
        return (self._dir(image_id) / self._check_name(name)).is_file()

    def touch(self, image_id: str) -> None:
        try:
            os.utime(self._dir(image_id))
        except OSError:
            pass

    def delete(self, image_id: str) -> None:
        shutil.rmtree(self._dir(image_id), ignore_errors=True)

    def purge_expired(self, ttl_seconds: float) -> int:
        now, removed = time.time(), 0
        for child in self.root.iterdir():
            try:
                if child.is_dir() and _ID_RE.match(child.name) and now - child.stat().st_mtime > ttl_seconds:
                    shutil.rmtree(child, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
        return removed

    def healthcheck(self) -> bool:
        try:
            fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".health_")
            os.close(fd)
            os.unlink(tmp)
            return True
        except OSError:
            return False
