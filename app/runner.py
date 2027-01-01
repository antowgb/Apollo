"""What runs in a project's terminal: it is stopped and restarted without opening another window.

python3 runner.py <name> <command>. Between two runs, Enter restarts and Ctrl+D closes; Apollo does the
same through a named pipe.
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
    signal.signal(signal.SIGINT, lambda *_: None)  # Ctrl+C stops the command, not the terminal
    again = True
    try:
        while again:
            state.write_text("run")
            subprocess.run(["bash", "-ic", command])
            reclaim()
            state.write_text("idle")
            print("\n■ Stopped. Say “restart” or press Enter; Ctrl+D closes.", flush=True)
            again = wait(orders)
    finally:
        for path in (pid, state, pipe):
            path.unlink(missing_ok=True)


def reclaim():
    """Takes back the keyboard that the command's shell may have kept."""
    if not sys.stdin.isatty():
        return
    before = signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    try:
        os.tcsetpgrp(0, os.getpgrp())
    finally:
        signal.signal(signal.SIGTTOU, before)


def wait(orders):
    """True to restart, false to close."""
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
