#!/usr/bin/env bash
# Removes what install.sh added. Your settings, history and models stay.
set -euo pipefail
C="${XDG_CONFIG_HOME:-$HOME/.config}"
D="$HOME/.local/share"
for unit in cockpit apollo-ollama; do
  systemctl --user disable --now "$unit.service" 2>/dev/null || true
  rm -f "$C/systemd/user/$unit.service"
done
systemctl --user daemon-reload
rm -f "$C/autostart/cockpit.desktop"
for link in "$D/fonts/apollo" "$C/cockpit" "$D/gnome-shell/extensions/apollo@weissgerber.dev" "$HOME/.local/bin/cockpit"; do
  [[ ! -L "$link" ]] || rm "$link"
done
echo "Removed. Still there: $C/apollo, $D/apollo and $D/apollo-voice. Delete them by hand if you no longer want them."
echo "Remove the Super+Space, Super+J and Super+I shortcuts in Settings > Keyboard."
