import importlib
import inspect
import io
import os
from pathlib import Path
import pkgutil
import sys
import tempfile
import types
from typing import get_type_hints
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from PIL import Image

from vogel_frame_client.api import FetchStatus, FrameApiClient
from vogel_frame_client.config import ClientConfig
from vogel_frame_client.display import InkyDisplayAdapter
from vogel_frame_client.storage import EtagStore
import vogel_frame_client


class ClientConfigTests(unittest.TestCase):
    def test_defaults_and_token_repr(self) -> None:
        with patch.dict(
            os.environ,
            {"FRAME_URL": "https://example.test/frame", "API_TOKEN": "secret-token"},
            clear=True,
        ):
            config = ClientConfig.from_env()

        self.assertEqual(config.frame_url, "https://example.test/frame")
        self.assertEqual(config.api_token, "secret-token")
        self.assertEqual(config.poll_interval_seconds, 60)
        self.assertEqual(config.request_timeout_seconds, 20)
        self.assertFalse(config.rotate_180)
        self.assertFalse(config.force_refresh_on_start)
        self.assertEqual(config.etag_path, Path("/data/etag.txt"))
        self.assertNotIn("secret-token", repr(config))

    def test_custom_values_and_writable_data_path(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as data_dir:
            with patch.dict(
                os.environ,
                {
                    "FRAME_URL": "https://example.test/frame",
                    "API_TOKEN": "secret-token",
                    "POLL_INTERVAL_SECONDS": "5",
                    "REQUEST_TIMEOUT_SECONDS": "3",
                    "ROTATE_180": "yes",
                    "FORCE_REFRESH_ON_START": "1",
                    "DATA_DIR": data_dir,
                },
                clear=True,
            ):
                config = ClientConfig.from_env()

        self.assertEqual(config.poll_interval_seconds, 10)
        self.assertEqual(config.request_timeout_seconds, 5)
        self.assertTrue(config.rotate_180)
        self.assertTrue(config.force_refresh_on_start)
        self.assertEqual(config.etag_path, Path(data_dir) / "etag.txt")

    def test_rejects_missing_or_invalid_configuration(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "FRAME_URL"):
                ClientConfig.from_env()

        base_env = {"FRAME_URL": "https://example.test/frame", "API_TOKEN": "secret"}
        for key, value in (
            ("FRAME_URL", "http://example.test/frame"),
            ("POLL_INTERVAL_SECONDS", "many"),
            ("ROTATE_180", "sometimes"),
            ("DATA_DIR", "/app/data"),
        ):
            env = {**base_env, key: value}
            with self.subTest(key=key), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(ValueError) as error:
                    ClientConfig.from_env()
                self.assertNotIn("secret", str(error.exception))


class FrameApiClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = FrameApiClient(
            "https://example.test/frame", "secret-token", timeout_seconds=7
        )

    def _response(self, data: bytes = b"png-data", etag: str = '"frame-v1"') -> MagicMock:
        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Content-Type": "image/png; charset=binary", "ETag": etag}
        response.read.return_value = data
        return response

    def test_200_returns_image_and_etag_and_sends_token(self) -> None:
        response = self._response()
        with patch.object(self.client._opener, "open", return_value=response) as open_request:
            result = self.client.fetch('"frame-v0"')

        self.assertEqual(result.status, FetchStatus.UPDATED)
        self.assertEqual(result.image_bytes, b"png-data")
        self.assertEqual(result.etag, '"frame-v1"')
        request = open_request.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-token")
        self.assertEqual(request.get_header("If-none-match"), '"frame-v0"')
        self.assertEqual(open_request.call_args.kwargs["timeout"], 7)

    def test_304_preserves_current_etag(self) -> None:
        not_modified = HTTPError(
            "https://example.test/frame", 304, "Not Modified", {}, None
        )
        with patch.object(self.client._opener, "open", side_effect=not_modified):
            result = self.client.fetch('"frame-v1"')

        self.assertEqual(result.status, FetchStatus.NOT_MODIFIED)
        self.assertEqual(result.etag, '"frame-v1"')

    def test_http_and_transport_errors_return_error_without_logging_token(self) -> None:
        for status in (401, 404, 500, 503):
            server_error = HTTPError(
                "https://example.test/frame", status, "Error", {}, None
            )
            with self.subTest(status=status), patch.object(
                self.client._opener, "open", side_effect=server_error
            ):
                with self.assertLogs("vogel_frame_client.api", level="WARNING") as logs:
                    result = self.client.fetch(None)
                self.assertEqual(result.status, FetchStatus.ERROR)
                self.assertNotIn("secret-token", "\n".join(logs.output))

        with patch.object(
            self.client._opener, "open", side_effect=TimeoutError("secret-token")
        ):
            with self.assertLogs("vogel_frame_client.api", level="WARNING") as logs:
                result = self.client.fetch(None)
        self.assertEqual(result.status, FetchStatus.ERROR)
        self.assertNotIn("secret-token", "\n".join(logs.output))

    def test_invalid_or_empty_image_response_returns_error(self) -> None:
        invalid_type = self._response(data=b"not an image")
        invalid_type.headers["Content-Type"] = "text/plain"
        for response in (invalid_type, self._response(data=b"")):
            with patch.object(self.client._opener, "open", return_value=response):
                result = self.client.fetch(None)
            self.assertEqual(result.status, FetchStatus.ERROR)


class DisplayTests(unittest.TestCase):
    def _adapter(self, display: MagicMock, rotate_180: bool) -> InkyDisplayAdapter:
        inky_module = types.ModuleType("inky")
        auto_module = types.ModuleType("inky.auto")
        auto_module.auto = MagicMock(return_value=display)
        inky_module.auto = auto_module
        with patch.dict(sys.modules, {"inky": inky_module, "inky.auto": auto_module}):
            return InkyDisplayAdapter(rotate_180=rotate_180)

    @staticmethod
    def _png(image: Image.Image) -> bytes:
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()

    def test_rotation_and_palette_mode_are_preserved(self) -> None:
        display = MagicMock()
        display.width = 2
        display.height = 1
        display.colour = "test"
        display.resolution = (2, 1)
        adapter = self._adapter(display, rotate_180=True)

        image = Image.new("RGB", (2, 1))
        image.putdata([(255, 0, 0), (0, 0, 255)])
        elapsed, mode = adapter.render_png(self._png(image))

        display.set_image.assert_called_once()
        rendered = display.set_image.call_args.args[0]
        self.assertEqual(
            (rendered.getpixel((0, 0)), rendered.getpixel((1, 0))),
            ((0, 0, 255), (255, 0, 0)),
        )
        self.assertEqual(mode, "RGB")
        self.assertGreaterEqual(elapsed, 0)
        display.show.assert_called_once()

        palette = Image.new("P", (2, 1))
        palette.putpalette([0, 0, 0, 255, 255, 255] + [0] * 762)
        display.reset_mock()
        adapter = self._adapter(display, rotate_180=False)
        _, mode = adapter.render_png(self._png(palette))
        self.assertEqual(mode, "P")
        self.assertEqual(display.set_image.call_args.args[0].mode, "P")

    def test_invalid_png_is_reported(self) -> None:
        display = MagicMock()
        display.width = 2
        display.height = 1
        display.colour = "test"
        display.resolution = (2, 1)
        adapter = self._adapter(display, rotate_180=False)
        with self.assertRaises(Image.UnidentifiedImageError):
            adapter.render_png(b"invalid")


class StorageTests(unittest.TestCase):
    def test_etag_is_atomically_stored_under_configured_path(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            store = EtagStore(Path(directory) / "state" / "etag.txt")
            self.assertIsNone(store.load())
            store.save('"frame-v1"')
            self.assertEqual(store.load(), '"frame-v1"')
            self.assertEqual(
                {path.name for path in (Path(directory) / "state").iterdir()},
                {"etag.txt"},
            )


class ImportTests(unittest.TestCase):
    def test_all_package_modules_import(self) -> None:
        for module in pkgutil.iter_modules(vogel_frame_client.__path__):
            with self.subTest(module=module.name):
                imported = importlib.import_module(f"vogel_frame_client.{module.name}")
                for _, member in inspect.getmembers(imported):
                    if (
                        getattr(member, "__module__", None) == imported.__name__
                        and (inspect.isclass(member) or inspect.isfunction(member))
                    ):
                        get_type_hints(member)
                    if (
                        inspect.isclass(member)
                        and getattr(member, "__module__", None) == imported.__name__
                    ):
                        for method in member.__dict__.values():
                            if inspect.isfunction(method):
                                get_type_hints(method)


if __name__ == "__main__":
    unittest.main()
