from dataclasses import dataclass
from enum import Enum, auto
import logging
import ssl
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MB Schutzlimit


class FetchStatus(Enum):
    UPDATED = auto()
    NOT_MODIFIED = auto()
    ERROR = auto()


@dataclass(frozen=True, slots=True)
class FetchResult:
    status: FetchStatus
    image_bytes: bytes | None = None
    etag: str | None = None


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl) -> None:
        return None


class FrameApiClient:
    def __init__(self, frame_url: str, api_token: str, timeout_seconds: int) -> None:
        self._url = frame_url
        self._token = api_token
        self._timeout = timeout_seconds
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            _NoRedirectHandler(),
        )

    def fetch(self, current_etag: str | None) -> FetchResult:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "vogel-frame-client/1.0",
            "Accept": "image/png",
        }
        if current_etag:
            headers["If-None-Match"] = current_etag

        req = urllib.request.Request(self._url, headers=headers, method="GET")
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                content_type = resp.headers.get("Content-Type", "")
                if "image/png" not in content_type.lower():
                    raise ValueError(f"Unerwarteter Content-Type: {content_type}")

                data = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(data) > MAX_RESPONSE_BYTES:
                    raise ValueError("Antwort überschreitet 5-MB-Limit.")

                raw_etag = resp.headers.get("ETag")
                new_etag = raw_etag.strip() if raw_etag else None
                return FetchResult(FetchStatus.UPDATED, image_bytes=data, etag=new_etag)
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return FetchResult(FetchStatus.NOT_MODIFIED, etag=current_etag)
            if 300 <= exc.code < 400:
                log.warning("Unerwarteter HTTP-%s-Redirect blockiert.", exc.code)
            elif exc.code == 401:
                log.error("HTTP 401 Unauthorized – API_TOKEN auf dem Pi prüfen!")
            elif exc.code == 503:
                log.warning("HTTP 503 – Server hat noch keinen Frame bereit.")
            else:
                log.warning("HTTP %s beim Abruf vom Server.", exc.code)
            return FetchResult(FetchStatus.ERROR, etag=current_etag)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            log.warning("Abruf fehlgeschlagen: %s", exc)
            return FetchResult(FetchStatus.ERROR, etag=current_etag)