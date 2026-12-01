import ctypes as ct
from ctypes import wintypes as win

from PIL import Image, ImageDraw

from windows_input import cursor_position, user32


gdi32 = ct.WinDLL("gdi32", use_last_error=True)

WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x80000
WS_EX_TRANSPARENT = 0x20
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000
SWP_NOSIZE = 0x1
SWP_NOZORDER = 0x4
SWP_NOACTIVATE = 0x10
SWP_SHOWWINDOW = 0x40
ULW_ALPHA = 0x2


class BitmapInfo(ct.Structure):
    _fields_ = [
        ("size", win.DWORD), ("width", win.LONG), ("height", win.LONG),
        ("planes", win.WORD), ("bit_count", win.WORD), ("compression", win.DWORD),
        ("image_size", win.DWORD), ("x_pixels_per_meter", win.LONG), ("y_pixels_per_meter", win.LONG),
        ("colors_used", win.DWORD), ("colors_important", win.DWORD), ("colors", win.DWORD),
    ]


class Blend(ct.Structure):
    _fields_ = [("operation", win.BYTE), ("flags", win.BYTE), ("opacity", win.BYTE), ("alpha_format", win.BYTE)]


user32.CreateWindowExW.argtypes = [win.DWORD, win.LPCWSTR, win.LPCWSTR, win.DWORD, ct.c_int, ct.c_int,
                                 ct.c_int, ct.c_int, win.HWND, win.HMENU, win.HINSTANCE, win.LPVOID]
user32.CreateWindowExW.restype = win.HWND
user32.UpdateLayeredWindow.argtypes = [win.HWND, win.HDC, ct.POINTER(win.POINT), ct.POINTER(win.SIZE), win.HDC,
                                     ct.POINTER(win.POINT), win.DWORD, ct.POINTER(Blend), win.DWORD]
user32.UpdateLayeredWindow.restype = win.BOOL
user32.SetWindowPos.argtypes = [win.HWND, win.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, win.UINT]
user32.SetWindowPos.restype = win.BOOL
user32.ShowWindow.argtypes = [win.HWND, ct.c_int]
user32.ShowWindow.restype = win.BOOL
user32.DestroyWindow.argtypes = [win.HWND]
user32.DestroyWindow.restype = win.BOOL
gdi32.CreateCompatibleDC.argtypes = [win.HDC]
gdi32.CreateCompatibleDC.restype = win.HDC
gdi32.CreateDIBSection.argtypes = [win.HDC, ct.POINTER(BitmapInfo), win.UINT, ct.POINTER(ct.c_void_p), win.HANDLE, win.DWORD]
gdi32.CreateDIBSection.restype = win.HBITMAP
gdi32.SelectObject.argtypes = [win.HDC, win.HGDIOBJ]
gdi32.SelectObject.restype = win.HGDIOBJ
gdi32.DeleteObject.argtypes = [win.HGDIOBJ]
gdi32.DeleteObject.restype = win.BOOL
gdi32.DeleteDC.argtypes = [win.HDC]
gdi32.DeleteDC.restype = win.BOOL


def ring_pixels(size):
    scale = 3
    width = size * scale
    image = Image.new("RGBA", (width, width))
    draw = ImageDraw.Draw(image)
    draw.ellipse((5 * scale, 5 * scale, width - 5 * scale - 1, width - 5 * scale - 1), outline="#0B1824", width=7 * scale)
    draw.ellipse((7 * scale, 7 * scale, width - 7 * scale - 1, width - 7 * scale - 1), outline="#61F5DE", width=3 * scale)
    premultiplied = image.resize((size, size), Image.Resampling.LANCZOS).convert("RGBa")
    red, green, blue, alpha = premultiplied.split()
    return Image.merge("RGBa", (blue, green, red, alpha)).tobytes()


class CursorRing:
    def __init__(self, size=56):
        self.size = size
        self.position = None
        self.visible = False
        style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.window = user32.CreateWindowExW(style, "Static", "", WS_POPUP, 0, 0, size, size, None, None, None, None)
        if not self.window:
            raise ct.WinError(ct.get_last_error())
        try:
            self.draw()
        except OSError:
            self.close()
            raise

    def draw(self):
        dc = gdi32.CreateCompatibleDC(None)
        if not dc:
            raise ct.WinError(ct.get_last_error())
        bitmap = None
        previous = None
        try:
            info = BitmapInfo(size=40, width=self.size, height=-self.size, planes=1, bit_count=32)
            bits = ct.c_void_p()
            bitmap = gdi32.CreateDIBSection(dc, ct.byref(info), 0, ct.byref(bits), None, 0)
            if not bitmap:
                raise ct.WinError(ct.get_last_error())
            pixels = ring_pixels(self.size)
            ct.memmove(bits, pixels, len(pixels))
            previous = gdi32.SelectObject(dc, bitmap)
            if not previous:
                raise ct.WinError(ct.get_last_error())
            size = win.SIZE(self.size, self.size)
            origin = win.POINT(0, 0)
            blend = Blend(0, 0, 255, 1)
            if not user32.UpdateLayeredWindow(self.window, None, None, ct.byref(size), dc, ct.byref(origin),
                                               0, ct.byref(blend), ULW_ALPHA):
                raise ct.WinError(ct.get_last_error())
        finally:
            if previous:
                gdi32.SelectObject(dc, previous)
            if bitmap:
                gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(dc)

    def follow(self):
        point = cursor_position()
        if point is None or (point == self.position and self.visible):
            return
        x, y = point[0] - self.size // 2, point[1] - self.size // 2
        flags = SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW
        if user32.SetWindowPos(self.window, None, x, y, 0, 0, flags):
            self.position = point
            self.visible = True

    def hide(self):
        if self.visible:
            user32.ShowWindow(self.window, 0)
            self.visible = False

    def close(self):
        user32.DestroyWindow(self.window)
