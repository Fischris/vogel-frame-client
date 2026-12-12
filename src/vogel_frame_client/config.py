from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


@dataclass(frozen=True, slots=True)
class ClientConfig:
    frame_url: str
    api_token: str = field(repr=False)
    poll_interval_seconds: int
    request_timeout_seconds: int
    rotate_180: bool
    force_refresh_on_start: bool
    etag_path: Path

    @classmethod
    def from_env(cls) -> "ClientConfig":
        frame_url = _require_env("FRAME_URL")
        parsed = urlparse(frame_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(
                f"FRAME_URL muss eine gültige https://-URL sein (erhalten: '{frame_url}')."
            )

        api_token = _require_env("API_TOKEN")
        poll_interval = max(10, _parse_int("POLL_INTERVAL_SECONDS", default=60))
        timeout = max(5, _parse_int("REQUEST_TIMEOUT_SECONDS", default=20))
        rotate_180 = _parse_bool("ROTATE_180", default=False)
        force_on_start = _parse_bool("FORCE_REFRESH_ON_START", default=False)
        data_dir = Path(os.getenv("DATA_DIR", "/data"))

        return cls(
            frame_url=frame_url,
            api_token=api_token,
            poll_interval_seconds=poll_interval,
            request_timeout_seconds=timeout,
            rotate_180=rotate_180,
            force_refresh_on_start=force_on_start,
            etag_path=data_dir / "etag.txt",
        )


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Pflicht-Umgebungsvariable '{name}' fehlt.")
    return value


def _parse_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Umgebungsvariable '{name}' muss eine Ganzzahl sein.") from exc


def _parse_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")