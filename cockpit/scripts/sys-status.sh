#!/usr/bin/env bash
set -euo pipefail

CONFIG_FILE="${APOLLO_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/apollo/config.json}"
[[ -f "$CONFIG_FILE" ]] || CONFIG_FILE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../config.example.json"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

ACTION="${1:-status}"

confirm_kill() {
  command -v zenity >/dev/null 2>&1 || { notify_user "Apollo" "Confirmation impossible (zenity requis)"; return 1; }
  zenity --question --no-markup --width=420 --title="Apollo — Confirmer" --text="$1" \
    --ok-label="Arrêter" --cancel-label="Annuler" --default-cancel 2>/dev/null
}

notify_user() {
  if command -v notify-send >/dev/null 2>&1 && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    notify-send -a "Cockpit" "$1" "$2" >/dev/null 2>&1 || true
  fi
}

case "$ACTION" in
  status)
    python3 - "$CONFIG_FILE" <<'PY'
import glob, json, os, re, shutil, subprocess, sys, time

cfg_path = sys.argv[1]
cfg = {}
if os.path.exists(cfg_path):
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}

tel_cfg = cfg.get("telemetry", {})
watched = tel_cfg.get("watched_ports", {})
max_ports = int(tel_cfg.get("max_ports", 8))

runtime_dir = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "cockpit")
os.makedirs(runtime_dir, exist_ok=True)

def read_cpu_times():
    with open("/proc/stat", "r") as f:
        parts = f.readline().split()[1:]
    vals = [int(x) for x in parts[:8]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    return total, idle

cpu_cache = os.path.join(runtime_dir, "cpu.prev")
total_now, idle_now = read_cpu_times()
cpu_pct = 0
if os.path.exists(cpu_cache):
    try:
        t_prev, i_prev = [int(x) for x in open(cpu_cache).read().split()]
        dt = total_now - t_prev
        di = idle_now - i_prev
        if dt > 0:
            cpu_pct = max(0, min(100, round(100 * (dt - di) / dt)))
    except Exception:
        pass
else:
    time.sleep(0.15)
    t2, i2 = read_cpu_times()
    dt = t2 - total_now
    di = i2 - idle_now
    total_now, idle_now = t2, i2
    if dt > 0:
        cpu_pct = max(0, min(100, round(100 * (dt - di) / dt)))

with open(cpu_cache, "w") as f:
    f.write(f"{total_now} {idle_now}")

# RAM
mem = {}
with open("/proc/meminfo", "r") as f:
    for line in f:
        k, v = line.split(":", 1)
        mem[k] = int(v.strip().split()[0])
total_kb = mem.get("MemTotal", 1)
avail_kb = mem.get("MemAvailable", total_kb)
used_kb = max(0, total_kb - avail_kb)
ram_pct = round(100 * used_kb / total_kb)
ram_used_gb = round(used_kb / 1048576, 1)
ram_total_gb = round(total_kb / 1048576, 1)

# Temperature
temp_c = None
preferred = ("x86_pkg_temp", "coretemp", "k10temp", "TCPU", "acpitz")
zones = {}
for tz in glob.glob("/sys/class/thermal/thermal_zone*"):
    try:
        t_type = open(os.path.join(tz, "type")).read().strip()
        val = int(open(os.path.join(tz, "temp")).read().strip())
        if 0 < val < 150000:
            zones[t_type] = round(val / 1000)
    except Exception:
        continue
for p in preferred:
    if p in zones:
        temp_c = zones[p]
        break
if temp_c is None and zones:
    temp_c = max(zones.values())
temp_label = f"{temp_c}°C" if temp_c is not None else "N/A"

# Network throughput
def read_net_bytes():
    rx, tx = 0, 0
    with open("/proc/net/dev", "r") as f:
        for line in f.readlines()[2:]:
            if ":" not in line:
                continue
            iface, data = line.split(":", 1)
            iface = iface.strip()
            if iface == "lo" or iface.startswith(("veth", "docker", "podman", "br-")):
                continue
            cols = data.split()
            rx += int(cols[0])
            tx += int(cols[8])
    return rx, tx

def fmt_rate(kbs):
    if kbs >= 1024:
        return f"{kbs / 1024:.1f}M/s"
    return f"{int(kbs)}K/s"

net_cache = os.path.join(runtime_dir, "net.prev")
rx_now, tx_now = read_net_bytes()
now_ts = time.time()
rx_kbs, tx_kbs = 0.0, 0.0
if os.path.exists(net_cache):
    try:
        ts_p, rx_p, tx_p = open(net_cache).read().split()
        dt = max(0.2, now_ts - float(ts_p))
        rx_kbs = max(0.0, (rx_now - int(rx_p)) / 1024.0 / dt)
        tx_kbs = max(0.0, (tx_now - int(tx_p)) / 1024.0 / dt)
    except Exception:
        pass
with open(net_cache, "w") as f:
    f.write(f"{now_ts} {rx_now} {tx_now}")

# Battery
bat_dirs = sorted(glob.glob("/sys/class/power_supply/BAT*"))
battery = {"present": False, "pct": 100, "status": "AC", "eta": "AC", "label": "AC"}
if bat_dirs:
    b = bat_dirs[0]
    try:
        pct = int(open(os.path.join(b, "capacity")).read().strip())
        status = open(os.path.join(b, "status")).read().strip()
        eta = status
        en_now_p = os.path.join(b, "energy_now")
        en_full_p = os.path.join(b, "energy_full")
        pw_now_p = os.path.join(b, "power_now")
        if os.path.exists(en_now_p) and os.path.exists(pw_now_p):
            en_now = int(open(en_now_p).read().strip())
            pw_now = int(open(pw_now_p).read().strip())
            if pw_now > 0:
                if status == "Discharging":
                    hrs = en_now / pw_now
                    h = int(hrs)
                    m = int((hrs - h) * 60)
                    eta = f"{h}h{m:02d}"
                elif status == "Charging" and os.path.exists(en_full_p):
                    en_full = int(open(en_full_p).read().strip())
                    hrs = max(0.0, (en_full - en_now) / pw_now)
                    h = int(hrs)
                    m = int((hrs - h) * 60)
                    eta = f"+{h}h{m:02d}"
        if status == "Full":
            eta = "Full"
        battery = {
            "present": True,
            "pct": pct,
            "status": status,
            "eta": eta,
            "label": f"{pct}% · {eta}"
        }
    except Exception:
        pass

# Listening TCP ports
ports = []
seen_ports = set()
if shutil.which("ss"):
    try:
        r = subprocess.run(["ss", "-tlnpH"], capture_output=True, text=True, timeout=2)
        for line in r.stdout.splitlines():
            cols = line.split()
            if len(cols) < 4:
                continue
            local = cols[3]
            m_port = re.search(r":(\d+)$", local)
            if not m_port:
                continue
            port_num = int(m_port.group(1))
            if port_num in seen_ports:
                continue
            seen_ports.add(port_num)
            bind = local.rsplit(":", 1)[0].strip("[]")
            proc_name = ""
            pid = 0
            if len(cols) >= 6:
                proc_col = " ".join(cols[5:])
                pm = re.search(r'\("([^"]+)",pid=(\d+)', proc_col)
                if pm:
                    proc_name = pm.group(1)
                    pid = int(pm.group(2))
            is_watched = str(port_num) in watched
            if not is_watched:
                if pid == 0:
                    continue
                if proc_name.lower() in ("language_server", "antigravity", "code", "chrome", "firefox") and port_num >= 20000:
                    continue
            ports.append({
                "port": port_num,
                "bind": bind,
                "pid": pid,
                "process": proc_name or "daemon",
                "label": watched.get(str(port_num), ""),
                "url": f"http://localhost:{port_num}"
            })
        ports.sort(key=lambda x: x["port"])
        ports = ports[:max_ports]
    except Exception:
        pass

temp_state = "ok"
if temp_c is not None:
    if temp_c >= 82:
        temp_state = "err"
    elif temp_c >= 68:
        temp_state = "warn"

rx_h = fmt_rate(rx_kbs)
tx_h = fmt_rate(tx_kbs)

out = {
    "cpu": cpu_pct,
    "ram": {"used_gb": ram_used_gb, "total_gb": ram_total_gb, "pct": ram_pct},
    "temp": {"celsius": temp_c, "label": temp_label, "state": temp_state},
    "net": {"rx_kbs": round(rx_kbs, 1), "tx_kbs": round(tx_kbs, 1), "rx_human": rx_h, "tx_human": tx_h, "summary": f"↓ {rx_h} · ↑ {tx_h}"},
    "battery": battery,
    "ports": ports
}
print(json.dumps(out, ensure_ascii=False))
PY
    ;;
  copy-url)
    port="${2:-}"
    [[ -z "$port" ]] && exit 1
    url="http://localhost:$port"
    if command -v wl-copy >/dev/null 2>&1; then
      printf '%s' "$url" | wl-copy
    elif command -v xclip >/dev/null 2>&1; then
      printf '%s' "$url" | xclip -selection clipboard
    elif command -v xsel >/dev/null 2>&1; then
      printf '%s' "$url" | xsel --clipboard --input
    fi
    notify_user "Cockpit — URL copiée" "$url"
    ;;
  kill-port)
    pid="${2:-0}"
    if [[ "$pid" -le 0 ]]; then
      notify_user "Cockpit — Port" "PID indisponible (processus système ou sans droits)"
      exit 0
    fi
    owner="$(ps -p "$pid" -o user= 2>/dev/null | tr -d ' ' || true)"
    args="$(ps -p "$pid" -o args= 2>/dev/null || true)"
    if [[ "$args" == *"/usr/lib/claude-desktop/"* ]]; then
      notify_user "Cockpit — Refusé" "L'application Claude est protégée"
    elif [[ "$owner" == "$USER" ]]; then
      confirm_kill "Arrêter le processus $pid ?"$'\n\n'"${args:0:160}" || exit 0
      kill -TERM "$pid" 2>/dev/null || true
      notify_user "Cockpit — Port libéré" "SIGTERM envoyé au PID $pid"
    else
      notify_user "Cockpit — Refusé" "Le PID $pid appartient à '$owner'"
    fi
    ;;
  *)
    echo "Usage: $0 {status|copy-url <port>|kill-port <pid>}" >&2
    exit 1
    ;;
esac
