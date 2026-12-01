import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


LOCAL_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
CHROME_DATA = LOCAL_DATA / "Google" / "Chrome" / "User Data"
PREFERENCES = LOCAL_DATA / "PalmCadence" / "preferences.json"
PROFILE_DIRECTORY = re.compile(r"[\w][\w .-]{0,79}\Z")


@dataclass(frozen=True)
class ChromeProfile:
    directory: str
    name: str
    account: str
    label: str


def load_profiles(data_directory=CHROME_DATA):
    try:
        state = json.loads((data_directory / "Local State").read_text(encoding="utf-8"))
        cache = state["profile"]["info_cache"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    if not isinstance(cache, dict):
        return []

    entries = []
    for directory, item in cache.items():
        if (not PROFILE_DIRECTORY.fullmatch(directory) or directory in ("Guest Profile", "System Profile")
                or not isinstance(item, dict) or item.get("is_omitted") or not (data_directory / directory).is_dir()):
            continue
        name = str(item.get("name") or item.get("gaia_name") or directory).strip()
        account = str(item.get("user_name") or "").strip()
        enterprise = str(item.get("enterprise_label") or "").strip()
        if enterprise and enterprise.casefold() not in name.casefold():
            name += " (" + enterprise + ")"
        entries.append((directory, name or directory, account))

    counts = Counter(name.casefold() for _, name, _ in entries)
    profiles = [
        ChromeProfile(directory, name, account, f"{name} ({account or directory})" if counts[name.casefold()] > 1 else name)
        for directory, name, account in entries
    ]
    return sorted(profiles, key=lambda profile: (profile.name.casefold(), profile.account.casefold(), profile.directory))


def saved_profile(path=PREFERENCES):
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("chrome_profile", "")
        return value if isinstance(value, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


def save_profile(directory, path=PREFERENCES):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"chrome_profile": directory}, indent=2), encoding="utf-8")
    temporary.replace(path)
