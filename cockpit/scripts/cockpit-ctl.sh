#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
SERVICE_NAME="cockpit.service"

APOLLO_APP="$(dirname "$SCRIPT_DIR")/../app/apollo.py"

run_foreground() {
  exec python3 "$(readlink -f "$APOLLO_APP")"
}

signal_apollo() {
  systemctl --user is-active --quiet "$SERVICE_NAME" || { systemctl --user start "$SERVICE_NAME"; sleep 3; }
  systemctl --user kill --kill-whom=main -s "$1" "$SERVICE_NAME"
}

status_cockpit() {
  for bin in jq podman rg git python3 ss wl-copy ptyxis zenity; do
    if command -v "$bin" >/dev/null 2>&1; then echo "  [OK]   $bin"; else echo "  [MISS] $bin"; fi
  done
  python3 -c 'import gi; gi.require_version("WebKit2", "4.1")' 2>/dev/null && echo "  [OK]   WebKit2 4.1" || echo "  [MISS] WebKit2 4.1"
  echo "  service : $(systemctl --user is-active "$SERVICE_NAME" 2>/dev/null || true)"
}

bind_voice_key() {
  local schema="org.gnome.settings-daemon.plugins.media-keys" current
  local path="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/apollo-voice/"
  current="$(gsettings get "$schema" custom-keybindings)"
  if [[ "$current" != *"$path"* ]]; then
    if [[ "$current" == "@as []" || "$current" == "[]" ]]; then current="['$path']"; else current="${current%]*}, '$path']"; fi
    gsettings set "$schema" custom-keybindings "$current"
  fi
  gsettings set "$schema.custom-keybinding:$path" name "Apollo Dictation"
  gsettings set "$schema.custom-keybinding:$path" command "$HOME/.local/bin/cockpit voice"
  gsettings set "$schema.custom-keybinding:$path" binding "<Super>j"
  echo "Super+J shortcut set up for dictation."
}

bind_note_key() {
  local schema="org.gnome.settings-daemon.plugins.media-keys" current
  local path="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/apollo-note/"
  current="$(gsettings get "$schema" custom-keybindings)"
  if [[ "$current" != *"$path"* ]]; then
    if [[ "$current" == "@as []" || "$current" == "[]" ]]; then current="['$path']"; else current="${current%]*}, '$path']"; fi
    gsettings set "$schema" custom-keybindings "$current"
  fi
  gsettings set "$schema.custom-keybinding:$path" name "Apollo Note"
  gsettings set "$schema.custom-keybinding:$path" command "$HOME/.local/bin/cockpit note"
  gsettings set "$schema.custom-keybinding:$path" binding "<Super>i"
  echo "Super+I shortcut set up for taking a note."
}

bind_keys() {
  local apply="${1:-}"
  local path="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/cockpit-launcher/"
  local cmd="$HOME/.local/bin/cockpit launcher"

  if [[ "$apply" == "--apply" ]]; then
    local current updated
    current="$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)"
    if [[ "$current" != *"$path"* ]]; then
      if [[ "$current" == "@as []" || "$current" == "[]" ]]; then
        updated="['$path']"
      else
        updated="${current%]*}, '$path']"
      fi
      gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$updated"
    fi
    gsettings set "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$path" name "Cockpit Launcher"
    gsettings set "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$path" command "$cmd"
    gsettings set "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$path" binding "<Super>space"
    echo "Super+Space shortcut set up for '$cmd'."
    bind_voice_key
    bind_note_key
  else
    echo "To bind Super+Space on Ubuntu GNOME, run:"
    echo "  cockpit bind-keys --apply"
    echo "(Note: on GNOME, Super+Space is sometimes used by 'switch-input-source'.)"
  fi
}

case "${1:-status}" in
  run-foreground) run_foreground ;;
  start)          systemctl --user start "$SERVICE_NAME" ;;
  stop)           systemctl --user stop "$SERVICE_NAME" ;;
  reload)         signal_apollo SIGHUP ;;
  status)         status_cockpit ;;
  launcher)       signal_apollo SIGUSR1 ;;
  voice)          signal_apollo SIGUSR2 ;;
  bind-keys)      bind_keys "${2:-}" ;;
  bind-voice)     bind_voice_key ;;
  note)           shift; exec python3 "$(readlink -f "$(dirname "$APOLLO_APP")/notes.py")" "$@" ;;
  bind-note)      bind_note_key ;;
  *)
    echo "Usage: cockpit {start|stop|reload|status|launcher|voice|note [text]|bind-keys [--apply]|bind-note}" >&2
    exit 1
    ;;
esac
