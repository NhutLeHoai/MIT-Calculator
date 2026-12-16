from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib import error as urlerror

import updater

PAYLOAD = b"MIT Calculator new version payload" * 4096
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()


class _FakeResponse(io.BytesIO):
    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: object) -> bool:
        self.close()
        return False


def make_manifest(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "schema": 1,
        "version": "1.2.0",
        "tag": "v1.2.0",
        "file": "MIT-Calculator.exe",
        "url": "https://github.com/NhutLeHoai/MIT-Calculator/releases/download/v1.2.0/MIT-Calculator.exe",
        "size": 123456,
        "sha256": "a" * 64,
        "release_url": "https://github.com/NhutLeHoai/MIT-Calculator/releases/tag/v1.2.0",
    }
    data.update(overrides)
    return data


class VersionTests(unittest.TestCase):
    def test_parse_version(self) -> None:
        self.assertEqual(updater.parse_version("1.2.3"), (1, 2, 3))
        self.assertEqual(updater.parse_version("v10.0.20"), (10, 0, 20))
        for bad in ("", "1.2", "1.2.3.4", "v1.2.x", "abc", "1.2.3-beta"):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                updater.parse_version(bad)

    def test_is_newer_version(self) -> None:
        self.assertTrue(updater.is_newer_version("1.2.0", "1.1.9"))
        self.assertTrue(updater.is_newer_version("1.10.0", "1.9.9"))
        self.assertTrue(updater.is_newer_version("2.0.0", "1.99.99"))
        self.assertFalse(updater.is_newer_version("1.1.0", "1.1.0"))
        self.assertFalse(updater.is_newer_version("1.0.9", "1.1.0"))


class ManifestTests(unittest.TestCase):
    def test_valid_manifest(self) -> None:
        info = updater.parse_manifest(make_manifest(version="v1.2.0", sha256="A" * 64))
        self.assertEqual(info.version, "1.2.0")
        self.assertEqual(info.tag, "v1.2.0")
        self.assertEqual(info.file, "MIT-Calculator.exe")
        self.assertEqual(info.size, 123456)
        self.assertEqual(info.sha256, "a" * 64)
        self.assertEqual(
            info.release_url,
            "https://github.com/NhutLeHoai/MIT-Calculator/releases/tag/v1.2.0",
        )

    def test_invalid_manifests_are_rejected(self) -> None:
        bad_cases = [
            {"version": "1.2"},
            {"tag": "v1.3.0"},
            {"url": "https://evil.example/MIT-Calculator.exe"},
            {"url": "http://github.com/NhutLeHoai/MIT-Calculator/releases/download/v1.2.0/MIT-Calculator.exe"},
            {"url": "https://github.com/NhutLeHoai/MIT-Calculator/releases/download/v1.2.0/file.zip"},
            {"file": "../MIT-Calculator.exe"},
            {"file": "MIT-Calculator.txt"},
            {"size": 0},
            {"size": True},
            {"size": 10**12},
            {"sha256": "xyz"},
            {"release_url": "https://evil.example/release"},
        ]
        for override in bad_cases:
            with self.subTest(override=override), self.assertRaises(updater.UpdateError):
                updater.parse_manifest(make_manifest(**override))
        for not_dict in (None, [], "text", 123):
            with self.subTest(value=not_dict), self.assertRaises(updater.UpdateError):
                updater.parse_manifest(not_dict)


class LaunchEnvironmentTests(unittest.TestCase):
    def test_clean_launch_environment_removes_pyinstaller_and_tk_vars(self) -> None:
        env = {
            "PATH": r"C:\Windows\System32",
            "_PYI_ARCHIVE_FILE": r"C:\old\MIT Calculator.exe",
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_PYI_APPLICATION_HOME_DIR": r"C:\old\_MEI123",
            "_PYI_SPLASH_IPC": "1234",
            "_MEIPASS2": r"C:\older\_MEI456",
            "TCL_LIBRARY": r"C:\old\_MEI123\_tcl_data",
            "TK_LIBRARY": r"C:\old\_MEI123\_tk_data",
            "TIX_LIBRARY": r"C:\old\_MEI123\lib\tix8.4.3",
            "PYTHONPATH": r"C:\somewhere",
            "PYTHONHOME": r"C:\Python",
            "KEEP_ME": "1",
        }
        cleaned = updater.clean_launch_environment(env)
        self.assertEqual(cleaned, {"PATH": r"C:\Windows\System32", "KEEP_ME": "1"})

    def test_launch_update_helper_passes_clean_environment(self) -> None:
        polluted = {
            "PATH": os.environ.get("PATH", r"C:\Windows\System32"),
            "_PYI_ARCHIVE_FILE": r"C:\old\MIT Calculator.exe",
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_PYI_APPLICATION_HOME_DIR": r"C:\old\_MEI123",
            "TCL_LIBRARY": r"C:\old\_MEI123\_tcl_data",
            "TK_LIBRARY": r"C:\old\_MEI123\_tk_data",
            "KEEP_ME": "1",
        }
        with mock.patch.dict(os.environ, polluted, clear=True):
            with mock.patch.object(updater.subprocess, "Popen") as popen:
                updater.launch_update_helper(r"C:\temp\apply_update.ps1")
        passed_env = popen.call_args.kwargs["env"]
        self.assertEqual(passed_env.get("KEEP_ME"), "1")
        self.assertFalse(any(key.upper().startswith("_PYI_") for key in passed_env))
        self.assertNotIn("TCL_LIBRARY", passed_env)
        self.assertNotIn("TK_LIBRARY", passed_env)

    def test_script_contains_environment_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "MIT Calculator.exe"
            new_file = base / "new.exe"
            target.write_bytes(b"old")
            new_file.write_bytes(b"new")
            script = updater.create_update_script(target, new_file, 1234, work_dir=base, no_launch=True)
            content = script.read_text(encoding="utf-8-sig")
            self.assertIn("_PYI_*", content)
            self.assertIn("TCL_LIBRARY", content)
            self.assertIn("TK_LIBRARY", content)


class CheckUpdateTests(unittest.TestCase):
    def _mock_response(self, payload: dict[str, object]) -> _FakeResponse:
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    def test_check_returns_newer_update(self) -> None:
        response = self._mock_response(make_manifest())
        with mock.patch.object(updater.urlrequest, "urlopen", return_value=response):
            info = updater.check_for_update("1.1.0")
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.version, "1.2.0")

    def test_check_returns_none_when_up_to_date(self) -> None:
        for current in ("1.2.0", "1.3.0"):
            with self.subTest(current=current):
                response = self._mock_response(make_manifest())
                with mock.patch.object(updater.urlrequest, "urlopen", return_value=response):
                    self.assertIsNone(updater.check_for_update(current))

    def test_check_network_and_http_errors(self) -> None:
        with mock.patch.object(
            updater.urlrequest, "urlopen", side_effect=urlerror.URLError("offline")
        ):
            with self.assertRaises(updater.UpdateError):
                updater.check_for_update("1.1.0")

        http_404 = urlerror.HTTPError(updater.LATEST_MANIFEST_URL, 404, "Not Found", {}, None)
        with mock.patch.object(updater.urlrequest, "urlopen", side_effect=http_404):
            with self.assertRaises(updater.UpdateError):
                updater.check_for_update("1.1.0")
        http_404.close()

    def test_check_invalid_json(self) -> None:
        with mock.patch.object(
            updater.urlrequest, "urlopen", return_value=_FakeResponse(b"not json")
        ):
            with self.assertRaises(updater.UpdateError):
                updater.check_for_update("1.1.0")


class _DownloadHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/MIT-Calculator.exe":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(PAYLOAD)))
            self.end_headers()
            self.wfile.write(PAYLOAD)
            return
        self.send_error(404)

    def log_message(self, _format: str, *_args: object) -> None:
        pass


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _DownloadHandler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}/"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _info(self, **overrides: object) -> updater.UpdateInfo:
        data: dict[str, object] = {
            "version": "1.2.0",
            "tag": "v1.2.0",
            "file": "MIT-Calculator.exe",
            "url": self.base_url + "MIT-Calculator.exe",
            "size": len(PAYLOAD),
            "sha256": PAYLOAD_SHA,
            "release_url": "",
        }
        data.update(overrides)
        return updater.UpdateInfo(**data)  # type: ignore[arg-type]

    def test_download_success_with_progress(self) -> None:
        progress: list[tuple[int, int]] = []
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(updater, "ALLOWED_DOWNLOAD_PREFIX", self.base_url):
                path = updater.download_update(
                    self._info(), tmp, on_progress=lambda done, total: progress.append((done, total))
                )
            self.assertEqual(path.name, "MIT-Calculator-1.2.0.exe")
            self.assertEqual(path.read_bytes(), PAYLOAD)
            self.assertFalse(path.with_name(path.name + ".part").exists())
            self.assertEqual(progress[0], (0, len(PAYLOAD)))
            self.assertEqual(progress[-1], (len(PAYLOAD), len(PAYLOAD)))
            self.assertGreater(len(progress), 2)

    def test_download_checksum_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(updater, "ALLOWED_DOWNLOAD_PREFIX", self.base_url):
                with self.assertRaises(updater.UpdateError):
                    updater.download_update(self._info(sha256="0" * 64), tmp)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_download_size_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(updater, "ALLOWED_DOWNLOAD_PREFIX", self.base_url):
                with self.assertRaises(updater.UpdateError):
                    updater.download_update(self._info(size=len(PAYLOAD) + 10), tmp)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_download_can_be_cancelled(self) -> None:
        cancel_event = threading.Event()
        cancel_event.set()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(updater, "ALLOWED_DOWNLOAD_PREFIX", self.base_url):
                with self.assertRaises(updater.UpdateCancelled):
                    updater.download_update(self._info(), tmp, cancel_event=cancel_event)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_download_rejects_url_outside_allowed_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(updater.UpdateError):
                updater.download_update(self._info(url="https://evil.example/MIT-Calculator.exe"), tmp)

    def test_can_write_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(updater.can_write_directory(tmp))
        self.assertFalse(updater.can_write_directory(Path(tempfile.gettempdir()) / "khong-ton-tai-xyz"))


@unittest.skipUnless(sys.platform == "win32", "Script thay thế exe chỉ chạy trên Windows")
class UpdateScriptTests(unittest.TestCase):
    def test_script_replaces_target_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            app_dir = base / "app folder"
            app_dir.mkdir()
            target = app_dir / "MIT Calculator.exe"
            target.write_bytes(b"old-version")
            work_dir = base / "work folder"
            work_dir.mkdir()
            new_file = work_dir / "MIT-Calculator-1.2.0.exe"
            new_file.write_bytes(b"new-version")

            script = updater.create_update_script(
                target, new_file, parent_pid=99_999_999, work_dir=work_dir, no_launch=True
            )
            self.assertTrue(script.is_file())

            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                ],
                capture_output=True,
                text=True,
                timeout=40,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(target.read_bytes(), b"new-version")
            self.assertFalse(target.with_name(target.name + ".old").exists())
            self.assertFalse(target.with_name(target.name + ".new").exists())
            self.assertFalse(new_file.exists())
            self.assertTrue((work_dir / "update.log").is_file())


if __name__ == "__main__":
    unittest.main()
