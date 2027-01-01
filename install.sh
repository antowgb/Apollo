#!/usr/bin/env bash
# Installs Apollo for the current user: links to this repository, a systemd service, three shortcuts.
#   ./install.sh              install
#   ./install.sh --check      only say what is missing
#   ./install.sh --voice      also install speech recognition (about 500 MB to download)
set -euo pipefail
SRC="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
C="${XDG_CONFIG_HOME:-$HOME/.config}"
D="$HOME/.local/share"
MODEL="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
MODEL_URL="https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$MODEL.tar.bz2"
LLM="${APOLLO_MODEL:-qwen3.5:4b}"

VOICE=0 CHECK=0
for arg in "$@"; do
  case "$arg" in
    --voice) VOICE=1 ;;
    --check) CHECK=1 ;;
    *) sed -n '2,5p' "$0" | sed 's/^# \?//'; exit 2 ;;
  esac
done

missing=0
need() { # need <command> <package>
  command -v "$1" >/dev/null 2>&1 || { echo "  missing: $1 (package $2)"; missing=1; }
}
gi_need() { # gi_need <module> <version> <package>
  python3 -c "import gi; gi.require_version('$1', '$2')" 2>/dev/null || { echo "  missing: $1 $2 (package $3)"; missing=1; }
}

echo "Dependencies"
need python3 python3; need git git; need jq jq; need rg ripgrep; need ss iproute2
need ptyxis ptyxis; need wl-copy wl-clipboard; need zenity zenity
gi_need Gtk 4.0 gir1.2-gtk-4.0
gi_need WebKit 6.0 gir1.2-webkit-6.0
gi_need WebKit2 4.1 gir1.2-webkit2-4.1
python3 -c 'import numpy' 2>/dev/null || { echo "  missing: numpy (package python3-numpy)"; missing=1; }
[[ "$missing" -eq 1 ]] || echo "  all present"

voice_state() {
  echo "Voice (optional)"
  [[ -x "$D/apollo-voice/venv/bin/python" && -d "$D/apollo-voice/models/$MODEL" ]] \
    && echo "  speech recognition: ready" || echo "  speech recognition: missing (./install.sh --voice)"
  if curl -fsS -m 2 http://127.0.0.1:11434/api/tags 2>/dev/null | grep -q "\"$LLM\""; then
    echo "  model $LLM: ready"
  else
    echo "  model $LLM: missing (install Ollama, then run 'ollama pull $LLM')"
  fi
}

if [[ "$CHECK" -eq 1 ]]; then voice_state; exit "$missing"; fi
[[ "$missing" -eq 0 ]] || { echo "Install what is missing, then run this again." >&2; exit 1; }

link() {
  if [[ -e "$2" && ! -L "$2" ]]; then
    echo "Already exists, move it away before installing: $2" >&2
    exit 1
  fi
  mkdir -p "$(dirname "$2")"
  ln -sfn "$1" "$2"
}

link "$SRC/fonts" "$D/fonts/apollo"
command -v fc-cache >/dev/null && fc-cache -f >/dev/null
link "$SRC/cockpit" "$C/cockpit"
link "$SRC/gnome-extension" "$D/gnome-shell/extensions/apollo@weissgerber.dev"
link "$SRC/cockpit/scripts/cockpit-ctl.sh" "$HOME/.local/bin/cockpit"

if [[ ! -e "$C/apollo/config.json" ]]; then
  mkdir -p "$C/apollo"
  cp "$SRC/cockpit/config.example.json" "$C/apollo/config.json"
  echo "Settings created: $C/apollo/config.json (set at least projects_dir)"
fi

mkdir -p "$C/autostart" "$C/systemd/user"
cp "$SRC/autostart/cockpit.desktop" "$C/autostart/"
cp "$SRC/systemd/cockpit.service" "$C/systemd/user/"
# An Ollama already installed as a service keeps its own; this one is only for a copy in ~/.local/share.
if [[ -x "$D/ollama-app/bin/ollama" ]]; then
  cp "$SRC/systemd/apollo-ollama.service" "$C/systemd/user/"
fi
systemctl --user daemon-reload
systemctl --user enable --now cockpit.service
[[ ! -x "$D/ollama-app/bin/ollama" ]] || systemctl --user enable --now apollo-ollama.service
"$HOME/.local/bin/cockpit" bind-keys --apply

if [[ "$VOICE" -eq 1 ]]; then
  need uv "uv, https://docs.astral.sh/uv/"; need curl curl
  [[ "$missing" -eq 0 ]] || exit 1
  mkdir -p "$D/apollo-voice/models"
  [[ -x "$D/apollo-voice/venv/bin/python" ]] || uv venv --python 3.12 "$D/apollo-voice/venv"
  uv pip install --python "$D/apollo-voice/venv/bin/python" sherpa-onnx numpy
  if [[ ! -d "$D/apollo-voice/models/$MODEL" ]]; then
    part="$D/apollo-voice/models/.$MODEL.part"
    curl -fL --retry 3 -o "$part" "$MODEL_URL"
    tar -xjf "$part" -C "$D/apollo-voice/models"
    rm -f "$part"
  fi
fi
voice_state
echo "The GNOME extension loads at your next login. Then run: gnome-extensions enable apollo@weissgerber.dev"
