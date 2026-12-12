import io
import logging
import time

from PIL import Image

log = logging.getLogger(__name__)

MAX_IMAGE_DIMENSION = 4096


class InkyDisplayAdapter:
    def __init__(self, rotate_180: bool = False) -> None:
        from inky.auto import auto

        self._rotate_180 = rotate_180
        self._display = auto(ask_user=False)
        log.info(
            "Display erkannt: %s (%sx%s, Farbe=%s)",
            type(self._display).__name__,
            self._display.width,
            self._display.height,
            self._display.colour,
        )

    def render_png(self, png_bytes: bytes) -> tuple[float, str]:
        t0 = time.monotonic()
        with Image.open(io.BytesIO(png_bytes)) as raw_img:
            if raw_img.format != "PNG":
                raise ValueError("Die Antwort enthält kein PNG-Bild.")
            if (
                raw_img.width > MAX_IMAGE_DIMENSION
                or raw_img.height > MAX_IMAGE_DIMENSION
            ):
                raise ValueError(
                    f"Bildabmessungen außerhalb des Limits: {raw_img.size}"
                )

            raw_img.load()
            img: Image.Image = raw_img

            if img.size != self._display.resolution:
                log.warning(
                    "Bildgröße %s weicht von Display %s ab. Skaliere nach....",
                    img.size,
                    self._display.resolution,
                )
                img = img.resize(self._display.resolution, Image.Resampling.NEAREST)

            if self._rotate_180:
                img = img.rotate(180)

            # Modus "P" bleibt erhalten -> inky_e673 überspringt eigenes Dithering
            self._display.set_image(img)
            self._display.show()
            mode = img.mode

        return time.monotonic() - t0, mode