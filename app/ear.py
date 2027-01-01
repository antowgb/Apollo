"""The microphone and the transcription, shared by the wake listener and dictation: the engine loads only once."""
import json
import os
import queue
import select
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

import agents
import reflex

PYTHON = Path.home() / ".local/share/apollo-voice/venv/bin/python"
WORKER = Path(__file__).with_name("voice_stt.py")
MIC = ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw"]
CHUNK = 1600   # 100 ms at 16 kHz
PATIENCE = 60  # seconds, model loading included, before the engine is declared stuck
IDLE = 600     # wake listener off: the engine is freed after ten minutes without dictation


class Engine:
    def __init__(self, keep=lambda: False):
        self.keep = keep  # true: stay loaded
        self.lock = threading.Lock()
        self.process = self.timer = None

    def start(self):
        if self.process and self.process.poll() is None:
            return
        if not PYTHON.exists():
            raise RuntimeError("Transcription is not installed (see the README)")
        words = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "apollo-mots.txt"
        words.write_text("\n".join(["Apollo", "Antigravity", "terminé", "annule", "pull", "Claude", *agents.projects()]) + "\n")
        self.process = subprocess.Popen([str(PYTHON), str(WORKER), str(words)], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    def text(self, frames):
        handle, path = tempfile.mkstemp(suffix=".wav", dir=os.environ.get("XDG_RUNTIME_DIR"))
        os.close(handle)
        try:
            with wave.open(path, "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(16000)
                f.writeframes(b"".join(frames))
            with self.lock:
                self.start()
                self.later()
                self.process.stdin.write(path + "\n")
                self.process.stdin.flush()
                if not select.select([self.process.stdout], [], [], PATIENCE)[0]:
                    self.process.kill()
                    self.process = None
                    raise RuntimeError("Transcription stopped responding")
                answer = self.process.stdout.readline()
            if not answer:
                raise RuntimeError("Transcription stopped")
            return reflex.heard(json.loads(answer)["text"])  # "poule" → "pull", everywhere
        finally:
            os.unlink(path)

    def later(self):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(IDLE, self.release)
        self.timer.daemon = True
        self.timer.start()

    def release(self):
        with self.lock:
            if not self.keep() and self.process:
                self.process.kill()
                self.process = None


class Mic:
    """A single microphone, open while the wake listener or a dictation uses it: nothing is lost between the two.
    Its blocks are read by only one of them at a time."""

    def __init__(self, argv=MIC):
        self.argv = argv
        self.lock = threading.Lock()
        self.users, self.process, self.sound = 0, None, queue.Queue()

    def acquire(self):
        with self.lock:
            if not self.process or self.process.poll() is not None:
                self.open()
            self.users += 1
            return self.sound

    def release(self):
        with self.lock:
            self.users -= 1
            if self.users <= 0 and self.process:
                self.process.kill()
                self.process.wait()
                self.users, self.process = 0, None

    def open(self):
        process, sound = subprocess.Popen(self.argv, stdout=subprocess.PIPE), self.sound
        while not sound.empty():  # leftovers from before no longer apply
            sound.get_nowait()

        def read():
            while True:
                data = process.stdout.read(CHUNK * 2)
                if len(data) < CHUNK * 2:
                    sound.put(None)
                    return
                sound.put(data)

        threading.Thread(target=read, daemon=True).start()
        self.process = process


def next_frame(sound, levels):
    """(sound, level, is it voice); the threshold follows the room noise."""
    data = sound.get(timeout=5)
    if data is None:
        raise RuntimeError("Microphone unavailable")
    level = float(np.sqrt(np.mean(np.frombuffer(data, np.int16).astype(np.float32) ** 2)))
    levels.append(level)
    del levels[:-100]
    return data, level, level > max(min(levels) * 3, 400)
