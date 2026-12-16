"""Nhận file kéo-thả từ Windows Explorer (WM_DROPFILES) không cần thư viện ngoài."""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes
from typing import Any

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4

_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(
    _LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class FileDropTarget:
    """Đăng ký cửa sổ Tk nhận file kéo-thả (chỉ hoạt động trên Windows).

    Hàm xử lý cửa sổ (WndProc) tuyệt đối không gọi Tk/Tcl: nó chỉ ghi đường dẫn
    vào bộ đệm. Giao diện Tk sẽ lấy đường dẫn bằng :meth:`take_pending` trong
    vòng lặp sự kiện bình thường. Gọi Tk từ trong WndProc của ctypes khi Tk đang
    phát thông điệp Windows sẽ làm hỏng trạng thái GIL của Python.

    Trên hệ điều hành khác, đối tượng vẫn khởi tạo được nhưng không làm gì;
    người dùng vẫn có thể nhập file bằng nút chọn file.
    """

    def __init__(self, root: Any) -> None:
        self._root = root
        self._supported = False
        self._hwnd: Any = None
        self._old_proc: Any = None
        self._proc_ref: Any = None
        self._set_long: Any = None
        self._call_proc: Any = None
        self._shell32: Any = None
        self._pending: list[str] = []
        self._lock = threading.Lock()

        if sys.platform != "win32":
            return
        try:
            self._setup()
        except Exception:  # noqa: BLE001 - không được làm sập ứng dụng nếu hook lỗi
            self._supported = False
            self._hwnd = None
            self._old_proc = None
            self._proc_ref = None

    @property
    def supported(self) -> bool:
        return self._supported

    def take_pending(self) -> list[str]:
        """Lấy (và xoá) các đường dẫn vừa được thả vào cửa sổ."""

        with self._lock:
            if not self._pending:
                return []
            paths = self._pending
            self._pending = []
            return paths

    def _setup(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.CallWindowProcW.argtypes = [
            ctypes.c_void_p,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.CallWindowProcW.restype = _LRESULT

        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        set_long.restype = ctypes.c_void_p

        shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        shell32.DragAcceptFiles.restype = None
        shell32.DragQueryFileW.argtypes = [
            wintypes.HANDLE,
            wintypes.UINT,
            wintypes.LPWSTR,
            wintypes.UINT,
        ]
        shell32.DragQueryFileW.restype = wintypes.UINT
        shell32.DragFinish.argtypes = [wintypes.HANDLE]
        shell32.DragFinish.restype = None

        # Tk tạo cửa sổ con "TkChild" bên trong cửa sổ cấp cao nhất "TkTopLevel".
        child_hwnd = wintypes.HWND(self._root.winfo_id())
        top_hwnd = user32.GetParent(child_hwnd) or child_hwnd

        self._shell32 = shell32
        self._set_long = set_long
        self._call_proc = user32.CallWindowProcW

        def window_proc(hwnd: Any, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_DROPFILES:
                try:
                    paths = self._extract_paths(wparam)
                    if paths:
                        # Chỉ ghi bộ đệm, không gọi bất kỳ API Tk/Tcl nào ở đây.
                        with self._lock:
                            self._pending.extend(paths)
                except Exception:  # noqa: BLE001
                    pass
                return 0
            try:
                return self._call_proc(self._old_proc, hwnd, msg, wparam, lparam)
            except Exception:  # noqa: BLE001
                return 0

        self._proc_ref = _WNDPROC(window_proc)
        self._hwnd = top_hwnd
        self._old_proc = set_long(
            top_hwnd, GWLP_WNDPROC, ctypes.cast(self._proc_ref, ctypes.c_void_p)
        )
        shell32.DragAcceptFiles(top_hwnd, True)
        self._supported = True

    def _extract_paths(self, hdrop: int) -> list[str]:
        handle = wintypes.HANDLE(hdrop)
        count = self._shell32.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
        paths: list[str] = []
        try:
            for index in range(int(count)):
                length = self._shell32.DragQueryFileW(handle, index, None, 0)
                if length <= 0:
                    continue
                buffer = ctypes.create_unicode_buffer(int(length) + 1)
                copied = self._shell32.DragQueryFileW(handle, index, buffer, int(length) + 1)
                if copied:
                    paths.append(buffer.value)
        finally:
            self._shell32.DragFinish(handle)
        return paths

    def close(self) -> None:
        """Gỡ hook và tắt nhận kéo-thả (gọi trước khi phá huỷ cửa sổ Tk)."""

        if not self._supported:
            return
        try:
            if self._hwnd is not None:
                self._shell32.DragAcceptFiles(self._hwnd, False)
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._hwnd is not None and self._old_proc:
                self._set_long(self._hwnd, GWLP_WNDPROC, self._old_proc)
        except Exception:  # noqa: BLE001
            pass
        with self._lock:
            self._pending.clear()
        self._supported = False
        self._hwnd = None
        self._old_proc = None
        self._proc_ref = None
