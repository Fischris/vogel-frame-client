import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class EtagStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> str | None:
        try:
            if not self._path.exists():
                return None
            value = self._path.read_text(encoding="utf-8").strip()
            return value or None
        except OSError as exc:
            log.warning(
                "Konnte ETag nicht lesen (%s) – starte ohne Cache.",
                type(exc).__name__,
            )
            return None

    def save(self, etag: str) -> None:
        tmp_path = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path.write_text(etag, encoding="utf-8")
            os.replace(tmp_path, self._path)
        except OSError as exc:
            log.warning("Konnte ETag nicht speichern (%s).", type(exc).__name__)
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                log.debug("Temporäre ETag-Datei konnte nicht entfernt werden.")