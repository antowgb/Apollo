"""Le micro et la transcription, partagés par la veille et la dictée : le moteur ne se charge qu'une fois."""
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
CHUNK = 1600   # 100 ms à 16 kHz
PATIENCE = 60  # secondes, chargement du modèle compris, avant de déclarer le moteur bloqué
IDLE = 600     # veille éteinte : le moteur est libéré après dix minutes sans dictée


class Engine:
    def __init__(self, keep=lambda: False):
        self.keep = keep  # vrai : rester chargé
        self.lock = threading.Lock()
        self.process = self.timer = None

    def start(self):
        if self.process and self.process.poll() is None:
            return
        if not PYTHON.exists():
            raise RuntimeError("Transcription non installée (voir le README)")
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
                    raise RuntimeError("La transcription ne répond plus")
                answer = self.process.stdout.readline()
            if not answer:
                raise RuntimeError("La transcription s'est arrêtée")
            return reflex.heard(json.loads(answer)["text"])  # « poule » → « pull », partout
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
    """Un seul micro, ouvert tant que la veille ou une dictée s'en sert : rien ne se perd entre les deux.
    Ses blocs ne sont lus que par un seul à la fois."""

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
        while not sound.empty():  # ce qui restait d'avant n'a plus cours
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
    """(son, niveau, est-ce de la voix) ; le seuil suit le bruit de la pièce."""
    data = sound.get(timeout=5)
    if data is None:
        raise RuntimeError("Micro indisponible")
    level = float(np.sqrt(np.mean(np.frombuffer(data, np.int16).astype(np.float32) ** 2)))
    levels.append(level)
    del levels[:-100]
    return data, level, level > max(min(levels) * 3, 400)
