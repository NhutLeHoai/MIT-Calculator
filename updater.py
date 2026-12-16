"""Kiểm tra và tự cập nhật MIT Calculator từ GitHub Releases."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib import error as urlerror
from urllib import request as urlrequest

REPO = "NhutLeHoai/MIT-Calculator"
LATEST_MANIFEST_URL = f"https://github.com/{REPO}/releases/latest/download/latest.json"
ALLOWED_DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
ALLOWED_RELEASE_PREFIX = f"https://github.com/{REPO}/releases/"

USER_AGENT = "MIT-Calculator-Updater"
MAX_MANIFEST_BYTES = 256 * 1024
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
DOWNLOAD_CHUNK_BYTES = 64 * 1024

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

# Biến môi trường do PyInstaller / Tcl-Tk của tiến trình đang chạy tạo ra.
# Không được truyền sang tiến trình mới, nếu không bootloader onefile sẽ dùng
# lại thư mục _MEI cũ (đã bị xoá) và báo "Failed to load Python DLL".
_BOOTSTRAP_ENV_NAMES = frozenset(
    {
        "_MEIPASS2",
        "TCL_LIBRARY",
        "TK_LIBRARY",
        "TIX_LIBRARY",
        "PYTHONHOME",
        "PYTHONPATH",
    }
)


class UpdateError(Exception):
    """Lỗi khi kiểm tra hoặc tải bản cập nhật."""


class UpdateCancelled(Exception):
    """Người dùng đã huỷ quá trình tải."""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    file: str
    url: str
    size: int
    sha256: str
    release_url: str = ""


def parse_version(text: str) -> tuple[int, int, int]:
    """Đọc phiên bản dạng X.Y.Z (chấp nhận tiền tố v)."""

    match = _VERSION_RE.fullmatch(str(text).strip())
    if match is None:
        raise ValueError(f"Phiên bản không hợp lệ: {text!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def is_newer_version(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def _validate_url_prefix(url: Any, prefix: str, label: str) -> str:
    if not isinstance(url, str):
        raise UpdateError(f"Đường dẫn {label} không hợp lệ.")
    value = url.strip()
    if not value.startswith(prefix) or any(char.isspace() for char in value):
        raise UpdateError(f"Đường dẫn {label} không được phép.")
    return value


def parse_manifest(data: Any) -> UpdateInfo:
    """Kiểm tra dữ liệu latest.json và trả về UpdateInfo."""

    if not isinstance(data, dict):
        raise UpdateError("Dữ liệu cập nhật không hợp lệ.")

    try:
        version_tuple = parse_version(str(data.get("version", "")))
    except ValueError as exc:
        raise UpdateError("Phiên bản trong dữ liệu cập nhật không hợp lệ.") from exc
    version = ".".join(str(part) for part in version_tuple)
    tag = str(data.get("tag", "")).strip()
    if tag != f"v{version}":
        raise UpdateError("Tag phát hành không khớp với phiên bản.")

    file_name = str(data.get("file", "")).strip()
    if (
        not file_name
        or Path(file_name).name != file_name
        or not file_name.lower().endswith(".exe")
        or len(file_name) > 128
    ):
        raise UpdateError("Tên file cập nhật không hợp lệ.")

    url = _validate_url_prefix(data.get("url"), ALLOWED_DOWNLOAD_PREFIX, "tải bản cập nhật")
    if not url.lower().endswith(".exe"):
        raise UpdateError("Đường dẫn tải bản cập nhật không hợp lệ.")

    size_value = data.get("size")
    if isinstance(size_value, bool) or not isinstance(size_value, int):
        raise UpdateError("Dung lượng bản cập nhật không hợp lệ.")
    if size_value <= 0 or size_value > MAX_DOWNLOAD_BYTES:
        raise UpdateError("Dung lượng bản cập nhật không hợp lệ.")

    sha256 = str(data.get("sha256", "")).strip()
    if not _SHA256_RE.fullmatch(sha256):
        raise UpdateError("Mã SHA-256 của bản cập nhật không hợp lệ.")

    release_url = str(data.get("release_url", "")).strip()
    if not release_url:
        release_url = f"https://github.com/{REPO}/releases/tag/{tag}"
    elif not release_url.startswith(ALLOWED_RELEASE_PREFIX) or any(
        char.isspace() for char in release_url
    ):
        raise UpdateError("Đường dẫn trang phát hành không hợp lệ.")

    return UpdateInfo(
        version=version,
        tag=tag,
        file=file_name,
        url=url,
        size=size_value,
        sha256=sha256.lower(),
        release_url=release_url,
    )


def _open_url(url: str, timeout: float, accept: str = "*/*") -> Any:
    request = urlrequest.Request(
        url,
        headers={"User-Agent": f"{USER_AGENT} ({sys.platform})", "Accept": accept},
    )
    return urlrequest.urlopen(request, timeout=timeout)


def fetch_manifest(
    manifest_url: str = LATEST_MANIFEST_URL, timeout: float = 8.0
) -> UpdateInfo:
    try:
        with _open_url(manifest_url, timeout, accept="application/json") as response:
            raw = response.read(MAX_MANIFEST_BYTES + 1)
    except urlerror.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("Chưa có bản phát hành nào trên GitHub Releases.") from exc
        raise UpdateError(f"Máy chủ cập nhật trả về lỗi HTTP {exc.code}.") from exc
    except (urlerror.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Không thể kết nối đến máy chủ cập nhật. Vui lòng kiểm tra mạng.") from exc

    if len(raw) > MAX_MANIFEST_BYTES:
        raise UpdateError("Dữ liệu cập nhật quá lớn.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("Dữ liệu cập nhật không hợp lệ.") from exc
    return parse_manifest(data)


def check_for_update(
    current_version: str,
    manifest_url: str = LATEST_MANIFEST_URL,
    timeout: float = 8.0,
) -> UpdateInfo | None:
    info = fetch_manifest(manifest_url=manifest_url, timeout=timeout)
    if is_newer_version(info.version, current_version):
        return info
    return None


def download_update(
    info: UpdateInfo,
    work_dir: str | Path,
    on_progress: Callable[[int, int], None] | None = None,
    cancel_event: Any = None,
    timeout: float = 30.0,
) -> Path:
    """Tải exe mới, kiểm tra dung lượng và SHA-256; trả về đường dẫn file đã tải."""

    _validate_url_prefix(info.url, ALLOWED_DOWNLOAD_PREFIX, "tải bản cập nhật")
    directory = Path(work_dir)
    directory.mkdir(parents=True, exist_ok=True)
    final_path = directory / f"MIT-Calculator-{info.version}.exe"
    part_path = directory / f"{final_path.name}.part"

    for stale in (part_path, final_path):
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            pass

    if on_progress is not None:
        on_progress(0, info.size)

    def is_cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    hasher = hashlib.sha256()
    downloaded = 0
    try:
        with _open_url(info.url, timeout) as response, open(part_path, "wb") as handle:
            while True:
                if is_cancelled():
                    raise UpdateCancelled()
                chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                downloaded += len(chunk)
                if downloaded > info.size:
                    raise UpdateError("Kích thước file tải về lớn hơn dự kiến.")
                handle.write(chunk)
                hasher.update(chunk)
                if on_progress is not None:
                    on_progress(downloaded, info.size)

        if is_cancelled():
            raise UpdateCancelled()
        if downloaded != info.size:
            raise UpdateError("File tải về không đầy đủ.")
        if hasher.hexdigest().lower() != info.sha256.lower():
            raise UpdateError("Mã kiểm tra SHA-256 không khớp. Bản cập nhật có thể bị lỗi.")
        part_path.replace(final_path)
        return final_path
    except UpdateCancelled:
        part_path.unlink(missing_ok=True)
        raise
    except UpdateError:
        part_path.unlink(missing_ok=True)
        raise
    except (urlerror.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        part_path.unlink(missing_ok=True)
        raise UpdateError("Không thể tải bản cập nhật. Vui lòng kiểm tra mạng.") from exc


def is_frozen_app() -> bool:
    return bool(getattr(sys, "frozen", False))


def clean_launch_environment(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Bỏ các biến môi trường của PyInstaller/Tk trước khi khởi động lại exe mới."""

    source = os.environ if env is None else env
    cleaned: dict[str, str] = {}
    for name, value in source.items():
        upper = name.upper()
        if upper.startswith("_PYI_") or upper in _BOOTSTRAP_ENV_NAMES:
            continue
        cleaned[name] = value
    return cleaned


def can_write_directory(directory: str | Path) -> bool:
    """Kiểm tra thư mục chứa exe có ghi được không (để thay thế khi cập nhật)."""

    try:
        with tempfile.NamedTemporaryFile(
            prefix=".mit-calculator-write-test-", dir=str(directory), delete=False
        ) as handle:
            temp_path = Path(handle.name)
        temp_path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def make_update_work_dir(version: str) -> Path:
    safe_version = "".join(char for char in version if char.isdigit() or char in ".-_") or "new"
    directory = Path(tempfile.gettempdir()) / f"MITCalculatorUpdate-{safe_version}-{uuid.uuid4().hex[:8]}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def cleanup_stale_update_dirs(max_age_seconds: float = 6 * 3600.0) -> None:
    """Dọn các thư mục tải cập nhật cũ còn sót lại trong thư mục tạm."""

    base = Path(tempfile.gettempdir())
    now = time.time()
    for directory in base.glob("MITCalculatorUpdate-*"):
        try:
            if directory.is_dir() and now - directory.stat().st_mtime > max_age_seconds:
                shutil.rmtree(directory, ignore_errors=True)
        except OSError:
            pass


def _ps_quote(value: str | Path) -> str:
    text = str(value).replace("'", "''")
    return f"'{text}'"


_UPDATE_SCRIPT_TEMPLATE = r"""$ErrorActionPreference = 'Stop'
$Target = %%TARGET%%
$NewFile = %%NEWFILE%%
$Backup = %%BACKUP%%
$Staged = %%STAGED%%
$LogFile = %%LOG%%
$WaitPid = %%PID%%
$NoLaunch = %%NOLAUNCH%%

# Không kế thừa biến môi trường của PyInstaller/Tk từ tiến trình cũ.
$pyiVars = @(Get-ChildItem Env: | Where-Object { $_.Name -like '_PYI_*' } | Select-Object -ExpandProperty Name)
foreach ($name in $pyiVars) {
    Remove-Item -Path ("Env:" + $name) -ErrorAction SilentlyContinue
}
foreach ($name in @('_MEIPASS2', 'TCL_LIBRARY', 'TK_LIBRARY', 'TIX_LIBRARY', 'PYTHONHOME', 'PYTHONPATH')) {
    Remove-Item -Path ("Env:" + $name) -ErrorAction SilentlyContinue
}

function Write-Log([string]$Message) {
    try {
        $line = "{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
        Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
    } catch { }
}

Write-Log "Bat dau cap nhat."

$deadline = (Get-Date).AddSeconds(30)
while ((Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) -and ((Get-Date) -lt $deadline)) {
    Start-Sleep -Milliseconds 250
}
if (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) {
    Write-Log "Tien trinh cu chua thoat; huy cap nhat."
    if (-not $NoLaunch) {
        try { Start-Process -FilePath $Target -WorkingDirectory (Split-Path -Parent $Target) | Out-Null } catch { }
    }
    exit 1
}

$installed = $false
for ($attempt = 1; $attempt -le 20; $attempt++) {
    try {
        if (Test-Path -LiteralPath $Staged) { Remove-Item -LiteralPath $Staged -Force -ErrorAction SilentlyContinue }
        Copy-Item -LiteralPath $NewFile -Destination $Staged -Force
        if (Test-Path -LiteralPath $Target) {
            if (Test-Path -LiteralPath $Backup) { Remove-Item -LiteralPath $Backup -Force -ErrorAction SilentlyContinue }
            Move-Item -LiteralPath $Target -Destination $Backup -Force
        }
        Move-Item -LiteralPath $Staged -Destination $Target -Force
        $installed = $true
        break
    } catch {
        Write-Log ("Lan thu {0} loi: {1}" -f $attempt, $_.Exception.Message)
        if (Test-Path -LiteralPath $Staged) { Remove-Item -LiteralPath $Staged -Force -ErrorAction SilentlyContinue }
        if ((Test-Path -LiteralPath $Backup) -and (-not (Test-Path -LiteralPath $Target))) {
            try { Move-Item -LiteralPath $Backup -Destination $Target -Force } catch { }
        }
        Start-Sleep -Milliseconds 500
    }
}

if (-not $installed) {
    Write-Log "Cap nhat that bai; khoi phuc ban cu."
    if (Test-Path -LiteralPath $Staged) { Remove-Item -LiteralPath $Staged -Force -ErrorAction SilentlyContinue }
    if ((Test-Path -LiteralPath $Backup) -and (-not (Test-Path -LiteralPath $Target))) {
        try { Move-Item -LiteralPath $Backup -Destination $Target -Force } catch { }
    }
    if (-not $NoLaunch) {
        try { Start-Process -FilePath $Target -WorkingDirectory (Split-Path -Parent $Target) | Out-Null } catch { }
    }
    exit 1
}

Write-Log "Da cai ban moi."
if (-not $NoLaunch) {
    Start-Process -FilePath $Target -WorkingDirectory (Split-Path -Parent $Target) | Out-Null
    Start-Sleep -Milliseconds 1500
}
if (Test-Path -LiteralPath $Backup) { Remove-Item -LiteralPath $Backup -Force -ErrorAction SilentlyContinue }
if (Test-Path -LiteralPath $NewFile) { Remove-Item -LiteralPath $NewFile -Force -ErrorAction SilentlyContinue }
Write-Log "Hoan tat."
exit 0
"""


def create_update_script(
    target_exe: str | Path,
    downloaded_exe: str | Path,
    parent_pid: int,
    work_dir: str | Path | None = None,
    no_launch: bool = False,
) -> Path:
    """Tạo script PowerShell chờ app thoát, thay exe và khởi động lại."""

    target = Path(target_exe).resolve()
    new_file = Path(downloaded_exe).resolve()
    work = Path(work_dir).resolve() if work_dir is not None else new_file.parent
    work.mkdir(parents=True, exist_ok=True)
    script_path = work / "apply_update.ps1"
    backup = target.with_name(target.name + ".old")
    staged = target.with_name(target.name + ".new")
    log_file = work / "update.log"

    script = (
        _UPDATE_SCRIPT_TEMPLATE.replace("%%TARGET%%", _ps_quote(target))
        .replace("%%NEWFILE%%", _ps_quote(new_file))
        .replace("%%BACKUP%%", _ps_quote(backup))
        .replace("%%STAGED%%", _ps_quote(staged))
        .replace("%%LOG%%", _ps_quote(log_file))
        .replace("%%PID%%", str(int(parent_pid)))
        .replace("%%NOLAUNCH%%", "$true" if no_launch else "$false")
    )
    script_path.write_text(script, encoding="utf-8-sig")
    return script_path


def launch_update_helper(script_path: str | Path, work_dir: str | Path | None = None) -> None:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    subprocess.Popen(
        [
            powershell,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(Path(script_path).resolve()),
        ],
        cwd=str(Path(work_dir).resolve()) if work_dir is not None else None,
        env=clean_launch_environment(os.environ),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        close_fds=True,
    )


def start_update_install(
    downloaded_exe: str | Path,
    target_exe: str | Path,
    work_dir: str | Path,
    parent_pid: int | None = None,
) -> Path:
    """Chuẩn bị script và khởi chạy nó ở nền để thay thế exe hiện tại."""

    if sys.platform != "win32":
        raise UpdateError("Tự cập nhật chỉ được hỗ trợ trên Windows.")
    pid = os.getpid() if parent_pid is None else int(parent_pid)
    script_path = create_update_script(target_exe, downloaded_exe, pid, work_dir)
    launch_update_helper(script_path, work_dir)
    return script_path
