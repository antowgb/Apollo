#!/usr/bin/env bash
# Retire ce qu'install.sh a posé. Tes réglages, l'historique et les modèles restent.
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
echo "Retiré. Restent : $C/apollo, $D/apollo et $D/apollo-voice, à effacer à la main si tu n'en veux plus."
echo "Les raccourcis Super+Espace et Super+J s'enlèvent dans Paramètres > Clavier."
