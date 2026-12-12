import logging
import os
import signal
import sys
import threading

from vogel_frame_client.api import FetchStatus, FrameApiClient
from vogel_frame_client.config import ClientConfig
from vogel_frame_client.display import InkyDisplayAdapter
from vogel_frame_client.storage import EtagStore

log = logging.getLogger(__name__)


def configure_logging() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main() -> None:
    configure_logging()

    try:
        config = ClientConfig.from_env()
    except ValueError as exc:
        log.error("Ungültige Konfiguration: %s", exc)
        sys.exit(1)

    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        log.info("Signal %s empfangen... beende sauber.", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    store = EtagStore(config.etag_path)
    api = FrameApiClient(config.frame_url, config.api_token, config.request_timeout_seconds)
    display = InkyDisplayAdapter(rotate_180=config.rotate_180)

    last_etag = None if config.force_refresh_on_start else store.load()
    if last_etag:
        log.info("Gespeicherten ETag geladen.")

    while not stop_event.is_set():
        result = api.fetch(last_etag)

        if result.status is FetchStatus.UPDATED and result.image_bytes:
            try:
                elapsed, mode = display.render_png(result.image_bytes)
                log.info(
                    "Display aktualisiert in %.1f s (Modus=%s, %d KB, ETag vorhanden=%s)",
                    elapsed,
                    mode,
                    len(result.image_bytes) // 1024,
                    bool(result.etag),
                )
                if result.etag:
                    last_etag = result.etag
                    store.save(result.etag)
            except Exception as exc:
                error_message = str(exc)
                if config.api_token:
                    error_message = error_message.replace(config.api_token, "[REDACTED]")
                log.error(
                    "Fehler beim Anzeigen des Frames (%s): %s",
                    type(exc).__name__,
                    error_message,
                )
        elif result.status is FetchStatus.NOT_MODIFIED:
            log.debug("304 Not Modified.")

        stop_event.wait(config.poll_interval_seconds)


if __name__ == "__main__":
    main()