#!/usr/bin/env bash
set -euo pipefail

CONFIG_FILE="${APOLLO_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/apollo/config.json}"
[[ -f "$CONFIG_FILE" ]] || CONFIG_FILE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../config.example.json"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

TEXT="${*:-}"

if [[ -z "$TEXT" ]]; then
  if [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    if command -v zenity >/dev/null 2>&1; then
      TEXT="$(zenity --entry --title="Apollo" --text="Note rapide (ajoutée à la note du jour) :" 2>/dev/null || true)"
    fi
  fi
fi

TEXT="$(printf '%s' "$TEXT" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
[[ -z "$TEXT" ]] && exit 0

TARGET_FILE="$(python3 - "$CONFIG_FILE" "$TEXT" <<'PY'
import datetime, json, os, sys
from pathlib import Path

cfg_path, text = sys.argv[1], sys.argv[2]
with open(cfg_path, "r", encoding="utf-8") as f:
    cfg = json.load(f)

obs = cfg.get("obsidian", {})
vault = Path(os.path.expanduser(obs["vault_path"]))
if not vault.is_dir():
    sys.stderr.write(f"Vault introuvable: {vault}\n")
    sys.exit(1)

daily_dir = obs.get("daily_dir", "Daily")
daily_fmt = obs.get("daily_format", "%Y-%m-%d.md")
now = datetime.datetime.now()
target_dir = vault / daily_dir if daily_dir else vault
target_dir.mkdir(parents=True, exist_ok=True)
note_file = target_dir / now.strftime(daily_fmt)

if not note_file.exists():
    note_file.write_text(f"# {now.strftime('%Y-%m-%d')}\n\n", encoding="utf-8")
else:
    content = note_file.read_text(encoding="utf-8", errors="ignore")
    if content and not content.endswith("\n"):
        with open(note_file, "a", encoding="utf-8") as f:
            f.write("\n")

line = f"- {now.strftime('%H:%M')} {text}\n"
with open(note_file, "a", encoding="utf-8") as f:
    f.write(line)

print(str(note_file))
PY
)"


if command -v notify-send >/dev/null 2>&1 && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  notify-send -a "Cockpit" "Obsidian — Capture" "Ajouté à $(basename "$TARGET_FILE")" >/dev/null 2>&1 || true
fi

echo "$TARGET_FILE"
