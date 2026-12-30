#!/usr/bin/env bash
# Installe Apollo pour l'utilisateur courant : des liens vers ce dépôt, un service systemd, deux raccourcis.
#   ./install.sh              installe
#   ./install.sh --check      dit seulement ce qui manque
#   ./install.sh --voice      installe aussi la transcription (environ 500 Mo à télécharger)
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
need() { # need <commande> <paquet>
  command -v "$1" >/dev/null 2>&1 || { echo "  manque : $1 (paquet $2)"; missing=1; }
}
gi_need() { # gi_need <module> <version> <paquet>
  python3 -c "import gi; gi.require_version('$1', '$2')" 2>/dev/null || { echo "  manque : $1 $2 (paquet $3)"; missing=1; }
}

echo "Dépendances"
need python3 python3; need git git; need jq jq; need rg ripgrep; need ss iproute2
need ptyxis ptyxis; need wl-copy wl-clipboard; need zenity zenity
gi_need Gtk 4.0 gir1.2-gtk-4.0
gi_need WebKit 6.0 gir1.2-webkit-6.0
gi_need WebKit2 4.1 gir1.2-webkit2-4.1
python3 -c 'import numpy' 2>/dev/null || { echo "  manque : numpy (paquet python3-numpy)"; missing=1; }
[[ "$missing" -eq 1 ]] || echo "  tout est là"

voice_state() {
  echo "Voix (facultative)"
  [[ -x "$D/apollo-voice/venv/bin/python" && -d "$D/apollo-voice/models/$MODEL" ]] \
    && echo "  transcription : prête" || echo "  transcription : absente (./install.sh --voice)"
  if curl -fsS -m 2 http://127.0.0.1:11434/api/tags 2>/dev/null | grep -q "\"$LLM\""; then
    echo "  modèle $LLM : prêt"
  else
    echo "  modèle $LLM : absent (installe Ollama, puis « ollama pull $LLM »)"
  fi
}

if [[ "$CHECK" -eq 1 ]]; then voice_state; exit "$missing"; fi
[[ "$missing" -eq 0 ]] || { echo "Installe ce qui manque, puis relance." >&2; exit 1; }

link() {
  if [[ -e "$2" && ! -L "$2" ]]; then
    echo "Existe déjà, à déplacer avant installation : $2" >&2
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
  echo "Réglages créés : $C/apollo/config.json (indique au moins projects_dir)"
fi

mkdir -p "$C/autostart" "$C/systemd/user"
cp "$SRC/autostart/cockpit.desktop" "$C/autostart/"
cp "$SRC/systemd/cockpit.service" "$C/systemd/user/"
# Un Ollama déjà installé en service garde le sien ; celui-ci ne sert qu'à une copie dans ~/.local/share.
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
echo "L'extension GNOME se charge à la prochaine ouverture de session, puis : gnome-extensions enable apollo@weissgerber.dev"
