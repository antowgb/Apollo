#!/usr/bin/env bash
set -euo pipefail

CONFIG_FILE="${APOLLO_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/apollo/config.json}"
[[ -f "$CONFIG_FILE" ]] || CONFIG_FILE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../config.example.json"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

get_terminal() {
  local term=""
  if [[ -f "$CONFIG_FILE" ]]; then
    term="$(jq -r '.launcher.terminal // empty' "$CONFIG_FILE" 2>/dev/null || true)"
  fi
  if [[ -n "$term" ]] && command -v "$term" >/dev/null 2>&1; then
    echo "$term"
  elif command -v ptyxis >/dev/null 2>&1; then
    echo "ptyxis"
  elif command -v x-terminal-emulator >/dev/null 2>&1; then
    echo "x-terminal-emulator"
  fi
}

run_in_terminal() {
  local term
  term="$(get_terminal)"
  [[ -z "$term" ]] && return 1
  if [[ "$term" == "ptyxis" ]]; then
    nohup ptyxis -- "$@" >/dev/null 2>&1 &
  else
    nohup "$term" -e "$@" >/dev/null 2>&1 &
  fi
}

notify_user() {
  if command -v notify-send >/dev/null 2>&1 && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    notify-send -a "Cockpit" "$1" "$2" >/dev/null 2>&1 || true
  fi
}

confirm_kill() {
  command -v zenity >/dev/null 2>&1 || { notify_user "Apollo" "Confirmation impossible (zenity requis)"; return 1; }
  zenity --question --no-markup --width=420 --title="Apollo — Confirmer" --text="$1" \
    --ok-label="Arrêter" --cancel-label="Annuler" --default-cancel 2>/dev/null
}

ACTION="${1:-status}"

case "$ACTION" in
  status)
    python3 - "$CONFIG_FILE" <<'PY'
import json, os, re, shutil, subprocess, sys

cfg_path = sys.argv[1]
cfg = {}
if os.path.exists(cfg_path):
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}

ops_cfg = cfg.get("ops", {})
podman_enabled = ops_cfg.get("podman_enabled", True)
patterns = ops_cfg.get("agent_patterns", ["claude", "codex", "antigravity", "ollama", "jupyter", "marimo"])

podman_out = {"available": False, "containers": []}
if podman_enabled and shutil.which("podman"):
    try:
        r = subprocess.run(
            ["podman", "ps", "--format", "json"],
            capture_output=True, text=True, timeout=3
        )
        if r.returncode == 0:
            podman_out["available"] = True
            raw = json.loads(r.stdout or "[]")
            for c in raw:
                cid = c.get("Id", "")
                names = c.get("Names") or []
                name = names[0] if isinstance(names, list) and names else str(names)
                ports_raw = c.get("Ports") or []
                ports = []
                if isinstance(ports_raw, list):
                    for p in ports_raw:
                        hp = p.get("host_port")
                        cp = p.get("container_port")
                        if hp:
                            ports.append(f"{hp}->{cp}")
                podman_out["containers"].append({
                    "id": cid,
                    "short_id": cid[:8],
                    "name": name or cid[:8],
                    "image": c.get("Image", ""),
                    "status": c.get("Status", ""),
                    "state": c.get("State", "running"),
                    "ports": ", ".join(ports)
                })
    except Exception:
        pass

agents = []
user = os.environ.get("USER", "")
if patterns and user:
    pat_re = re.compile("|".join(re.escape(p) for p in patterns), re.IGNORECASE)
    ignore_re = re.compile(
        r"(ops-status\.sh|cockpit-ctl\.sh|\bps\b|\bgrep\b|\brg\b|--type=(renderer|gpu-process|utility|zygote)|crashpad|language_server|/usr/share/antigravity|/opt/antigravity|/usr/lib/claude-desktop/)",
        re.IGNORECASE
    )
    grouped = {}
    try:
        r = subprocess.run(
            ["ps", "-u", user, "-o", "pid=,etimes=,pcpu=,pmem=,comm=,args="],
            capture_output=True, text=True, timeout=2
        )
        if r.returncode == 0:
            my_pid = os.getpid()
            for line in r.stdout.splitlines():
                parts = line.strip().split(None, 5)
                if len(parts) < 6:
                    continue
                pid_s, etimes_s, cpu_s, mem_s, comm, args = parts
                if int(pid_s) == my_pid:
                    continue
                if ignore_re.search(args) or ignore_re.search(comm):
                    continue
                if pat_re.search(comm) or pat_re.search(args):
                    pid = int(pid_s)
                    et = int(etimes_s)
                    cpu_v = float(cpu_s)
                    mem_v = float(mem_s)
                    key = comm.lower()
                    if key not in grouped:
                        grouped[key] = {
                            "pid": pid,
                            "name": comm,
                            "cmd": args if len(args) <= 44 else args[:41] + "...",
                            "cpu": cpu_v,
                            "mem": mem_v,
                            "etimes": et,
                            "count": 1,
                        }
                    else:
                        g = grouped[key]
                        g["cpu"] += cpu_v
                        g["mem"] += mem_v
                        g["count"] += 1
                        if et > g["etimes"]:
                            g["etimes"] = et
                            g["pid"] = pid
                            g["cmd"] = args if len(args) <= 44 else args[:41] + "..."
    except Exception:
        pass

    for g in sorted(grouped.values(), key=lambda x: x["etimes"], reverse=True)[:5]:
        et = g["etimes"]
        if et >= 3600:
            elapsed = f"{et // 3600}h{(et % 3600) // 60:02d}"
        elif et >= 60:
            elapsed = f"{et // 60}m"
        else:
            elapsed = f"{et}s"
        agents.append({
            "pid": g["pid"],
            "name": g["name"],
            "cmd": g["cmd"],
            "cpu": round(g["cpu"], 1),
            "mem": round(g["mem"], 1),
            "elapsed": elapsed,
            "count": g["count"],
        })

print(json.dumps({"podman": podman_out, "agents": agents}, ensure_ascii=False))
PY
    ;;
  logs)
    cid="${2:-}"
    [[ -z "$cid" ]] && exit 1
    run_in_terminal bash -lc "podman logs -f --tail 100 '$cid'; echo ''; read -rp 'Fermer...' _"
    ;;
  restart)
    cid="${2:-}"
    [[ -z "$cid" ]] && exit 1
    if podman restart "$cid" >/dev/null 2>&1; then
      notify_user "Podman" "Conteneur redémarré: ${cid:0:8}"
    else
      notify_user "Podman — Erreur" "Échec restart: ${cid:0:8}"
    fi
    ;;
  kill)
    cid="${2:-}"
    [[ -z "$cid" ]] && exit 1
    confirm_kill "Arrêter le conteneur ${cid:0:12} ?" || exit 0
    if podman stop -t 5 "$cid" >/dev/null 2>&1; then
      notify_user "Podman" "Conteneur arrêté: ${cid:0:8}"
    else
      notify_user "Podman — Erreur" "Échec stop: ${cid:0:8}"
    fi
    ;;
  proc-logs)
    pid="${2:-}"
    [[ -z "$pid" ]] && exit 1
    run_in_terminal bash -lc "ps -fp '$pid'; echo '--- CWD ---'; readlink -f /proc/'$pid'/cwd 2>/dev/null || true; echo '--- CMDLINE ---'; tr '\0' ' ' </proc/'$pid'/cmdline 2>/dev/null || true; echo ''; read -rp 'Entrée pour fermer...' _"
    ;;
  proc-kill)
    pid="${2:-}"
    [[ -z "$pid" ]] && exit 1
    owner="$(ps -p "$pid" -o user= 2>/dev/null | tr -d ' ' || true)"
    [[ "$pid" =~ ^[0-9]+$ ]] || exit 1
    args="$(ps -p "$pid" -o args= 2>/dev/null || true)"
    if [[ "$args" == *"/usr/lib/claude-desktop/"* ]]; then
      notify_user "Apollo — Refusé" "L'application Claude est protégée"
    elif [[ "$owner" == "$USER" ]] && confirm_kill "Arrêter le processus $pid ?"$'\n\n'"${args:0:160}"; then
      kill -TERM "$pid" 2>/dev/null || true
      notify_user "Processus arrêté" "SIGTERM envoyé au PID $pid"
    fi
    ;;
  *)
    echo "Usage: $0 {status|logs <id>|restart <id>|kill <id>|proc-logs <pid>|proc-kill <pid>}" >&2
    exit 1
    ;;
esac
