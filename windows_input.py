import ctypes as ct
from ctypes import wintypes as win
from dataclasses import dataclass
from pathlib import PureWindowsPath
from threading import Event, Thread


user32 = ct.WinDLL("user32", use_last_error=True)
kernel32 = ct.WinDLL("kernel32", use_last_error=True)


class MouseInput(ct.Structure):
    _fields_ = [
        ("dx", win.LONG), ("dy", win.LONG), ("data", win.DWORD),
        ("flags", win.DWORD), ("time", win.DWORD), ("extra", ct.c_size_t),
    ]


class GuiThreadInfo(ct.Structure):
    _fields_ = [
        ("size", win.DWORD), ("flags", win.DWORD), ("active", win.HWND), ("focus", win.HWND),
        ("capture", win.HWND), ("menu_owner", win.HWND), ("move_size", win.HWND), ("caret", win.HWND),
        ("caret_rect", win.RECT),
    ]


class KeyboardInput(ct.Structure):
    _fields_ = [
        ("virtual_key", win.WORD), ("scan", win.WORD), ("flags", win.DWORD),
        ("time", win.DWORD), ("extra", ct.c_size_t),
    ]


class InputEvent(ct.Union):
    _fields_ = [("mouse", MouseInput), ("key", KeyboardInput)]


class Input(ct.Structure):
    _fields_ = [("type", win.DWORD), ("event", InputEvent)]


user32.GetCursorPos.argtypes = [ct.POINTER(win.POINT)]
user32.GetCursorPos.restype = win.BOOL
user32.SetCursorPos.argtypes = [ct.c_int, ct.c_int]
user32.SetCursorPos.restype = win.BOOL
user32.SendInput.argtypes = [win.UINT, ct.POINTER(Input), ct.c_int]
user32.SendInput.restype = win.UINT
user32.GetAsyncKeyState.argtypes = [ct.c_int]
user32.GetAsyncKeyState.restype = ct.c_short
user32.RegisterHotKey.argtypes = [win.HWND, ct.c_int, win.UINT, win.UINT]
user32.RegisterHotKey.restype = win.BOOL
user32.UnregisterHotKey.argtypes = [win.HWND, ct.c_int]
user32.UnregisterHotKey.restype = win.BOOL
user32.PeekMessageW.argtypes = [ct.POINTER(win.MSG), win.HWND, win.UINT, win.UINT, win.UINT]
user32.PeekMessageW.restype = win.BOOL
user32.SetProcessDpiAwarenessContext.argtypes = [win.HANDLE]
user32.SetProcessDpiAwarenessContext.restype = win.BOOL
WindowCallback = ct.WINFUNCTYPE(win.BOOL, win.HWND, win.LPARAM)
user32.EnumWindows.argtypes = [WindowCallback, win.LPARAM]
user32.EnumWindows.restype = win.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = win.HWND
user32.SetForegroundWindow.argtypes = [win.HWND]
user32.SetForegroundWindow.restype = win.BOOL
WindowProcedure = ct.WINFUNCTYPE(ct.c_ssize_t, win.HWND, win.UINT, win.WPARAM, win.LPARAM)
user32.CallWindowProcW.argtypes = [ct.c_void_p, win.HWND, win.UINT, win.WPARAM, win.LPARAM]
user32.CallWindowProcW.restype = ct.c_ssize_t
user32.GetGUIThreadInfo.argtypes = [win.DWORD, ct.POINTER(GuiThreadInfo)]
user32.GetGUIThreadInfo.restype = win.BOOL
user32.GetAncestor.argtypes = [win.HWND, win.UINT]
user32.GetAncestor.restype = win.HWND
user32.GetWindowLongPtrW.argtypes = [win.HWND, ct.c_int]
user32.GetWindowLongPtrW.restype = ct.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [win.HWND, ct.c_int, ct.c_ssize_t]
user32.SetWindowLongPtrW.restype = ct.c_ssize_t
user32.SetWindowPos.argtypes = [win.HWND, win.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, win.UINT]
user32.SetWindowPos.restype = win.BOOL
user32.ShowWindow.argtypes = [win.HWND, ct.c_int]
user32.ShowWindow.restype = win.BOOL
user32.GetClientRect.argtypes = [win.HWND, ct.POINTER(win.RECT)]
user32.GetClientRect.restype = win.BOOL
user32.ClientToScreen.argtypes = [win.HWND, ct.POINTER(win.POINT)]
user32.ClientToScreen.restype = win.BOOL
user32.IsWindowVisible.argtypes = [win.HWND]
user32.IsWindowVisible.restype = win.BOOL
user32.GetWindowTextW.argtypes = [win.HWND, win.LPWSTR, ct.c_int]
user32.GetWindowTextW.restype = ct.c_int
user32.GetClassNameW.argtypes = [win.HWND, win.LPWSTR, ct.c_int]
user32.GetClassNameW.restype = ct.c_int
user32.GetWindowThreadProcessId.argtypes = [win.HWND, ct.POINTER(win.DWORD)]
user32.GetWindowThreadProcessId.restype = win.DWORD
user32.PostMessageW.argtypes = [win.HWND, win.UINT, win.WPARAM, win.LPARAM]
user32.PostMessageW.restype = win.BOOL
kernel32.OpenProcess.argtypes = [win.DWORD, win.BOOL, win.DWORD]
kernel32.OpenProcess.restype = win.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [win.HANDLE, win.DWORD, win.LPWSTR, ct.POINTER(win.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = win.BOOL
kernel32.CloseHandle.argtypes = [win.HANDLE]
kernel32.CloseHandle.restype = win.BOOL

LEFT_DOWN = 0x0002
LEFT_UP = 0x0004
RIGHT_DOWN = 0x0008
RIGHT_UP = 0x0010
WHEEL = 0x0800
F9 = 0x78
PAUSE_SHORTCUT = "Ctrl + Alt + F9"
WM_HOTKEY = 0x0312
MOD_CONTROL_ALT_NO_REPEAT = 0x4003


@dataclass(frozen=True)
class DesktopWindow:
    handle: int
    title: str
    executable: str
    window_class: str


def window_info(handle):
    title = ct.create_unicode_buffer(512)
    window_class = ct.create_unicode_buffer(128)
    user32.GetWindowTextW(handle, title, len(title))
    user32.GetClassNameW(handle, window_class, len(window_class))
    if not title.value or window_class.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        return None

    pid = win.DWORD()
    user32.GetWindowThreadProcessId(handle, ct.byref(pid))
    executable = ""
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if process:
        try:
            path = ct.create_unicode_buffer(2048)
            length = win.DWORD(len(path))
            if kernel32.QueryFullProcessImageNameW(process, 0, path, ct.byref(length)):
                executable = PureWindowsPath(path.value).name.casefold()
        finally:
            kernel32.CloseHandle(process)
    return DesktopWindow(handle, title.value, executable, window_class.value)


def desktop_windows():
    windows = []

    @WindowCallback
    def collect(handle, _parameter):
        if user32.IsWindowVisible(handle):
            window = window_info(handle)
            if window is not None:
                windows.append(window)
        return True

    user32.EnumWindows(collect, 0)
    return windows


def foreground_window():
    handle = user32.GetForegroundWindow()
    return window_info(handle) if handle else None


def scroll_foreground(handle, direction):
    if user32.GetForegroundWindow() != handle:
        return False

    info = GuiThreadInfo(size=ct.sizeof(GuiThreadInfo))
    target = handle
    if user32.GetGUIThreadInfo(0, ct.byref(info)) and info.focus and user32.GetAncestor(info.focus, 2) == handle:
        target = info.focus

    point = cursor_position() or (0, 0)
    rect = win.RECT()
    if user32.GetClientRect(target, ct.byref(rect)):
        corner = win.POINT(0, 0)
        if user32.ClientToScreen(target, ct.byref(corner)):
            width, height = rect.right - rect.left, rect.bottom - rect.top
            if not (corner.x <= point[0] < corner.x + width and corner.y <= point[1] < corner.y + height):
                point = corner.x + width // 2, corner.y + height // 2
    position = (point[0] & 0xFFFF) | ((point[1] & 0xFFFF) << 16)
    wheel = ((direction * 120) & 0xFFFF) << 16
    if not user32.PostMessageW(target, 0x020A, wheel, position):  # WM_MOUSEWHEEL
        raise OSError("Windows couldn’t scroll the active window.")
    return True


def request_window_action(window, action):
    parameter = 0xF060 if action == "close" else 0xF020  # SC_CLOSE or SC_MINIMIZE
    if not user32.PostMessageW(window.handle, 0x0112, parameter, 0):  # WM_SYSCOMMAND
        raise OSError(f"Windows couldn’t {action} that window.")


def enable_dpi_awareness():
    # Per-monitor DPI keeps cursor coordinates aligned on differently scaled displays.
    user32.SetProcessDpiAwarenessContext(ct.c_void_p(-4))


def keyboard_window_handle(child):
    handle = user32.GetAncestor(child, 2)  # GA_ROOT
    if not handle or handle == child:
        raise OSError("Windows could not prepare the keyboard window.")
    style = user32.GetWindowLongPtrW(handle, -20)  # GWL_EXSTYLE
    ct.set_last_error(0)
    previous = user32.SetWindowLongPtrW(handle, -20, style | 0x08000000 | 0x80)  # NOACTIVATE | TOOLWINDOW
    if not previous and ct.get_last_error():
        raise OSError("Windows could not keep the keyboard from taking focus.")
    original = user32.GetWindowLongPtrW(handle, -4)  # GWLP_WNDPROC
    if not original:
        raise OSError("Windows could not prepare keyboard clicks.")

    @WindowProcedure
    def procedure(window, message, wparam, lparam):
        if message == 0x0021:  # WM_MOUSEACTIVATE
            return 3  # MA_NOACTIVATE
        return user32.CallWindowProcW(ct.c_void_p(original), window, message, wparam, lparam)

    pointer = ct.cast(procedure, ct.c_void_p).value
    if not user32.SetWindowLongPtrW(handle, -4, pointer):
        raise OSError("Windows could not keep typing focused on the selected app.")
    return handle, procedure


def show_keyboard_window(handle, x, y, width, height):
    if not user32.SetWindowPos(handle, ct.c_void_p(-1), x, y, width, height, 0x0010 | 0x0040):
        raise OSError("Windows could not show the keyboard.")


def send_key(virtual_key=0, text="", extended=False):
    flags = 0x0004 if text else int(extended)
    scan = ord(text) if text else 0
    records = (Input * 2)(
        Input(1, InputEvent(key=KeyboardInput(virtual_key, scan, flags, 0, 0))),
        Input(1, InputEvent(key=KeyboardInput(virtual_key, scan, flags | 0x0002, 0, 0))),
    )
    accepted = user32.SendInput(len(records), records, ct.sizeof(Input))
    if accepted == 1:
        key_up = (Input * 1)(records[1])
        user32.SendInput(1, key_up, ct.sizeof(Input))
    if accepted != len(records):
        raise OSError("Windows could not type in that window.")


def cursor_position():
    point = win.POINT()
    if user32.GetCursorPos(ct.byref(point)):
        return point.x, point.y
    return None


class PauseHotkey:
    def __init__(self):
        self.stopping = Event()
        self.triggered = Event()
        self.registered = False
        self.thread = Thread(target=self.listen, name="PalmCadence pause shortcut", daemon=True)
        self.thread.start()

    def listen(self):
        # Hotkey messages belong to this thread, independent of Tk's message loop.
        self.registered = bool(user32.RegisterHotKey(None, 1, MOD_CONTROL_ALT_NO_REPEAT, F9))
        if not self.registered:
            return
        try:
            message = win.MSG()
            while not self.stopping.is_set():
                if user32.PeekMessageW(ct.byref(message), None, WM_HOTKEY, WM_HOTKEY, 1):
                    self.triggered.set()
                self.stopping.wait(0.015)
        finally:
            user32.UnregisterHotKey(None, 1)

    def pressed(self):
        if self.registered:
            return self.triggered.is_set()
        return all(user32.GetAsyncKeyState(key) < 0 for key in (0x11, 0x12, F9))

    def close(self):
        self.stopping.set()
        self.thread.join(timeout=0.04)


class DesktopMouse:
    def __init__(self):
        self.held_button = None
        self.remainder = (0.0, 0.0)

    @staticmethod
    def send(*events):
        records = (Input * len(events))(*(Input(0, InputEvent(mouse=MouseInput(0, 0, data, flags, 0, 0))) for flags, data in events))
        return user32.SendInput(len(records), records, ct.sizeof(Input))

    def release(self):
        self.remainder = (0.0, 0.0)
        if self.held_button is not None:
            if self.send((self.held_button, 0)) == 1:
                self.held_button = None
            else:
                raise OSError("Windows did not release the mouse button.")

    def apply(self, gesture):
        if gesture.motion is not None:
            dx = gesture.motion[0] + self.remainder[0]
            dy = gesture.motion[1] + self.remainder[1]
            step_x, step_y = round(dx), round(dy)
            self.remainder = dx - step_x, dy - step_y
            if step_x or step_y:
                position = cursor_position()
                if position is None or not user32.SetCursorPos(position[0] + step_x, position[1] + step_y):
                    raise OSError("Windows did not move the pointer.")

        if gesture.button == "left_up":
            self.release()
        elif gesture.button == "left_down":
            if self.send((LEFT_DOWN, 0)) != 1:
                raise OSError("Windows did not start the drag.")
            self.held_button = LEFT_UP
        elif gesture.button in ("left_click", "right_click"):
            down, up = (LEFT_DOWN, LEFT_UP) if gesture.button == "left_click" else (RIGHT_DOWN, RIGHT_UP)
            accepted = self.send((down, 0), (up, 0))
            if accepted == 1:
                self.held_button = up
                self.release()
            elif accepted != 2:
                raise OSError("Windows did not accept the click.")

        if gesture.wheel and self.send((WHEEL, gesture.wheel * 120)) != 1:
            raise OSError("Windows did not accept the scroll.")
