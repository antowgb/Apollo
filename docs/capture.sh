#!/usr/bin/env bash
# Refait docs/apollo.png : la vraie page d'Apollo, avec les données fictives de demo.js.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
page="$(mktemp --suffix=.html)"; profile="$(mktemp -d)"
trap 'rm -rf "$page" "$profile"' EXIT
sed -e '/Content-Security-Policy/d' -e "s#<head>#<head><base href=\"file://$PWD/../app/ui/\">#" \
    -e 's#<script src="shader.js">#<script>window.webkit = { messageHandlers: { apollo: { postMessage() {} } } };</script>&#' \
    -e "s#</body>#<script src=\"file://$PWD/demo.js\"></script></body>#" ../app/ui/index.html > "$page"
google-chrome --headless=new --user-data-dir="$profile" --no-first-run --allow-file-access-from-files --enable-unsafe-swiftshader \
  --hide-scrollbars --window-size=1536,832 --virtual-time-budget=4000 --screenshot="$PWD/apollo.png" "file://$page" 2>/dev/null
