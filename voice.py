import os
import re
import subprocess
import winreg
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue, SimpleQueue
from threading import Event, Thread
from urllib.parse import urlencode

from chrome_profiles import ChromeProfile
from windows_input import desktop_windows, foreground_window, request_window_action


SPEECH_HELPER = Path(__file__).resolve().parent / "assets" / "PalmCadenceSpeech.exe"
SYSTEM = Path(os.environ.get("WINDIR", r"C:\Windows"))
SCROLL_ACTIONS = {"scroll_up", "scroll_down", "keep_scrolling_up", "keep_scrolling_down"}
INPUT_ACTIONS = {"close", "close_window", "minimize_window", "click", "double_click", "right_click"} | SCROLL_ACTIONS
CURSOR_MOVES = {"left": (-90, 0), "right": (90, 0), "up": (0, -90), "down": (0, 90)}
JARVIS_PREFIX = re.compile(
    r"^(?:(?:hey|hi|hello|okay|ok)[,\s]+)?(?:jar\s?vi(?:s|'s|z|ce)?|javis|jervis|jarvish)\b[,.!?;:\s]*",
    re.IGNORECASE,
)
SEARCH_PREFIX = re.compile(r"^(?:search google for|google search for|search for)\s+", re.IGNORECASE)
REQUEST_PREFIX = re.compile(
    r"^(?:(?:please|actually|(?:all right|alright|okay|ok)(?=,)|(?:can|could|would|will) you|"
    r"(?:i want|i need|i'd like) you to)\b[,\s]+)+", re.IGNORECASE,
)
GOOGLE_REQUEST = re.compile(
    r"^(?:search(?: (?:on |in )?(?:the )?google)?(?: for me)?(?: for)?|(?:do a )?google(?: search)?(?: for)?|look up)"
    r"\s+(.+?)(?:\s+(?:on|in|using) google(?: for me)?)?$",
    re.IGNORECASE,
)
WEATHER_REQUEST = re.compile(
    r"^(?:(?:what(?:'s| is)|tell me|give me|check|how is|how's)(?: about)? (?:the )?)?"
    r"(?:(?:current|today's) )?(?:weather(?: forecast| update| report)?|forecast|temperature)"
    r"(?: (?:today|right now|like))?(?: (?:in|for|at) (.+))?$",
    re.IGNORECASE,
)
NEWS_REQUEST = re.compile(
    r"^(?:what(?: is| s)(?: happening)?(?: in)? |(?:read|tell|show|give|get)(?: me)? |"
    r"what are |what s happening in )?(?:the )?(?:latest |top |current |today s )?"
    r"(?:(india|world) )?(?:news(?: headlines| update)?|headlines)(?: today)?$",
)
FACT_REQUEST = re.compile(r"^(?:what(?:'s| is)|who(?:'s| is)|tell me about)\s+(.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Application:
    name: str
    target: str
    app_id: bool = False
    executables: tuple[str, ...] = ()

    def open(self):
        if self.app_id:
            subprocess.Popen([str(SYSTEM / "explorer.exe"), rf"shell:AppsFolder\{self.target}"])
        else:
            os.startfile(self.target)

    def matches(self, window):
        if self.name == "File Explorer":
            return window.window_class in ("CabinetWClass", "ExploreWClass")
        name = phrase(self.name)
        title = phrase(window.title)
        if self.executables:
            return window.executable in self.executables or (window.window_class == "ApplicationFrameWindow" and title == name)
        if title == name:
            return True
        return any(phrase(window.title.rsplit(separator, 1)[-1]) == name
                   for separator in (" - ", " – ", " — ") if separator in window.title)

    def close(self):
        active = foreground_window()
        window = active if active and self.matches(active) else next(
            (candidate for candidate in desktop_windows() if self.matches(candidate)), None)
        if window is None:
            raise OSError(f"No open {self.name} window found.")
        request_window_action(window, "close")


@dataclass(frozen=True)
class Command:
    action: str
    app: Application | None = None
    motion: tuple[int, int] | None = None
    query: str = ""
    profile: ChromeProfile | None = None
    profile_numbers: tuple[int, ...] = ()


def speech_threshold(command, choosing_profile=False):
    if choosing_profile and command and command.profile:
        return 0.40
    if command and (command.action in INPUT_ACTIONS - SCROLL_ACTIONS or command.motion or command.profile):
        return 0.52
    if not command or command.action in ("search_google", "weather", "lookup", "unknown_app", "unknown_profile"):
        return 0.36
    return 0.29


def phrase(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def command_text(text):
    return JARVIS_PREFIX.sub("", JARVIS_PREFIX.sub("", text.strip(), count=1), count=1).strip()


def search_query(text):
    text = command_text(text)
    prefix = SEARCH_PREFIX.match(text)
    return text[prefix.end():].strip()[:240] if prefix else ""


def interpret_spoken(text, commands, choosing_profile=False):
    spoken = text.strip().replace("’", "'")
    addressed = JARVIS_PREFIX.match(spoken)
    request = REQUEST_PREFIX.sub("", command_text(spoken)).rstrip(" .!?").strip()
    request = re.sub(r",?\s+(?:please|thanks|thank you)$", "", request, flags=re.IGNORECASE)
    words = phrase(request)
    if not words:
        return Command("wake") if addressed else None
    if addressed and words in {"hi", "hello", "hey there", "good morning", "good evening"}:
        return Command("conversation_reply", query="Hi. What can I do for you?")
    if addressed and words in {"thanks", "thank you", "thanks for that"}:
        return Command("conversation_reply", query="You’re welcome.")

    words = re.sub(r"\bkey board\b", "keyboard", words)
    words = re.sub(r"^(open|close|launch|start|show|hide|bring up|pull up) (?:up |me )?(?:(?:the|my) )?", r"\1 ", words)
    words = re.sub(r"^(?:launch|bring up|pull up) ", "open ", words)
    words = re.sub(r"^open (?:google )?chrome (?:with|using) (?:the |my )?profile ", "open chrome profile ", words)
    request_aliases = {
        "keyboard": "show keyboard", "on screen keyboard": "show keyboard",
        "show on screen keyboard": "show keyboard", "open on screen keyboard": "show keyboard",
        "hide on screen keyboard": "hide keyboard", "close on screen keyboard": "hide keyboard",
        "calculator": "open calculator", "calc": "open calculator", "open calc": "open calculator",
        "open a calculator": "open calculator", "open up calculator": "open calculator",
        "keyboard on screen": "show keyboard", "show keyboard on screen": "show keyboard",
        "put the keyboard on screen": "show keyboard", "put the keyboard on the screen": "show keyboard",
        "google": "search google", "search on google": "search google", "look up": "search google",
        "do a google search": "search google", "what s the time": "what time is it",
        "open google chrome": "open chrome", "start calculator": "open calculator",
        "close the current window": "close window", "go down": "scroll down", "go up": "scroll up",
        "stop talking": "stop listening", "are you there": "are you listening",
    }
    words = request_aliases.get(words, words)
    command = commands.get(words) or commands.get(request.casefold())
    if command:
        return command
    if news := NEWS_REQUEST.fullmatch(words):
        return Command("headlines", query=news[1] or "")
    if words in {"open source", "open the source", "show source", "show the source", "open the article"}:
        return Command("open_answer_source")
    if words in {"cancel", "cancel that", "no cancel", "never mind", "nevermind", "forget it"} or (
            choosing_profile and words == "no"):
        return Command("cancel")
    if choosing_profile:
        if words in {"what are my options", "what are the options", "what are my choices", "what can i choose",
                     "which profiles are there", "what profiles do i have", "which ones do i have",
                     "which chrome profiles can i use", "show me my profiles",
                     "list the profiles", "list profiles", "read the list", "tell me the options", "what are they"}:
            return Command("chrome_profile_options")
        if words in {"say that again", "can you repeat that", "repeat that", "what was the question"}:
            return Command("repeat_chrome_prompt")
        if words in {"hold on", "hang on", "one moment", "give me a second", "give me a moment", "just a second"}:
            return Command("wait_for_chrome_profile")
        selection = chrome_choice(words, commands)
        if selection:
            return selection
    if words.startswith("open ") and (site := words.removeprefix("open ")) in PUBLIC_SITES:
        return Command("open_site", query=site)
    if weather := WEATHER_REQUEST.fullmatch(request):
        city = (weather[1] or "").strip()
        city = re.sub(r"\s+(?:today|right now|currently)$", "", city, flags=re.IGNORECASE)
        return Command("weather", query=city)
    if words.startswith("weather ") and len(words.split()) <= 5:
        city = re.sub(r"^weather\s+", "", request, flags=re.IGNORECASE)
        return Command("weather", query=city)
    if search := GOOGLE_REQUEST.fullmatch(request):
        return Command("search_google", query=search[1].strip()[:240])
    if fact := FACT_REQUEST.fullmatch(request):
        return Command("lookup", query=fact[1].strip()[:120])
    if words.startswith(("open chrome profile ", "open chrome as ", "open profile ")):
        return Command("unknown_profile")
    if words.startswith(("open ", "close ", "start ")):
        verb, _, target = words.partition(" ")
        if verb == "start" and (command := commands.get(f"open {target}")):
            return command
        return Command("unknown_app", query=target)
    return None


PUBLIC_SITES = {
    "google": ("Google", "https://www.google.com/"),
    "youtube": ("YouTube", "https://www.youtube.com/"),
    "gmail": ("Gmail", "https://mail.google.com/"),
    "google maps": ("Google Maps", "https://maps.google.com/"),
}


def open_chrome(profile, url="chrome://newtab/"):
    path = registered_browser("chrome.exe")
    if not path:
        raise OSError("Chrome’s executable was not found.")
    subprocess.Popen([path, f"--profile-directory={profile.directory}", "--new-window", url])


def search_google(query, profile=None):
    url = "https://www.google.com/search?" + urlencode({"q": query})
    open_web_page(url, profile)


def open_web_page(url, profile=None):
    if profile:
        open_chrome(profile, url)
    else:
        os.startfile(url)


def registered_browser(executable):
    key_name = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{executable}"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, key_name) as key:
                path = Path(os.path.expandvars(winreg.QueryValue(key, None)).strip('"'))
            if path.is_absolute() and path.is_file():
                return str(path)
        except OSError:
            continue
    return None


def app_commands(apps):
    return {f"{action} {alias}": Command(action, app)
            for alias, app in apps.items() for action in ("open", "close")}


def chrome_choice(words, commands):
    words = re.sub(r"^(?:i d like|i want) (?:to )?", "", words)
    words = re.sub(r"^(?:(?:no|yes|let s|i ll) )?(?:go with|go for|stick with|use|choose|select|pick|open) ", "", words)
    words = re.sub(r"^(?:the |my )?(?:chrome )?(?:profile |option |account )?", "", words)
    for alias in (words, re.sub(r" (?:profile|account|one)$", "", words)):
        choice = commands.get(f"open profile {alias}")
        if choice and (choice.profile or choice.profile_numbers):
            return choice
    return None


def chrome_commands(profiles):
    profiles = tuple(profiles)
    number_words = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                    "fifteen sixteen seventeen eighteen nineteen").split()
    tens = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
    ordinals = ("", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
                "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth",
                "seventeenth", "eighteenth", "nineteenth", "twentieth")

    def names(profile):
        domain = profile.account.partition("@")[2].partition(".")[0]
        qualifiers = re.findall(r"\(([^)]+)\)", profile.name)
        return {phrase(name) for name in (profile.name, profile.label, f"{profile.name} {domain}", *qualifiers)} - {""}

    profiles_by_alias, numbered = {}, {}
    for index, profile in enumerate(profiles, start=1):
        spoken = number_words[index] if index < 20 else (
            " ".join(part for part in (tens[index // 10], number_words[index % 10] if index % 10 else "") if part)
            if index < 100 else str(index))
        selection = Command("open_chrome_profile", profile=profile)
        numbers = {str(index), spoken, f"number {index}", f"number {spoken}"}
        if index < len(ordinals):
            numbers.add(ordinals[index])
        numbered.update(dict.fromkeys(numbers, selection))
        for alias in names(profile):
            profiles_by_alias.setdefault(alias, []).append(index)
    named = {
        alias: Command("open_chrome_profile", profile=profiles[indices[0] - 1]) if len(indices) == 1
        else Command("ambiguous_chrome_profile", profile_numbers=tuple(indices))
        for alias, indices in profiles_by_alias.items()
    }
    return {f"{prefix}{alias}": command
            for alias, command in (named | numbered).items()
            for prefix in ("open chrome profile ", "open chrome as ", "open profile ")}


def core_commands(profiles=()):
    apps = {
        "file explorer": Application("File Explorer", str(SYSTEM / "explorer.exe")),
        "settings": Application("Settings", "ms-settings:", executables=("systemsettings.exe",)),
    }
    for alias, name, exe, known_id in (("chrome", "Google Chrome", "chrome.exe", "Chrome"),
                                       ("edge", "Microsoft Edge", "msedge.exe", "MSEdge")):
        path = registered_browser(exe)
        apps[alias] = apps[phrase(name)] = Application(name, path or known_id, not bool(path), (exe,))

    for name, launcher, executable in (("Calculator", "calc.exe", "calculatorapp.exe"),
                                       ("Notepad", "notepad.exe", "notepad.exe"),
                                       ("Paint", "mspaint.exe", "mspaint.exe")):
        path = SYSTEM / "System32" / launcher
        if path.is_file():
            apps[phrase(name)] = Application(name, str(path), executables=(launcher, executable))

    commands = app_commands(apps)
    for words, action in (
        ("open palm cadence", "show"), ("show palm cadence", "show"),
        ("open palmcadence", "show"), ("show palmcadence", "show"), ("find cursor", "find"),
        ("pause hand control", "pause"), ("start hand control", "start"), ("stop listening", "stop"),
        ("close this window", "close_window"), ("close window", "close_window"),
        ("minimize this window", "minimize_window"), ("minimize window", "minimize_window"),
        ("click", "click"), ("left click", "click"), ("double click", "double_click"),
        ("right click", "right_click"), ("scroll up", "scroll_up"), ("scroll down", "scroll_down"),
        ("keep scrolling up", "keep_scrolling_up"), ("keep scrolling down", "keep_scrolling_down"),
        ("stop scrolling", "stop_scrolling"), ("stop scroll", "stop_scrolling"),
        ("what time is it", "tell_time"), ("tell me the time", "tell_time"),
        ("what is the date", "tell_date"), ("what's the date", "tell_date"), ("what day is it", "tell_date"),
        ("are you listening", "listening_reply"), ("what can you do", "voice_help"),
        ("search google", "search_help"), ("google search", "search_help"),
        ("jarvis", "wake"), ("hey jarvis", "wake"),
        ("show keyboard", "show_keyboard"), ("open keyboard", "show_keyboard"),
        ("hide keyboard", "hide_keyboard"), ("close keyboard", "hide_keyboard"),
    ):
        commands[words] = Command(action)
    for direction, motion in CURSOR_MOVES.items():
        commands[f"move cursor {direction}"] = Command("move_cursor", motion=motion)
    commands.update(chrome_commands(profiles))
    return commands


def installed_commands():
    try:
        result = subprocess.run([str(SPEECH_HELPER), "--catalog"], capture_output=True, encoding="utf-8-sig",
                                errors="replace", timeout=15,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    except (OSError, subprocess.SubprocessError):
        return {}
    apps = {}
    for line in result.stdout.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3 or parts[0] != "app":
            continue
        name, app_id = parts[1:]
        spoken = phrase(name)
        if spoken and len(spoken) <= 60 and app_id and not spoken.startswith(("uninstall ", "repair ", "remove ", "reset ")):
            apps.setdefault(spoken, Application(name, app_id, app_id=True))
    return app_commands(apps)


class VoiceControl:
    def __init__(self, audio_file=None, profiles=()):
        self.audio_file = audio_file
        self.events = SimpleQueue()
        self.outgoing = Queue()
        self.stopping = Event()
        self.commands = core_commands(profiles)
        self.process = None
        self.thread = Thread(target=self.run, name="PalmCadence voice", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.process is not None:
            try:
                self.process.terminate()
            except OSError:
                pass

    def speak(self, text):
        clean = " ".join(text.split())[:230]
        if clean and not self.stopping.is_set():
            self.outgoing.put("say " + clean + "\n")

    def extend_catalog(self):
        additional = {words: command for words, command in installed_commands().items() if words not in self.commands}
        if not additional or self.stopping.is_set():
            return
        self.commands = self.commands | additional
        self.outgoing.put("extend\n" + "\n".join(sorted(additional)) + "\n\n")

    def send_to_listener(self, child):
        try:
            while not self.stopping.is_set():
                try:
                    message = self.outgoing.get(timeout=0.2)
                except Empty:
                    continue
                if message is None:
                    return
                child.stdin.write(message)
                child.stdin.flush()
        except (OSError, ValueError):
            pass

    def run(self):
        arguments = [str(SPEECH_HELPER)]
        if self.audio_file:
            arguments.extend(("--wave", str(self.audio_file)))
        try:
            with subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW) as child:
                self.process = child
                if self.stopping.is_set():
                    child.terminate()
                    return
                try:
                    child.stdin.write("\n".join(sorted(self.commands)) + "\n\n")
                    child.stdin.flush()
                    if not self.audio_file:
                        Thread(target=self.send_to_listener, args=(child,), name="PalmCadence speaking", daemon=True).start()
                    for line in child.stdout:
                        if self.stopping.is_set():
                            return
                        kind, _, payload = line.strip().partition("\t")
                        if kind == "ready":
                            self.events.put(("ready", None))
                            if not self.audio_file:
                                Thread(target=self.extend_catalog, name="PalmCadence app catalog", daemon=True).start()
                        elif kind == "error":
                            self.events.put(("error", payload))
                            return
                        elif kind == "done":
                            self.events.put(("done", None))
                            return
                        elif kind == "level" and payload.isdecimal():
                            self.events.put(("level", int(payload)))
                        elif kind == "rejected":
                            self.events.put(("rejected", None))
                        elif kind in ("speaking", "resumed"):
                            self.events.put((kind, None))
                        elif kind == "search":
                            score, _, text = payload.partition(" ")
                            query = search_query(text)
                            if query and float(score) >= 0.50:
                                self.events.put(("command", (text, Command("search_google", query=query))))
                            elif text:
                                self.events.put(("unclear", text))
                        elif kind == "heard":
                            score, _, text = payload.partition(" ")
                            spoken = command_text(text)
                            words = phrase(spoken).removesuffix(" please")
                            exact = spoken.casefold().replace("’", "'").removesuffix(" please")
                            command = self.commands.get(exact) or self.commands.get(words)
                            if command and (command.motion or command.action in INPUT_ACTIONS):
                                threshold = 0.70
                            else:
                                threshold = 0.60 if command and command.profile else 0.52
                            if command and float(score) >= threshold:
                                self.events.put(("command", (text, command)))
                            elif words:
                                self.events.put(("unclear", text))
                    if not self.stopping.is_set():
                        self.events.put(("error", "The microphone listener closed."))
                finally:
                    self.outgoing.put(None)
                    if child.poll() is None:
                        child.terminate()
        except (OSError, ValueError) as error:
            if not self.stopping.is_set():
                self.events.put(("error", str(error)))
