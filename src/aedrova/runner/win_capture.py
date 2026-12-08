"""Windows: find the agent's app windows and take a picture of one with PrintWindow.

Windows has no Screen Recording permission. PrintWindow asks the window to draw itself, so the
picture shows only that window, even when another window covers it.
"""

import ctypes
import struct
import zlib

MIN_SIZE = 80
PW_RENDERFULLCONTENT = 0x2  # includes content drawn by the GPU, such as browsers and Electron
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x80
GW_OWNER = 4


def _user32():
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetWindow.restype = wintypes.HWND
    user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetDC.argtypes = [wintypes.HWND]
    user.GetDC.restype = wintypes.HDC
    user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    return user


def top_level_windows():
    """Every visible, ordinary top-level window: id, owning process, size and title."""
    from ctypes import wintypes

    user = _user32()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if not user.IsWindowVisible(hwnd) or user.GetWindow(hwnd, GW_OWNER):
            return True
        if user.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        pid, rect = wintypes.DWORD(), wintypes.RECT()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        user.GetWindowRect(hwnd, ctypes.byref(rect))
        title = ctypes.create_unicode_buffer(256)
        user.GetWindowTextW(hwnd, title, 256)
        found.append(
            {
                "id": int(hwnd),
                "pid": int(pid.value),
                "width": rect.right - rect.left,
                "height": rect.bottom - rect.top,
                "title": title.value,
            }
        )
        return True

    user.EnumWindows(visit, 0)
    return found


def windows_of(pids):
    """Visible, ordinary windows owned by these processes, largest first."""
    try:
        found = top_level_windows()
    except (OSError, AttributeError):
        return []
    windows = [
        w
        for w in found
        if w.get("pid") in pids and w.get("width", 0) > MIN_SIZE and w.get("height", 0) > 0
    ]
    return sorted(windows, key=lambda w: w["width"] * w["height"], reverse=True)


def window_pixels(window_id):
    """(width, height, BGRA rows top to bottom) of one window, drawn by PrintWindow."""
    from ctypes import wintypes

    user = _user32()
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateDIBSection.argtypes = [
        wintypes.HDC,
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    gdi.CreateDIBSection.restype = wintypes.HBITMAP
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi.SelectObject.restype = wintypes.HGDIOBJ
    gdi.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi.DeleteDC.argtypes = [wintypes.HDC]
    hwnd = wintypes.HWND(int(window_id))
    rect = wintypes.RECT()
    if not user.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ValueError("The window could not be captured.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise ValueError("The window could not be captured.")

    class Header(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("width", ctypes.c_long),
            ("height", ctypes.c_long),
            ("planes", wintypes.WORD),
            ("bits", wintypes.WORD),
            ("compression", wintypes.DWORD),
            ("image_size", wintypes.DWORD),
            ("x_ppm", ctypes.c_long),
            ("y_ppm", ctypes.c_long),
            ("used", wintypes.DWORD),
            ("important", wintypes.DWORD),
        ]

    header = Header(ctypes.sizeof(Header), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)  # top-down
    screen = user.GetDC(None)
    memory = gdi.CreateCompatibleDC(screen)
    bits = ctypes.c_void_p()
    bitmap = gdi.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    try:
        if not memory or not bitmap:
            raise ValueError("The window could not be captured.")
        previous = gdi.SelectObject(memory, bitmap)
        drawn = user.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT)
        gdi.SelectObject(memory, previous)
        if not drawn:
            raise ValueError("The window could not be captured.")
        pixels = ctypes.string_at(bits, width * height * 4)
    finally:
        if bitmap:
            gdi.DeleteObject(bitmap)
        if memory:
            gdi.DeleteDC(memory)
        user.ReleaseDC(None, screen)
    return width, height, pixels


def png(width, height, bgra):
    """A PNG from BGRA rows, top to bottom. Plain zlib, so no imaging library is needed."""
    stride = width * 4
    rows = bytearray()
    for y in range(height):
        row = bytearray(bgra[y * stride : (y + 1) * stride])
        row[0::4], row[2::4] = row[2::4], row[0::4]  # BGRA to RGBA
        rows += b"\x00" + row

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + chunk(b"IEND", b"")
    )


def capture(window_id, destination):
    width, height, pixels = window_pixels(window_id)
    if not any(pixels):  # an all-black, all-transparent picture means nothing was drawn
        raise ValueError("The window could not be captured.")
    destination.write_bytes(png(width, height, pixels))
    return destination
