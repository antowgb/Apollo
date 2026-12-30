"""Ce qui tourne dans le terminal d'un projet : on l'arrête et on le relance sans ouvrir d'autre fenêtre.

python3 runner.py <nom> <commande>. Entre deux lancements, Entrée relance et Ctrl+D ferme ; Apollo fait de
même par un tube nommé.
"""
import os
import select
import signal
import subprocess
import sys
from pathlib import Path

STATE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "apollo-run"


def main(slug, command):
    STATE.mkdir(parents=True, exist_ok=True)
    pid, state, pipe = (STATE / f"{slug}.{kind}" for kind in ("pid", "state", "fifo"))
    pipe.unlink(missing_ok=True)
    os.mkfifo(pipe, 0o600)
    orders = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)
    pid.write_text(str(os.getpid()))
    signal.signal(signal.SIGINT, lambda *_: None)  # Ctrl+C arrête la commande, pas le terminal
    again = True
    try:
        while again:
            state.write_text("run")
            subprocess.run(["bash", "-ic", command])
            reclaim()
            state.write_text("idle")
            print("\n■ Arrêté. Dis « relance » ou appuie sur Entrée ; Ctrl+D ferme.", flush=True)
            again = wait(orders)
    finally:
        for path in (pid, state, pipe):
            path.unlink(missing_ok=True)


def reclaim():
    """Reprend le clavier que le shell de la commande a pu garder."""
    if not sys.stdin.isatty():
        return
    before = signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    try:
        os.tcsetpgrp(0, os.getpgrp())
    finally:
        signal.signal(signal.SIGTTOU, before)


def wait(orders):
    """Vrai pour relancer, faux pour fermer."""
    watched = [0, orders]
    while True:
        ready = select.select(watched, [], [])[0]
        if orders in ready:
            words = os.read(orders, 100).split()
            if words:
                return words[-1] == b"run"
        if 0 in ready:
            return os.read(0, 1000) != b""


if __name__ == "__main__":
    main(*sys.argv[1:3])
