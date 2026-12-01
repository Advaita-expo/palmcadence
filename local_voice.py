import os
import subprocess
from collections import deque
from contextlib import closing
from math import ceil, isfinite
from pathlib import Path
from queue import Empty, Full, Queue, SimpleQueue
from threading import Event, Thread
from time import monotonic

import numpy as np
import webrtcvad

from voice import SPEECH_HELPER, core_commands, installed_commands, interpret_spoken, speech_threshold


MODEL_PATH = Path(__file__).resolve().parent / "assets" / "ggml-small.en-q5_1.bin"
SAMPLE_RATE = 16000
FRAME_SECONDS = 0.030
FRAME_SAMPLES = round(SAMPLE_RATE * FRAME_SECONDS)


class Utterances:
    def __init__(self):
        self.vad = webrtcvad.Vad(1)
        self.reset()

    def reset(self):
        self.lead = deque(maxlen=12)
        self.activity = deque(maxlen=5)
        self.frames = []
        self.voiced = 0
        self.silence = 0

    def feed(self, frame):
        pcm = (np.clip(frame * 2, -1, 1) * 32767).astype("<i2").tobytes()
        detected = self.vad.is_speech(pcm, SAMPLE_RATE)
        voiced = detected and np.max(np.abs(frame)) > 0.003
        if not self.frames:
            self.lead.append(frame)
            self.activity.append(voiced)
            if sum(self.activity) >= 2:
                self.frames = list(self.lead)
                self.voiced = sum(self.activity)
            return None
        self.frames.append(frame)
        self.voiced += voiced
        self.silence = 0 if voiced else self.silence + 1
        if self.silence < 24 and len(self.frames) < 267:
            return None
        trim = max(0, self.silence - 8)
        recorded = self.frames[:-trim] if trim else self.frames
        enough_speech = self.voiced >= 5
        self.reset()
        return np.concatenate(recorded) if enough_speech else None


def microphone_choices():
    import sounddevice as sd

    devices = sd.query_devices()
    host_apis = sd.query_hostapis()
    return [(index, f'{device["name"]} · {host_apis[device["hostapi"]]["name"]}')
            for index, device in enumerate(devices) if device["max_input_channels"] > 0]


def microphone_candidates(sd, selected):
    if selected >= 0:
        return [selected]
    wasapi = next((api["default_input_device"] for api in sd.query_hostapis()
                   if "WASAPI" in api["name"] and api["default_input_device"] >= 0), None)
    available = (wasapi, sd.default.device[0])
    return list(dict.fromkeys(index for index in available if index is not None and index >= 0))


def load_model():
    from pywhispercpp.model import Model

    if not MODEL_PATH.is_file():
        raise OSError("The Jarvis speech model is missing. Reinstall PalmCadence.")
    return Model(str(MODEL_PATH), context_params={"use_gpu": False},
                 n_threads=min(6, max(2, (os.cpu_count() or 4) // 2)), language="en", no_context=True,
                 single_segment=True, temperature_inc=0.0, print_progress=False, print_realtime=False,
                 print_timestamps=False,
                 initial_prompt="Jarvis, PalmCadence, Google Chrome.")


def transcribe(model, audio, abort=None, retry=False):
    audio = audio - np.mean(audio)
    level = np.percentile(np.abs(audio), 98)
    if 0 < level < 0.24:
        audio = np.clip(audio * min(8, 0.24 / level), -1, 1).astype(np.float32)
    audio_context = max(288 if retry else 128, ceil(len(audio) / 320) + (82 if retry else 40))
    segments = model.transcribe(audio, abort_callback=abort, extract_probability=True, audio_ctx=audio_context,
                                initial_prompt="" if retry else "Jarvis, PalmCadence, Google Chrome.")
    transcript = " ".join(segment.text.strip() for segment in segments).strip()
    score = min((s.probability for s in segments if s.probability is not None and isfinite(s.probability)), default=0)
    return transcript, score


def recognize(model, audio, commands, abort, choosing_profile=False):
    text, score = transcribe(model, audio, abort)
    command = interpret_spoken(text, commands, choosing_profile)
    if abort() or not text or (not command and score >= 0.72) or (command and score >= speech_threshold(command, choosing_profile)
                               and command.action not in ("unknown_app", "unknown_profile")):
        return text, score
    attempt, confidence = transcribe(model, audio, abort, retry=True)
    alternative = interpret_spoken(attempt, commands, choosing_profile)
    if not alternative or alternative.action in ("unknown_app", "unknown_profile"):
        return text, score
    minimum = speech_threshold(alternative, choosing_profile)
    if confidence >= minimum and (alternative == command or
                                  (not alternative.profile and minimum < 0.52 and confidence >= 0.36)):
        return attempt, confidence
    return text, score


class LocalVoiceControl:
    def __init__(self, profiles=(), microphone=-1):
        self.events = SimpleQueue()
        self.audio = Queue(maxsize=128)
        self.utterances = Queue(maxsize=1)
        self.replies = SimpleQueue()
        self.stopping = Event()
        self.speaking = Event()
        self.choosing_chrome_profile = Event()
        self.generation = 0
        self.process = None
        self.commands = core_commands(profiles)
        self.microphone = microphone
        Thread(target=self.run, name="PalmCadence microphone", daemon=True).start()
        Thread(target=self.extend_catalog, name="PalmCadence app catalog", daemon=True).start()
        Thread(target=self.run_speaker, name="PalmCadence replies", daemon=True).start()

    def extend_catalog(self):
        additional = installed_commands()
        if not self.stopping.is_set():
            self.commands = additional | self.commands

    def stop(self):
        self.stopping.set()
        self.replies.put(None)
        child = self.process
        if child is not None and child.poll() is None:
            try:
                child.terminate()
            except OSError:
                pass

    def speak(self, text):
        clean = " ".join(text.split())[:560]
        if clean and not self.stopping.is_set():
            self.generation += 1
            self.speaking.set()
            self.replies.put(clean)

    def capture(self, data, frames, timing, status):
        if self.speaking.is_set() or self.stopping.is_set():
            return
        try:
            self.audio.put_nowait((self.generation, data[:, 0].copy()))
        except Full:
            pass

    def run(self):
        try:
            import sounddevice as sd

            model = load_model()
        except Exception as error:
            if not self.stopping.is_set():
                self.events.put(("error", f"Couldn’t load voice recognition. {error}"))
            return
        if self.stopping.is_set():
            return
        try:
            stream = self.open_microphone(sd)
            with closing(stream):
                self.events.put(("ready", sd.query_devices(stream.device)["name"]))
                Thread(target=self.decode, args=(model,), name="PalmCadence recognition", daemon=True).start()
                self.listen(round(stream.samplerate * FRAME_SECONDS))
        except Exception as error:
            if not self.stopping.is_set():
                self.events.put(("error", f"Couldn’t use the microphone. {error}"))

    def open_microphone(self, sd):
        error = None
        for device in microphone_candidates(sd, self.microphone):
            stream = None
            try:
                rate = float(sd.query_devices(device, "input")["default_samplerate"])
                stream = sd.InputStream(device=device, samplerate=rate, channels=1, dtype="float32",
                                        blocksize=round(rate * FRAME_SECONDS), callback=self.capture)
                stream.start()
                return stream
            except (sd.PortAudioError, ValueError) as problem:
                if stream is not None:
                    stream.close()
                error = problem
        raise OSError("Choose an available input in Settings → Microphone.") from error

    def listen(self, block_size):
        cutter = Utterances()
        generation = self.generation
        last_level = 0.0
        source_positions = np.arange(block_size)
        target_positions = np.arange(FRAME_SAMPLES) * block_size / FRAME_SAMPLES
        while not self.stopping.is_set():
            try:
                captured_generation, samples = self.audio.get(timeout=0.1)
            except Empty:
                continue
            if captured_generation != self.generation or self.speaking.is_set():
                continue
            if captured_generation != generation:
                cutter.reset()
                generation = captured_generation
            if len(samples) != block_size:
                continue
            now = monotonic()
            if now - last_level >= 0.09:
                rms = float(np.sqrt(np.mean(samples ** 2)))
                db = 20 * np.log10(max(rms, 0.00001))
                self.events.put(("level", max(0, min(100, (db + 57) * 2.2))))
                last_level = now
            frame = np.interp(target_positions, source_positions, samples).astype(np.float32)
            utterance = cutter.feed(frame)
            if utterance is not None:
                try:
                    self.utterances.put_nowait((generation, now, utterance))
                except Full:
                    pass

    def decode(self, model):
        while not self.stopping.is_set():
            try:
                generation, recorded, audio = self.utterances.get(timeout=0.15)
            except Empty:
                continue
            if generation != self.generation or monotonic() - recorded > 3:
                continue
            self.events.put(("processing", None))
            try:
                text, score = recognize(model, audio, self.commands,
                                        lambda: self.stopping.is_set() or self.generation != generation,
                                        choosing_profile=self.choosing_chrome_profile.is_set())
            except Exception as error:
                if not self.stopping.is_set() and self.generation == generation:
                    self.events.put(("error", f"Speech recognition stopped. {error}"))
                return
            if self.stopping.is_set() or generation != self.generation:
                continue
            self.events.put(("transcript", (text, score)))

    def run_speaker(self):
        child = None
        while (reply := self.replies.get()) is not None:
            if self.stopping.is_set():
                break
            self.speaking.set()
            self.events.put(("speaking", None))
            try:
                if child is None or child.poll() is not None:
                    child = subprocess.Popen([str(SPEECH_HELPER), "--speak-only"], stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, encoding="utf-8", errors="replace",
                                             creationflags=subprocess.CREATE_NO_WINDOW)
                    self.process = child
                    if self.stopping.is_set():
                        child.terminate()
                        break
                child.stdin.write(reply + "\n")
                child.stdin.flush()
                result = child.stdout.readline()
                if not result.startswith("said\t"):
                    raise OSError(result.partition("\t")[2].strip() or "The Windows voice closed.")
            except OSError as error:
                if not self.stopping.is_set():
                    self.events.put(("speech_error", str(error)))
            finally:
                self.stopping.wait(0.16)
                if self.replies.empty():
                    self.speaking.clear()
                    if not self.stopping.is_set():
                        self.events.put(("resumed", None))
