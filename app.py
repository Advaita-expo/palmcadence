import json
import os
import re
import sys
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic, sleep
from tkinter import messagebox

from PIL import Image, ImageTk

from chrome_profiles import load_profiles, saved_profile, save_profile
from cursor_ring import CursorRing
from gesture_keyboard import GestureKeyboard
from gestures import CAPTURE_TIMEOUT, Gesture, GestureTracker
from local_voice import LocalVoiceControl, microphone_choices
from online_answers import AnswerUnavailable, answer
from tracking import CONNECTIONS, Camera
from voice import PUBLIC_SITES, SCROLL_ACTIONS, Command, command_text, interpret_spoken, open_chrome, open_web_page, search_google, speech_threshold
from windows_input import (
    PAUSE_SHORTCUT, DesktopMouse, PauseHotkey, enable_dpi_awareness, foreground_window, request_window_action, scroll_foreground,
)


BG = "#0C1420"
PANEL = "#131F2F"
SURFACE = "#1B2B3C"
LINE = "#26384D"
SCREEN = "#0A1220"
TEXT = "#F4F7FD"
MUTED = "#AAB9CE"
TEAL = "#75EAD5"
AMBER = "#F9CD8F"
FONT = "Segoe UI"
CHROME_QUESTION = "Sure. Which Chrome profile should I use?"
CHROME_REPLY_SECONDS = 45
CHROME_FOLLOW_UPS = {"chrome_profile_options", "repeat_chrome_prompt", "wait_for_chrome_profile",
                     "ambiguous_chrome_profile", "listening_reply", "conversation_reply"}


@dataclass
class VoiceScroll:
    window: int
    direction: int
    steps_left: int | None
    next_step: float


def label(parent, text, size=10, color=TEXT, bg=PANEL, bold=False, **options):
    return tk.Label(parent, text=text, bg=bg, fg=color, font=(FONT, size, "bold" if bold else "normal"), **options)


def button(parent, text, command, primary=False):
    background, foreground = (TEAL, BG) if primary else (SURFACE, TEXT)
    hover = "#A0F5E6" if primary else LINE
    return tk.Button(parent, text=text, command=command, bg=background, fg=foreground, activebackground=hover,
                     activeforeground=foreground, disabledforeground="#667684", relief="flat", bd=0, padx=14, pady=7,
                     font=(FONT, 10, "bold"), cursor="hand2", highlightthickness=1, highlightbackground=background,
                     highlightcolor=TEAL)


class PalmCadence:
    def __init__(self, root):
        self.root = root
        self.mouse = DesktopMouse()
        self.tracker = GestureTracker()
        self.camera = None
        self.camera_state = "off"
        self.camera_error = ""
        self.tracking_error = ""
        self.tracking_ready = False
        self.retry_camera = False
        self.open_started = 0.0
        self.control = False
        self.hotkey = None
        self.voice = None
        self.voice_scroll = None
        self.voice_before_reply = ""
        self.mic_name = ""
        self.pending_query = None
        self.answer_request = 0
        self.answer_results = SimpleQueue()
        self.latest_answer = None
        self.keyboard = None
        self.chrome_profiles = load_profiles()
        selected = saved_profile()
        self.chrome_selection = tk.StringVar(value=selected if any(p.directory == selected for p in self.chrome_profiles) else "")
        self.chrome_caption = tk.StringVar()
        self.update_chrome_caption()
        self.ring = CursorRing(round(58 * root.winfo_fpixels("1i") / 96))
        self.ring_until = 0.0
        self.frame = None
        self.preview_frame = None
        self.accept_after = 0.0
        self.feedback_until = 0.0
        self.last_rendered = 0.0
        self.preview_image = None
        self.speed = tk.DoubleVar(value=1.0)
        self.camera_choice = tk.IntVar(value=-1)
        self.mic_choice = tk.IntVar(value=-1)

        root.title("PalmCadence · Jarvis voice controls")
        root.configure(bg=BG)
        root.minsize(810, 560)
        screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
        width = max(810, min(1320, screen_width - 44))
        height = max(560, min(900, screen_height - 82))
        x, y = (screen_width - width) // 2, max(0, (screen_height - height - 45) // 2)
        root.geometry(f"{width}x{height}+{max(0, x)}+{y}")
        icon = Path(__file__).resolve().parent / "assets" / "palmcadence.ico"
        if icon.is_file():
            root.iconbitmap(str(icon))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _event: self.pause("Paused") if self.control else None)
        self.build()
        self.sync_controls()
        root.after(22, self.tick)

    def build(self):
        shell = tk.Frame(self.root, bg=BG, padx=21, pady=17)
        shell.pack(fill="both", expand=True)

        header = tk.Frame(shell, bg=BG)
        header.pack(fill="x", pady=(0, 15))
        label(header, "PalmCadence", 24, bg=BG, bold=True).pack(side="left")
        self.primary = button(header, "Start hands", self.toggle_control, primary=True)
        self.primary.pack(side="right")
        self.voice_button = button(header, "Turn on voice", self.toggle_voice)
        self.voice_button.pack(side="right", padx=(0, 7))
        self.stop_button = button(header, "Stop camera", self.stop_camera)
        self.status = label(header, "", 10, MUTED, BG, padx=12)
        self.status.pack(side="right")

        footer = tk.Frame(shell, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        voice_row = tk.Frame(footer, bg=BG)
        voice_row.pack(side="bottom", fill="x", pady=(6, 0))
        label(voice_row, f"{PAUSE_SHORTCUT} pauses hand control", 9, MUTED, BG).pack(side="left")
        self.mic_meter = tk.Canvas(voice_row, width=54, height=6, highlightthickness=0, bd=0, bg=LINE)
        self.mic_meter.pack(side="right", padx=(6, 0))
        self.mic_fill = self.mic_meter.create_rectangle(0, 0, 0, 6, fill=TEAL, outline="")
        self.voice_status = label(voice_row, "Voice off", 9, MUTED, BG, justify="right", anchor="e", wraplength=410)
        self.voice_status.pack(side="right")
        tools = tk.Frame(footer, bg=BG)
        tools.pack(fill="x")
        self.build_settings(tools)
        button(tools, "Gestures", self.show_gestures).pack(side="left", padx=(8, 0))
        button(tools, "Find cursor", self.find_cursor).pack(side="right")
        button(tools, "Keyboard", self.show_keyboard_from_button).pack(side="right", padx=(0, 8))
        self.build_chrome_picker(tools)
        self.answer_row = tk.Frame(footer, bg=SURFACE, padx=10, pady=6)
        self.answer_label = label(self.answer_row, "", 10, TEXT, SURFACE, justify="left")
        self.answer_label.pack(side="left", fill="x", expand=True)
        self.source_button = button(self.answer_row, "Open source", self.open_source_from_button)
        self.answer_row.bind("<Configure>", self.wrap_answer)

        self.correction_row = tk.Frame(shell, bg=PANEL, padx=10, pady=6)
        label(self.correction_row, "Edit what Jarvis heard", 10, bold=True).pack(side="left", padx=(0, 8))
        self.correction = tk.StringVar()
        button(self.correction_row, "Run command", self.run_correction).pack(side="right", padx=(8, 0))
        self.correction_entry = tk.Entry(self.correction_row, textvariable=self.correction, bg=SCREEN, fg=TEXT,
                                         insertbackground=TEXT, relief="flat", font=(FONT, 10))
        self.correction_entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.correction_entry.bind("<Return>", lambda _event: self.run_correction())

        self.build_chrome_prompt(shell)
        self.preview_panel = main = tk.Frame(shell, bg=PANEL, padx=12, pady=10, highlightthickness=1, highlightbackground=LINE)
        main.pack(fill="both", expand=True)
        preview_header = tk.Frame(main, bg=PANEL)
        preview_header.pack(fill="x", pady=(0, 8))
        label(preview_header, "Camera preview", 12, bold=True).pack(side="left")
        self.hand_status = label(preview_header, "", 9, color=MUTED)
        self.hand_status.pack(side="right")
        feedback = tk.Frame(main, bg=SURFACE, padx=9, pady=6)
        feedback.pack(side="bottom", fill="x", pady=(8, 0))
        self.gesture_label = label(feedback, "Open your hand and move your palm. Relax your hand to reposition.", 10, TEXT, SURFACE)
        self.gesture_label.pack(anchor="w")
        self.preview = tk.Canvas(main, bg=SCREEN, bd=0, highlightthickness=0, width=500, height=315)
        self.preview.pack(fill="both", expand=True)
        self.preview.bind("<Configure>", lambda _event: self.render())

    def build_settings(self, parent):
        settings = tk.Menubutton(parent, text="Settings ▾", bg=SURFACE, fg=TEXT, activebackground=LINE,
                                 activeforeground=TEXT, font=(FONT, 9), padx=10, pady=7, indicatoron=False,
                                 highlightthickness=1, highlightbackground=SURFACE, highlightcolor=TEAL, takefocus=True)
        settings.pack(side="left")
        menu = tk.Menu(settings, tearoff=False)
        speed = tk.Menu(menu, tearoff=False)
        for name, value in (("Slow", 0.65), ("Normal", 1.0), ("Fast", 1.55)):
            speed.add_radiobutton(label=name, variable=self.speed, value=value)
        menu.add_cascade(label="Pointer speed", menu=speed)
        self.camera_menu = tk.Menu(menu, tearoff=False)
        self.camera_menu.add_radiobutton(label="Automatic", variable=self.camera_choice, value=-1)
        for index in range(5):
            name = f"Camera {index + 1}"
            self.camera_menu.add_radiobutton(label=name, variable=self.camera_choice, value=index)
        menu.add_cascade(label="Webcam", menu=self.camera_menu)
        self.mic_menu = tk.Menu(menu, tearoff=False, postcommand=self.refresh_microphones)
        menu.add_cascade(label="Microphone", menu=self.mic_menu)
        settings.configure(menu=menu)

    def refresh_microphones(self):
        self.mic_menu.delete(0, "end")
        self.mic_menu.add_radiobutton(label="Automatic (Windows default)", variable=self.mic_choice, value=-1,
                                      command=self.restart_voice)
        try:
            choices = microphone_choices()
        except (OSError, RuntimeError):
            choices = []
        for index, name in choices:
            self.mic_menu.add_radiobutton(label=name, variable=self.mic_choice, value=index, command=self.restart_voice)

    def restart_voice(self):
        if self.voice:
            self.stop_voice()
            self.toggle_voice()

    def selected_profile(self):
        directory = self.chrome_selection.get()
        return next((profile for profile in self.chrome_profiles if profile.directory == directory), None)

    def update_chrome_caption(self):
        profile = self.selected_profile()
        name = profile.name if profile else "Chrome profile"
        self.chrome_caption.set((name[:24] + "…" if len(name) > 25 else name) + " ▾")

    def choose_chrome_profile(self):
        self.update_chrome_caption()
        try:
            save_profile(self.chrome_selection.get())
        except OSError:
            self.show_gesture("Using this Chrome profile for this session.")

    def build_chrome_picker(self, parent):
        picker = tk.Menubutton(parent, textvariable=self.chrome_caption, bg=SURFACE, fg=TEXT,
                               activebackground=LINE, activeforeground=TEXT, font=(FONT, 10, "bold"),
                               padx=13, pady=7, indicatoron=False, takefocus=True)
        picker.pack(side="left", padx=(8, 0))
        menu = tk.Menu(picker, tearoff=False)
        menu.add_radiobutton(label="Chrome default", variable=self.chrome_selection, value="",
                             command=self.choose_chrome_profile)
        for number, profile in enumerate(self.chrome_profiles, start=1):
            menu.add_radiobutton(label=f"{number}. {profile.label}", variable=self.chrome_selection,
                                 value=profile.directory, command=self.choose_chrome_profile)
        if self.chrome_profiles:
            menu.add_separator()
            menu.add_command(label="Open selected Chrome profile", command=self.open_selected_profile)
        picker.configure(menu=menu)

    def open_selected_profile(self):
        profile = self.selected_profile()
        if profile:
            try:
                open_chrome(profile)
            except OSError as error:
                self.show_gesture(str(error))
        else:
            self.show_gesture("Choose a Chrome profile from the menu.")

    def build_chrome_prompt(self, parent):
        self.chrome_prompt = tk.Frame(parent, bg=PANEL, padx=12, pady=9)
        header = tk.Frame(self.chrome_prompt, bg=PANEL)
        header.pack(fill="x", pady=(0, 7))
        label(header, "Which Chrome profile?", 12, bold=True).pack(side="left")
        button(header, "Cancel", self.cancel_chrome_prompt).pack(side="right", padx=(7, 0))
        self.profile_open = button(header, "Open profile", self.open_prompted_profile, primary=True)
        self.profile_open.pack(side="right")
        label(self.chrome_prompt, "Say a profile name or number, or select one below.", 9, MUTED).pack(anchor="w", pady=(0, 5))
        scroll = tk.Scrollbar(self.chrome_prompt)
        self.profile_options = tk.Listbox(self.chrome_prompt, height=min(5, max(1, len(self.chrome_profiles))), bg=SCREEN,
                                          fg=TEXT, selectbackground=TEAL, selectforeground=BG, exportselection=False,
                                          relief="flat", borderwidth=0, font=(FONT, 10), yscrollcommand=scroll.set,
                                          highlightthickness=1, highlightbackground=LINE, highlightcolor=TEAL)
        if len(self.chrome_profiles) > 5:
            scroll.configure(command=self.profile_options.yview)
            scroll.pack(side="right", fill="y")
        self.profile_options.pack(fill="x")
        for number, profile in enumerate(self.chrome_profiles, 1):
            self.profile_options.insert(tk.END, f"{number}.  {profile.label}")
        self.profile_options.bind("<<ListboxSelect>>", lambda _event: self.profile_open.configure(
            state="normal" if self.profile_options.curselection() else "disabled"))
        for event in ("<Return>", "<Double-Button-1>"):
            self.profile_options.bind(event, lambda _event: self.open_prompted_profile())

    def ask_chrome_profile(self):
        self.pending_query = ("chrome_profile", monotonic() + CHROME_REPLY_SECONDS)
        self.voice.choosing_chrome_profile.set()
        self.profile_options.selection_clear(0, tk.END)
        self.profile_options.yview_moveto(0)
        self.profile_open.configure(state="disabled")
        if not self.chrome_prompt.winfo_manager():
            self.chrome_prompt.pack(fill="x", pady=(0, 8), before=self.preview_panel)
        if self.root.state() == "iconic":
            self.root.deiconify()
        self.root.lift()

    def describe_chrome_profiles(self):
        count = len(self.chrome_profiles)
        limit = 3 if count > 4 else count
        options = []
        for number, profile in enumerate(self.chrome_profiles[:limit], 1):
            if "@" in profile.name:
                options.append(f"Number {number} has its account name on screen.")
            else:
                options.append(f"Number {number} is {profile.name[:48]}.")
        intro = f"You have {count} profiles. " if count > limit else ""
        end = "The full list is on screen. Which one should I use?" if count > limit else "Which one should I use?"
        return intro + " ".join(options) + " " + end

    def clear_chrome_prompt(self):
        if self.pending_query and self.pending_query[0] == "chrome_profile":
            self.pending_query = None
            if self.voice:
                self.voice.choosing_chrome_profile.clear()
            self.chrome_prompt.pack_forget()
            self.correction_row.pack_forget()

    def cancel_chrome_prompt(self):
        self.clear_chrome_prompt()
        self.voice_status.configure(text="Chrome profile selection canceled.", fg=MUTED)

    def open_prompted_profile(self):
        selected = self.profile_options.curselection()
        if selected and self.pending_query and self.pending_query[0] == "chrome_profile":
            profile = self.chrome_profiles[selected[0]]
            self.clear_chrome_prompt()
            self.handle_voice_command(None, Command("open_chrome_profile", profile=profile))

    def show_keyboard(self):
        try:
            if self.keyboard is None:
                self.keyboard = GestureKeyboard(self.root)
            self.keyboard.show()
        except OSError as error:
            self.show_gesture(str(error))
            raise

    def show_keyboard_from_button(self):
        try:
            self.show_keyboard()
        except OSError:
            pass

    def show_gestures(self):
        if self.control:
            self.pause("Paused")
        messagebox.showinfo("PalmCadence gestures", "Move with an open hand or a pointing index finger.\n"
                            "Relax your fingers or lower your hand to reposition.\n\n"
                            "Click by tapping your thumb and index finger together.\n"
                            "Drag by holding that pinch while moving your hand.\n"
                            "Right-click by tapping your thumb and middle finger.\n"
                            "Hold your thumb and ring finger together to open the keyboard.\n"
                            "Make a V with two fingers and move your hand slightly up or down. Hold there to scroll. "
                            "Relax your fingers to stop.", parent=self.root)

    def sync_controls(self):
        if self.camera_state == "live" and self.tracking_error:
            headline, action, enabled = "Tracking unavailable", "Retry", True
        elif self.camera_state == "live" and not self.tracking_ready:
            headline, action, enabled = "Camera live", "Loading tracking…", False
        else:
            headline, action, enabled = {
                "off": ("Camera off", "Start hands", True),
                "opening": ("Opening camera", "Starting…", False),
                "live": ("Control on", "Pause", True) if self.control else ("Paused", "Resume", True),
                "stopping": ("Closing camera", "Stopping…", False),
                "error": ("Camera unavailable", "Retry", self.camera is None),
            }[self.camera_state]
        color = TEAL if self.control else AMBER if self.camera_state == "error" or self.tracking_error else MUTED
        self.status.configure(text=headline, fg=color)
        self.primary.configure(text=action, state="normal" if enabled else "disabled")
        if self.camera_state in ("opening", "live"):
            self.stop_button.pack(side="right", padx=(0, 7), before=self.status)
        else:
            self.stop_button.pack_forget()
        for index in range(6):
            self.camera_menu.entryconfigure(index, state="disabled" if self.camera else "normal")

    def toggle_control(self):
        if self.control:
            self.pause("Paused")
        elif self.camera_state == "live":
            if self.tracking_error:
                self.retry_camera = True
                self.stop_camera()
            elif self.tracking_ready and self.frame and monotonic() - self.frame.captured_at <= CAPTURE_TIMEOUT:
                self.enable_control()
            else:
                self.show_gesture("Waiting for the camera")
        elif self.camera is None:
            self.start_camera()

    def start_camera(self):
        self.camera_state = "opening"
        self.camera_error = self.tracking_error = ""
        self.tracking_ready = False
        self.open_started = monotonic()
        self.camera = Camera(self.camera_choice.get())
        self.show_gesture("Starting your webcam…")
        self.sync_controls()
        self.render()

    def enable_control(self):
        self.tracker.reset()
        self.accept_after = monotonic()
        self.hotkey = PauseHotkey()
        self.control = True
        self.ring.follow()
        self.show_gesture("Open your hand to move the cursor")
        self.sync_controls()

    def find_cursor(self):
        self.ring_until = monotonic() + 2.5
        self.ring.follow()

    def toggle_voice(self):
        if self.voice:
            self.stop_voice()
            return
        self.voice_status.configure(text="Starting Jarvis and opening the microphone…", fg=MUTED)
        self.voice_button.configure(text="Turn off voice")
        self.voice = LocalVoiceControl(profiles=self.chrome_profiles, microphone=self.mic_choice.get())

    def stop_voice(self, message="Voice off", color=MUTED):
        self.voice_scroll = None
        self.clear_chrome_prompt()
        self.pending_query = None
        self.answer_request += 1
        if self.voice:
            self.voice.stop()
            self.voice = None
        self.voice_button.configure(text="Turn on voice")
        self.voice_status.configure(text=message, fg=color)
        self.mic_meter.coords(self.mic_fill, 0, 0, 0, 6)
        self.correction_row.pack_forget()

    def update_voice(self):
        if self.pending_query and self.pending_query[0] == "chrome_profile" and monotonic() >= self.pending_query[1]:
            self.clear_chrome_prompt()
            self.voice_status.configure(text="Chrome profile selection timed out. Say “Open Chrome” to choose again.", fg=MUTED)
        while self.voice:
            try:
                event, value = self.voice.events.get_nowait()
            except Empty:
                break
            if event == "ready":
                self.mic_name = value
                self.voice_status.configure(text=f"Listening · {value}", fg=TEAL)
            elif event == "level":
                self.mic_meter.coords(self.mic_fill, 0, 0, 54 * max(0, min(100, value)) / 100, 6)
            elif event == "speaking":
                self.voice_before_reply = self.voice_status["text"]
                self.voice_status.configure(text="Jarvis is speaking…", fg=MUTED)
                self.mic_meter.coords(self.mic_fill, 0, 0, 0, 6)
            elif event == "resumed":
                if self.voice_status["text"] == "Jarvis is speaking…":
                    self.voice_status.configure(text=self.voice_before_reply or "Listening", fg=TEAL)
            elif event == "error":
                self.stop_voice(value, AMBER)
            elif event == "speech_error":
                self.voice_status.configure(text=f"Spoken replies unavailable · {value}", fg=AMBER)
            elif event == "processing":
                self.voice_status.configure(text="Recognizing speech…", fg=MUTED)
            elif event == "transcript":
                self.handle_transcript(*value)

    def handle_transcript(self, text, score):
        choosing_profile = bool(self.pending_query and self.pending_query[0] == "chrome_profile")
        if choosing_profile and monotonic() >= self.pending_query[1]:
            self.clear_chrome_prompt()
            choosing_profile = False
        command = interpret_spoken(text, self.voice.commands, choosing_profile)
        if not text:
            self.voice_status.configure(text=f"Listening · {self.mic_name}", fg=TEAL)
            return
        if score < speech_threshold(command, choosing_profile):
            self.show_correction(text, "I couldn’t hear that clearly.")
            return
        keeps_context = command is not None and command.action == "wake"
        if choosing_profile:
            if not command or command.action in ("unknown_app", "unknown_profile"):
                self.show_correction(text, "I couldn’t match that profile. Say its name or the number shown.")
                return
            keeps_context = keeps_context or command.action in CHROME_FOLLOW_UPS
            if keeps_context:
                self.pending_query = ("chrome_profile", monotonic() + CHROME_REPLY_SECONDS)
            else:
                self.clear_chrome_prompt()
        if command and command.action in ("unknown_app", "unknown_profile"):
            prompt = ("Say the number next to the Chrome profile name." if command.action == "unknown_profile"
                      else f"I couldn’t match “{command.query}” to an app.")
            self.show_correction(text, prompt)
            return
        if self.pending_query and not keeps_context:
            action, expires = self.pending_query
            if not command and monotonic() < expires:
                query = command_text(text).strip(" .,?!")
                if action == "weather":
                    query = re.sub(r"^(?:in |for )", "", query, flags=re.IGNORECASE)[:80]
                if query:
                    command = Command(action, query=query[:240])
            self.pending_query = None
        if command:
            self.correction_row.pack_forget()
            self.handle_voice_command(text, command)
        else:
            self.show_correction(text, "I heard this, but couldn’t match it to a command.")

    def show_correction(self, text, message):
        self.voice_status.configure(text=message, fg=AMBER)
        if self.root.focus_get() != self.correction_entry:
            self.correction.set(text[:300])
        if not self.correction_row.winfo_manager():
            self.correction_row.pack(fill="x", pady=(0, 8), before=self.preview_panel)

    def run_correction(self):
        text = self.correction.get().strip()
        if self.voice and text:
            self.handle_transcript(text, 1.0)

    def wrap_answer(self, event=None):
        source_width = self.source_button.winfo_reqwidth() + 10 if self.latest_answer else 0
        width = event.width if event else self.answer_row.winfo_width()
        self.answer_label.configure(wraplength=max(200, width - source_width - 20))

    def display_answer(self, message, result=None):
        self.latest_answer = result
        self.answer_label.configure(text=message)
        if result:
            self.source_button.configure(text=result.source)
            if not self.source_button.winfo_manager():
                self.source_button.pack(side="right", padx=(10, 0))
        else:
            self.source_button.pack_forget()
        if not self.answer_row.winfo_manager():
            self.answer_row.pack(fill="x", pady=(8, 0))
        self.wrap_answer()

    def open_answer_source(self):
        if not self.latest_answer:
            return False
        os.startfile(self.latest_answer.url)
        return True

    def open_source_from_button(self):
        try:
            self.open_answer_source()
        except OSError:
            self.voice_status.configure(text="Couldn’t open the source in your browser.", fg=AMBER)

    def request_answer(self, action, query):
        self.answer_request += 1
        request_id = self.answer_request
        self.display_answer("Checking the latest weather…" if action == "weather" else
                            "Fetching headlines…" if action == "headlines" else "Looking that up…")

        def get_answer():
            try:
                result = answer(action, query)
                self.answer_results.put((request_id, result, result.text))
            except AnswerUnavailable as error:
                self.answer_results.put((request_id, None, str(error)))

        Thread(target=get_answer, name="PalmCadence online answer", daemon=True).start()

    def update_answers(self):
        while True:
            try:
                request_id, result, message = self.answer_results.get_nowait()
            except Empty:
                return
            if self.voice and request_id == self.answer_request:
                self.display_answer(message, result)
                self.voice.speak(message)

    def handle_voice_command(self, text, command):
        action = command.action
        if action == "stop":
            self.stop_voice()
            return

        if action not in SCROLL_ACTIONS:
            self.voice_scroll = None
        outcome, color, reply = "Listening", TEAL, None
        try:
            opens_chrome = action == "open" and command.app.name == "Google Chrome"
            if opens_chrome and len(self.chrome_profiles) > 1:
                self.ask_chrome_profile()
                outcome = reply = CHROME_QUESTION
            elif action == "chrome_profile_options":
                outcome = "Which profile should I use?"
                reply = self.describe_chrome_profiles()
            elif action == "repeat_chrome_prompt":
                outcome = reply = "Which Chrome profile should I use? A name or number works."
            elif action == "wait_for_chrome_profile":
                outcome = reply = "Of course. Take your time."
            elif action == "ambiguous_chrome_profile":
                if not self.pending_query or self.pending_query[0] != "chrome_profile":
                    self.ask_chrome_profile()
                if len(command.profile_numbers) == 2:
                    first, second = command.profile_numbers
                    outcome = reply = f"I found two matches. Did you mean number {first} or number {second}?"
                else:
                    outcome = reply = "A few profiles match. Which number should I use?"
            elif action == "open_chrome_profile" or (opens_chrome and self.chrome_profiles):
                profile = command.profile or self.chrome_profiles[0]
                open_chrome(profile)
                outcome = f"Opening Chrome · {profile.label}"
                reply = f"Okay, opening Chrome as {profile.name}." if "@" not in profile.name else "Okay, opening that Chrome profile."
            elif action == "open":
                command.app.open()
                outcome = reply = f"Opening {command.app.name}."
            elif action == "show_keyboard":
                self.show_keyboard()
                outcome = reply = "Keyboard ready."
            elif action == "hide_keyboard":
                if self.keyboard:
                    self.keyboard.hide()
                outcome = reply = "I’ve hidden the keyboard."
            elif action == "wake":
                outcome = "I’m listening. Say a command."
            elif action == "close":
                command.app.close()
                outcome = reply = f"Closing {command.app.name}."
            elif action == "search_google":
                search_google(command.query, self.selected_profile())
                outcome = f"Searching Google for {command.query}"
                reply = f"I’ll search Google for {command.query}."
            elif action == "open_site":
                name, url = PUBLIC_SITES[command.query]
                open_web_page(url, self.selected_profile())
                outcome = reply = f"Opening {name}."
            elif action == "weather" and not command.query:
                self.pending_query = ("weather", monotonic() + 25)
                outcome = reply = "Which city would you like the weather for?"
            elif action in ("weather", "headlines", "lookup"):
                self.request_answer(action, command.query)
                outcome = "Checking online"
            elif action == "open_answer_source":
                opened = self.open_answer_source()
                reply = outcome = "Opening the source." if opened else "Ask me for an online answer first."
            elif action == "cancel":
                self.answer_request += 1
                if self.latest_answer is None:
                    self.answer_row.pack_forget()
                reply = outcome = "Okay."
            elif action in SCROLL_ACTIONS:
                window = foreground_window()
                if not window or window.title.startswith("PalmCadence ·"):
                    raise OSError("Bring the window you want to scroll to the front.")
                direction = 1 if action.endswith("up") else -1
                steps = None if action.startswith("keep_") else 5
                self.voice_scroll = VoiceScroll(window.handle, direction, steps, monotonic())
                outcome = "Scrolling up" if direction > 0 else "Scrolling down"
            elif action == "stop_scrolling":
                self.tracker.reset_scroll()
                outcome = "Scrolling stopped"
            elif action == "tell_time":
                outcome = f"It’s {datetime.now().strftime('%I:%M %p').lstrip('0')}."
                reply = outcome
            elif action == "tell_date":
                today = datetime.now()
                outcome = f"Today is {today:%A, %B} {today.day}."
                reply = outcome
            elif action == "listening_reply":
                reply = outcome = "Yes, I’m listening."
            elif action == "conversation_reply":
                reply = outcome = command.query
            elif action == "voice_help":
                reply = outcome = "I can open apps, show the keyboard, search Google, and read the latest news or weather."
            elif action == "search_help":
                self.pending_query = ("search_google", monotonic() + 25)
                reply = outcome = "What should I search Google for?"
            elif action in ("close_window", "minimize_window"):
                window = foreground_window()
                if not window:
                    raise OSError("No active app window found.")
                operation = "close" if action == "close_window" else "minimize"
                request_window_action(window, operation)
                outcome = "Closing window" if operation == "close" else "Minimizing window"
            elif action in ("move_cursor", "click", "double_click", "right_click"):
                if self.mouse.held_button is not None:
                    self.mouse.release()
                    self.tracker.reset()
                if action == "move_cursor":
                    self.mouse.apply(Gesture("Move", motion=command.motion))
                    self.find_cursor()
                else:
                    event = Gesture("Click", button="right_click" if action == "right_click" else "left_click")
                    self.mouse.apply(event)
                    if action == "double_click":
                        self.mouse.apply(event)
                outcome = "Done"
            elif action == "show":
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
            elif action == "find":
                self.find_cursor()
            elif action == "pause" and self.control:
                self.pause("Paused by voice")
            elif action == "start" and not self.control:
                self.toggle_control()
        except OSError as error:
            outcome, reply, color = str(error), str(error), AMBER
        self.voice_status.configure(text=f"Heard “{text}” · {outcome}" if text else outcome, fg=color)
        if reply and self.voice:
            self.voice.speak(reply)

    def update_voice_scroll(self, now):
        scroll = self.voice_scroll
        if not scroll or now < scroll.next_step:
            return
        try:
            if not scroll_foreground(scroll.window, scroll.direction):
                self.voice_scroll = None
                self.voice_status.configure(text="Scrolling stopped · Active window changed", fg=MUTED)
                return
        except OSError as error:
            self.voice_scroll = None
            self.voice_status.configure(text=str(error), fg=AMBER)
            return
        scroll.next_step = now + 0.085
        if scroll.steps_left is not None:
            scroll.steps_left -= 1
            if scroll.steps_left == 0:
                self.voice_scroll = None

    def stop_camera(self):
        if self.camera:
            self.camera_state = "stopping"
            self.pause("Camera closing")
            self.camera.stop()
            self.frame = self.preview_frame = None
            self.hand_status.configure(text="")
            self.render()

    def release_mouse(self):
        try:
            self.mouse.release()
        except OSError:
            pass  # The next tick retries a release that Windows did not accept.

    def pause(self, message):
        self.control = False
        if self.hotkey:
            self.hotkey.close()
            self.hotkey = None
        self.tracker.reset()
        self.release_mouse()
        self.ring.hide()
        self.ring_until = 0.0
        self.show_gesture(message)
        self.sync_controls()

    def show_gesture(self, text):
        self.gesture_label.configure(text=text)
        self.feedback_until = 0.0

    def use_gesture(self, gesture, now):
        if not self.control:
            return
        try:
            if gesture.wheel:
                self.voice_scroll = None
            self.mouse.apply(gesture)
        except OSError:
            self.pause("Windows input interrupted · paused")
            return

        if gesture.show_keyboard:
            self.show_keyboard_from_button()
        if gesture.button in ("left_click", "right_click", "left_up"):
            self.feedback_until = now + 0.42
            self.gesture_label.configure(text=gesture.label)
        elif self.feedback_until <= now or gesture.button == "left_down":
            self.gesture_label.configure(text=gesture.label)

    def tick(self):
        now = monotonic()
        if self.hotkey and self.hotkey.pressed():
            self.pause(f"Paused with {PAUSE_SHORTCUT}")
        if not self.control and self.mouse.held_button is not None:
            self.release_mouse()
        if self.camera:
            self.update_camera(now)
        if self.voice:
            self.update_voice()
            self.update_voice_scroll(now)
        self.update_answers()
        if self.control or now < self.ring_until:
            self.ring.follow()
        else:
            self.ring.hide()
        self.root.after(22, self.tick)

    def update_camera(self, now):
        snapshot = self.camera.snapshot()
        if self.camera_state == "stopping":
            if not self.camera.running():
                self.camera = None
                if self.retry_camera:
                    self.retry_camera = False
                    self.start_camera()
                else:
                    self.camera_state = "off"
                    self.show_gesture("Open your hand and move your palm. Relax your hand to reposition.")
                    self.sync_controls()
                    self.render()
            return
        if snapshot.camera_error and self.camera_state != "error":
            self.camera_state = "error"
            self.frame = self.preview_frame = None
            self.camera_error = snapshot.camera_error
            self.hand_status.configure(text="")
            self.pause("Camera unavailable")
            self.render()
        if self.camera_state == "error":
            if not self.camera.running():
                self.camera = None
                self.sync_controls()
            return

        if self.camera_state == "opening" and snapshot.preview is None and now - self.open_started > 7:
            self.show_gesture("Still waiting for the Windows camera. You can stop and retry.")
        new_preview = snapshot.preview is not None and snapshot.preview is not self.preview_frame
        if new_preview:
            self.preview_frame = snapshot.preview
            if self.camera_state == "opening":
                self.camera_state = "live"
                self.hand_status.configure(text="Loading hand tracking…", fg=MUTED)
                self.show_gesture("Camera is ready. Starting hand tracking…")
                self.sync_controls()

        if snapshot.tracking_error and not self.tracking_error:
            self.tracking_error = snapshot.tracking_error
            self.hand_status.configure(text="Hand tracking unavailable", fg=AMBER)
            self.pause("Camera is live. Select Retry to restart hand tracking.")

        sample = snapshot.tracked
        new_tracking = sample is not None and sample is not self.frame
        if new_tracking:
            self.frame = sample
            if not self.tracking_ready and not self.tracking_error:
                self.tracking_ready = True
                self.enable_control()
            self.hand_status.configure(text="Hand detected" if sample.hand else "Show your whole hand",
                                       fg=TEAL if sample.hand else MUTED)
            if self.control and sample.captured_at >= self.accept_after and now - sample.captured_at <= CAPTURE_TIMEOUT:
                self.use_gesture(self.tracker.update(sample.hand, sample.captured_at, self.speed.get()), now)

        if (new_preview or new_tracking) and now - self.last_rendered >= 1 / 30:
            self.render()

        if self.control and self.frame and now - self.frame.captured_at > CAPTURE_TIMEOUT:
            if self.tracker.last_seen is not None:
                self.use_gesture(self.tracker.reset("Waiting for the camera"), now)
            if now - self.frame.captured_at > 1.2:
                self.pause("Camera feed interrupted · paused")

    def render(self):
        canvas = self.preview
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if min(width, height) < 10 or self.root.state() == "iconic":
            return
        self.last_rendered = monotonic()
        canvas.delete("all")
        if self.preview_frame is None:
            self.preview_image = None
            title, hint = {
                "off": ("Camera is off", "Select Start hands to use hand control."),
                "opening": ("Opening webcam", "Waiting for a camera frame…"),
                "stopping": ("Closing camera", ""),
                "error": ("Webcam unavailable", self.camera_error),
            }.get(self.camera_state, ("Waiting for preview", ""))
            canvas.create_text(width / 2, height / 2 - 13, text=title, fill=TEXT, font=(FONT, 15, "bold"))
            canvas.create_text(width / 2, height / 2 + 22, text=hint, fill=MUTED, font=(FONT, 10),
                               width=width - 28, justify="center")
            return

        image = Image.fromarray(self.preview_frame.rgb)
        scale = min(width / image.width, height / image.height)
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                             Image.Resampling.BILINEAR)
        self.preview_image = ImageTk.PhotoImage(image)
        x0, y0 = (width - image.width) / 2, (height - image.height) / 2
        canvas.create_image(x0, y0, image=self.preview_image, anchor="nw")
        if self.frame and self.frame.hand and 0 <= self.preview_frame.captured_at - self.frame.captured_at <= 0.16:
            points = [(x0 + x * image.width, y0 + y * image.height) for x, y, _z in self.frame.landmarks]
            for start, end in CONNECTIONS:
                canvas.create_line(*points[start], *points[end], fill=TEAL, width=2)
            px, py = points[8]
            canvas.create_oval(px - 3, py - 3, px + 3, py + 3, fill=TEAL, outline=SCREEN)

    def close(self):
        if self.voice:
            self.voice.stop()
        if self.hotkey:
            self.hotkey.close()
        self.ring.close()
        self.release_mouse()
        if self.camera:
            self.camera.stop()
            self.camera.join(timeout=0.35)
        if self.mouse.held_button is not None:
            self.release_mouse()
        self.root.destroy()


def camera_check(destination):
    camera = Camera()
    report = {"camera": False, "tracking": False}
    try:
        started = monotonic()
        while monotonic() - started < 22:
            snapshot = camera.snapshot()
            if snapshot.preview is not None and not report["camera"]:
                height, width = snapshot.preview.rgb.shape[:2]
                report.update(camera=True, resolution=[width, height], preview_seconds=round(monotonic() - started, 2))
            if snapshot.camera_error or snapshot.tracking_error:
                report["error"] = snapshot.camera_error or snapshot.tracking_error
                break
            if snapshot.tracked is not None:
                report.update(tracking=True, tracking_seconds=round(monotonic() - started, 2))
                break
            sleep(0.04)
        else:
            report["error"] = "Timed out waiting for camera and hand tracking."
    finally:
        camera.stop()
        camera.join(timeout=1.5)
    Path(destination).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["camera"] and report["tracking"] else 1


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    try:
        PalmCadence(root)
    except (OSError, tk.TclError) as error:
        root.withdraw()
        messagebox.showerror("PalmCadence could not start", str(error), parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--camera-check":
        raise SystemExit(camera_check(sys.argv[2]))
    main()
