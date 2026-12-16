from __future__ import annotations

import ctypes
import struct
import sys
import tempfile
import unittest
from ctypes import wintypes
from pathlib import Path

from file_drop import WM_DROPFILES, FileDropTarget


@unittest.skipUnless(sys.platform == "win32", "Kéo-thả chỉ hoạt động trên Windows")
class FileDropTests(unittest.TestCase):
    def test_posted_drop_does_not_crash_tk_mainloop(self) -> None:
        """WM_DROPFILES phải được xử lý qua vòng lặp Tk mà không làm hỏng GIL."""

        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:  # môi trường không có màn hình
            self.skipTest(f"Không tạo được cửa sổ Tk: {exc}")

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.PostMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.PostMessageW.restype = wintypes.BOOL
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = wintypes.BOOL
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p

        hglobal = None
        target: FileDropTarget | None = None
        received: list[str] = []
        try:
            root.geometry("320x200+40+40")
            root.update()
            target = FileDropTarget(root)
            if not target.supported:
                self.skipTest("Không đăng ký được WM_DROPFILES")

            def poll() -> None:
                paths = target.take_pending() if target is not None else []
                if paths:
                    received.extend(paths)
                    root.quit()
                else:
                    root.after(30, poll)

            root.after(30, poll)

            with tempfile.TemporaryDirectory() as tmp:
                dropped_file = str(Path(tmp) / "Historical data.xlsx")
                payload = struct.pack("<IiiII", 20, 0, 0, 0, 1) + (
                    dropped_file + "\0\0"
                ).encode("utf-16-le")
                hglobal = kernel32.GlobalAlloc(0x0042, len(payload))
                pointer = kernel32.GlobalLock(hglobal)
                ctypes.memmove(pointer, payload, len(payload))
                kernel32.GlobalUnlock(hglobal)
                hwnd = user32.GetParent(root.winfo_id())

                # PostMessage (không phải SendMessage) để Tk xử lý trong mainloop,
                # đúng như khi người dùng thả file từ Windows Explorer.
                root.after(
                    150,
                    lambda: user32.PostMessageW(hwnd, WM_DROPFILES, hglobal, 0),
                )
                root.after(4000, root.quit)
                root.mainloop()

                self.assertEqual(received, [dropped_file])
        finally:
            if hglobal is not None:
                kernel32.GlobalFree(hglobal)
            if target is not None:
                target.close()
            try:
                root.destroy()
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    unittest.main()
