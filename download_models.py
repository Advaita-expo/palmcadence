"""Download and verify the model files used by PalmCadence."""

import hashlib
import http.client
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Model:
    filename: str
    size: int
    sha256: str
    urls: tuple[str, ...]


HAND_OBJECT = "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
WHISPER_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin"
MODELS = (
    Model(
        "hand_landmarker.task",
        7_819_105,
        "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
        (
            f"https://storage.googleapis.com/mediapipe-models/{HAND_OBJECT}",
            f"https://mediapipe-models.storage.googleapis.com/{HAND_OBJECT}",
            "https://www.googleapis.com/download/storage/v1/b/mediapipe-models/o/"
            "hand_landmarker%2Fhand_landmarker%2Ffloat16%2F1%2Fhand_landmarker.task?alt=media",
        ),
    ),
    Model(
        "ggml-small.en-q5_1.bin",
        190_098_681,
        "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30",
        (WHISPER_URL, f"{WHISPER_URL}?download=true"),
    ),
)


def matches_model(path, model):
    if not path.is_file() or path.stat().st_size != model.size:
        return False
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == model.sha256


def download(url, path, model):
    request = Request(url, headers={"User-Agent": "PalmCadence model setup"})
    next_report = 32 * 1024 * 1024
    received = 0
    with urlopen(request, timeout=18) as response, path.open("wb") as file:
        if urlsplit(response.geturl()).scheme != "https":
            raise OSError("The server redirected to an unsecured connection.")
        while received < model.size:
            block = response.read(min(1024 * 1024, model.size - received))
            if not block:
                break
            file.write(block)
            received += len(block)
            if received >= next_report:
                print(f"  {received * 100 // model.size}% downloaded", flush=True)
                next_report += 32 * 1024 * 1024


def prepare_model(assets, model):
    destination = assets / model.filename
    if matches_model(destination, model):
        return

    with NamedTemporaryFile(dir=assets, prefix=f"{model.filename}.", suffix=".download", delete=False) as file:
        temporary = Path(file.name)
    try:
        for attempt, url in enumerate(model.urls, 1):
            host = urlsplit(url).hostname
            print(f"Downloading {model.filename} from {host} ({attempt}/{len(model.urls)})...", flush=True)
            cause = "The file was incomplete or did not match the expected checksum."
            try:
                download(url, temporary, model)
            except (OSError, http.client.HTTPException) as error:
                cause = str(error)
            if matches_model(temporary, model):
                temporary.replace(destination)
                print(f"Verified {model.filename}.", flush=True)
                return
            print(f"  {cause}", file=sys.stderr, flush=True)
        raise OSError(f"Could not download a verified copy of {model.filename}.")
    finally:
        temporary.unlink(missing_ok=True)


def main():
    assets = Path(__file__).resolve().parent / "assets"
    assets.mkdir(exist_ok=True)
    try:
        for model in MODELS:
            prepare_model(assets, model)
    except OSError as error:
        print(f"PalmCadence setup: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
