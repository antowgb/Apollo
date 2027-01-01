"""Start, stop and restart a project's server, always in the same terminal."""
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import local
import runner


def slug(entry):
    return re.sub(r"[^A-Za-z0-9]+", "-", entry["dir"]).strip("-")


def terminal(entry):
    """The process holding the project's terminal, if it is still open."""
    try:
        pid = int((runner.STATE / f"{slug(entry)}.pid").read_text())
        words = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except (OSError, ValueError):
        return None
    return pid if any(w.endswith(b"runner.py") for w in words) and slug(entry).encode() in words else None


def any_terminal():
    return any(terminal(e) for e in local.entries())


def busy(entry):
    """The command is running in its terminal."""
    try:
        return bool(terminal(entry)) and (runner.STATE / f"{slug(entry)}.state").read_text() == "run"
    except OSError:
        return False


def order(entry, word):
    """"run" restarts in the open terminal, "close" closes it."""
    try:
        handle = os.open(runner.STATE / f"{slug(entry)}.fifo", os.O_WRONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        os.write(handle, f"{word}\n".encode())
    finally:
        os.close(handle)
    return True


def under(pid, root):
    try:
        cwd = os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return False
    return cwd == root or cwd.startswith(root + "/")


def listeners(entry):
    """The project's programs listening on a port, including those started elsewhere."""
    out = subprocess.run(["ss", "-ltnpH"], capture_output=True, text=True, timeout=5).stdout
    root = str(local.PROJECTS / entry["dir"])
    return {int(pid) for pid in re.findall(r"pid=(\d+)", out) if under(pid, root) and not local.is_agent(pid)}


def send(how, target, sig):
    try:
        how(target, sig)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def running(entry):
    return busy(entry) or bool(listeners(entry))


def stop(entry, wait=4):
    """Like Ctrl+C: the terminal stays open for what comes next. False if nothing was running."""
    stopped = False
    for sig in (signal.SIGINT, signal.SIGTERM):
        if not busy(entry):
            break
        try:  # the terminal's foreground group: the command and its children
            front = int(Path(f"/proc/{terminal(entry)}/stat").read_text().rsplit(")", 1)[1].split()[5])
        except (OSError, ValueError, IndexError):
            break
        stopped = (front > 0 and send(os.killpg, front, sig)) or stopped
        end = time.time() + wait / 2
        while time.time() < end and busy(entry):
            time.sleep(0.1)
    for pid in listeners(entry):
        stopped = send(os.kill, pid, signal.SIGTERM) or stopped
    end = time.time() + wait / 2  # the port must be free before a restart
    while time.time() < end and listeners(entry):
        time.sleep(0.1)
    return stopped
