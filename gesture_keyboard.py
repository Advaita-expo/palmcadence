import tkinter as tk

from windows_input import keyboard_window_handle, send_key, show_keyboard_window, user32


ROWS = (
    tuple("1234567890-=") + ("Backspace",),
    ("Tab",) + tuple("qwertyuiop[]"),
    tuple("asdfghjkl;'") + ("Enter",),
    ("Shift",) + tuple("zxcvbnm,./"),
    ("Esc", "Left", "Space", "Right", "Up", "Down", "Hide"),
)
SPECIAL = {"Backspace": (0x08, False), "Tab": (0x09, False), "Enter": (0x0D, False),
           "Esc": (0x1B, False), "Left": (0x25, True), "Up": (0x26, True),
           "Right": (0x27, True), "Down": (0x28, True)}
SHIFTED = dict(zip("1234567890-=[];'/,.", '!@#$%^&*()_+{}:"?<>'))


class GestureKeyboard:
    def __init__(self, root):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.title("PalmCadence keyboard")
        self.window.overrideredirect(True)
        self.window.configure(bg="#101B29", padx=12, pady=9)
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", self.hide)
        self.shift = False
        self.handle = None
        self.window_procedure = None
        self.last_target = None
        self.watch_job = None
        self.keys = {}
        self.drag_origin = None

        header = tk.Frame(self.window, bg="#101B29")
        header.pack(fill="x", pady=(0, 5))
        heading = tk.Label(header, text="PalmCadence keyboard", bg="#101B29", fg="#F4F7FD",
                           font=("Segoe UI", 11, "bold"), cursor="fleur")
        heading.pack(side="left")
        heading.bind("<ButtonPress-1>", self.start_drag)
        heading.bind("<B1-Motion>", self.drag)
        self.feedback = tk.StringVar(value="Select a text field, then pinch each key.")
        tk.Label(header, textvariable=self.feedback, bg="#101B29", fg="#AAB9CE", font=("Segoe UI", 9)).pack(side="right")

        for row_keys in ROWS:
            row = tk.Frame(self.window, bg="#101B29")
            row.pack(fill="x", pady=2)
            for key in row_keys:
                width = 18 if key == "Space" else 8 if len(key) > 1 else 3
                widget = tk.Button(row, text=key, width=width, padx=2, pady=4, relief="flat", bd=0,
                                   bg="#20334A", fg="#F4F7FD", activebackground="#75EAD5",
                                   activeforeground="#101B29", font=("Segoe UI", 10, "bold"), takefocus=False,
                                   command=lambda value=key: self.press(value), cursor="hand2")
                widget.pack(side="left", fill="x", expand=True, padx=2)
                self.keys[key] = widget

    def show(self):
        self.window.update_idletasks()
        if self.handle is None:
            self.handle, self.window_procedure = keyboard_window_handle(self.window.winfo_id())
        width, height = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, self.root.winfo_screenheight() - height - 72)
        self.capture_target()
        show_keyboard_window(self.handle, x, y, width, height)
        if self.watch_job is None:
            self.watch_job = self.window.after(40, self.watch_target)
        self.feedback.set("Select a text field, then pinch each key.")

    def hide(self):
        if self.watch_job is not None:
            self.window.after_cancel(self.watch_job)
            self.watch_job = None
        if self.handle is not None:
            user32.ShowWindow(self.handle, 0)

    def capture_target(self):
        foreground = user32.GetForegroundWindow()
        dashboard = user32.GetAncestor(self.root.winfo_id(), 2)
        if foreground != self.handle:
            self.last_target = foreground if foreground and foreground != dashboard else None
        return foreground

    def watch_target(self):
        self.capture_target()
        self.watch_job = self.window.after(40, self.watch_target)

    def start_drag(self, event):
        self.drag_origin = (event.x_root - self.window.winfo_rootx(), event.y_root - self.window.winfo_rooty())

    def drag(self, event):
        if self.handle and self.drag_origin:
            x, y = event.x_root - self.drag_origin[0], event.y_root - self.drag_origin[1]
            show_keyboard_window(self.handle, x, y, self.window.winfo_width(), self.window.winfo_height())

    def update_shift(self):
        for key, widget in self.keys.items():
            if len(key) == 1:
                widget.configure(text=self.character(key))
        self.keys["Shift"].configure(bg="#3D756E" if self.shift else "#20334A")

    def character(self, key):
        return SHIFTED.get(key, key.upper()) if self.shift else key

    def press(self, key):
        if key == "Hide":
            self.hide()
            return
        if key == "Shift":
            self.shift = not self.shift
            self.update_shift()
            return

        foreground = self.capture_target()
        if foreground == self.handle and self.last_target and user32.SetForegroundWindow(self.last_target):
            self.window.after(28, self.type_key, key, self.last_target)
            return
        self.type_key(key, self.last_target)

    def type_key(self, key, target):
        if not target or user32.GetForegroundWindow() != target:
            self.feedback.set("Select a text field in the app you want to type in.")
            return
        try:
            if key in SPECIAL:
                code, extended = SPECIAL[key]
                send_key(virtual_key=code, extended=extended)
            else:
                send_key(text=" " if key == "Space" else self.character(key))
                if self.shift:
                    self.shift = False
                    self.update_shift()
            self.feedback.set("Pinch each key to type.")
        except OSError as error:
            self.feedback.set(str(error))
