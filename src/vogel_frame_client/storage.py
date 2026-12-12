import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class EtagStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> str | None:
        if not self._path.exists():
            return None
        try:
            value = self._path.read_text(encoding="utf-8").strip()
            return value or None
        except OSError as exc:
            log.warning("Konnte ETag nicht lesen (%s) – starte ohne Cache.", exc)
            return None

    def save(self, etag: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(etag, encoding="utf-8")
        os.replace(tmp_path, self._path)