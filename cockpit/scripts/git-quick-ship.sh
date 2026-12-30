#!/usr/bin/env bash
set -euo pipefail

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/cockpit"
SHIP_STATE="$CACHE_DIR/ship-state.json"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

REPO="${1:-}"
MSG="${2:-}"

# Les boutons passent un identifiant : aucun chemin n'est inséré dans une commande.
if [[ "$REPO" == "--id" ]]; then
  REPO="$(jq -r --arg id "${2:-}" '.repos[] | select(.id == $id) | .path' "$CACHE_DIR/repos.json" 2>/dev/null || true)"
  MSG=""
fi

if [[ -z "$REPO" ]]; then
  echo "Usage: $0 <repo_path> [message] | --id <identifiant>" >&2
  exit 1
fi

REPO="${REPO/#\~/$HOME}"
mkdir -p "$CACHE_DIR"

save_state() {
  local ok="$1"
  local badge="$2"
  local ts
  ts="$(date +%s)"
  local tmp
  tmp="$(mktemp "$CACHE_DIR/ship-state.XXXXXX")"
  if [[ -f "$SHIP_STATE" ]] && jq empty "$SHIP_STATE" 2>/dev/null; then
    jq --arg p "$REPO" --argjson ok "$ok" --arg badge "$badge" --argjson ts "$ts" \
      '.[$p] = {ok: $ok, badge: $badge, ts: $ts}' "$SHIP_STATE" > "$tmp"
  else
    jq -n --arg p "$REPO" --argjson ok "$ok" --arg badge "$badge" --argjson ts "$ts" \
      '{($p): {ok: $ok, badge: $badge, ts: $ts}}' > "$tmp"
  fi
  mv "$tmp" "$SHIP_STATE"
}

notify_user() {
  local urgency="$1"
  local title="$2"
  local body="$3"
  if command -v notify-send >/dev/null 2>&1 && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    notify-send -u "$urgency" -a "Cockpit" "$title" "$body" >/dev/null 2>&1 || true
  fi
}

fail_ship() {
  local raw_err="$1"
  local last_line
  last_line="$(printf '%s\n' "$raw_err" | awk 'NF {line=$0} END {print line}')"
  [[ -z "$last_line" ]] && last_line="Erreur git inconnue"
  if [[ "${#last_line}" -gt 58 ]]; then
    last_line="${last_line:0:55}..."
  fi
  save_state false "$last_line"
  notify_user critical "Apollo — Échec de l'envoi ($(basename "$REPO"))" "$last_line"
  echo "$last_line" >&2
  exit 1
}

if [[ ! -d "$REPO" ]] || ! git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  fail_ship "Dépôt Git introuvable: $REPO"
fi

# symbolic-ref marche aussi avant le tout premier commit.
BRANCH="$(git -C "$REPO" symbolic-ref --quiet --short HEAD || echo "")"
if [[ -z "$BRANCH" ]]; then
  fail_ship "HEAD détaché: impossible de pusher"
fi
GIT_DIR_ABS="$(git -C "$REPO" rev-parse --absolute-git-dir)"
if [[ -e "$GIT_DIR_ABS/MERGE_HEAD" || -d "$GIT_DIR_ABS/rebase-merge" || -d "$GIT_DIR_ABS/rebase-apply" ]]; then
  fail_ship "Merge ou rebase déjà en cours"
fi

SECRET_NAME='(^|/)(\.env(\..+)?|id_(rsa|ed25519|ecdsa)[^/]*|[^/]*\.(pem|key|p8|p12|pfx|keystore|jks|mobileprovision)|[^/]*recovery[-_ ]?codes[^/]*|credentials[^/]*\.json|client_secret[^/]*\.json|service[-_]?account[^/]*\.json)$'
SAFE_NAME='(\.env\.(example|sample|template)|\.pub)$'
SECRET_TEXT='BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|\bsk-(ant-|proj-)?[A-Za-z0-9_-]{32,}|AKIA[0-9A-Z]{16}|[sr]k_live_[A-Za-z0-9]{20,}'

pending_status() { git -C "$REPO" -c core.quotePath=false status --porcelain -uall; }

# Tout ce qui partirait : fichiers modifiés ou nouveaux, et commits pas encore poussés.
outgoing_files() {
  {
    git -C "$REPO" -c core.quotePath=false diff --name-only --diff-filter=d HEAD 2>/dev/null || true
    git -C "$REPO" -c core.quotePath=false ls-files --others --exclude-standard
    git -C "$REPO" -c core.quotePath=false log --diff-filter=d --name-only --pretty=format: HEAD --not --remotes 2>/dev/null || true
  } | awk 'NF' | sort -u
}

FILES="$(outgoing_files)"
BAD="$(printf '%s\n' "$FILES" | grep -iE "$SECRET_NAME" | grep -viE "$SAFE_NAME" || true)"
if [[ -z "$BAD" ]]; then
  while IFS= read -r file; do
    [[ -n "$file" && -f "$REPO/$file" ]] || continue
    if grep -qIE -e "$SECRET_TEXT" -- "$REPO/$file"; then BAD="$file"; break; fi
  done <<<"$FILES"
fi
if [[ -z "$BAD" ]] && git -C "$REPO" log -p --pretty=format: HEAD --not --remotes 2>/dev/null | grep -E '^\+' | grep -E -e "$SECRET_TEXT" >/dev/null; then
  BAD="un commit pas encore poussé"
fi
if [[ -n "$BAD" ]]; then
  fail_ship "Secret possible: $(head -n 1 <<<"$BAD")"
fi

if [[ -z "$FILES" ]]; then
  notify_user normal "Apollo" "Rien à envoyer ($(basename "$REPO"))."
  exit 0
fi

if ! git -C "$REPO" remote get-url origin >/dev/null 2>&1 && ! git -C "$REPO" rev-parse "@{u}" >/dev/null 2>&1; then
  fail_ship "Aucun remote origin/upstream configuré"
fi

# Confirmation obligatoire, dans la fenêtre d'Apollo : elle propose aussi le message.
if [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  fail_ship "Confirmation impossible (pas d'écran)"
fi
STATUS_BEFORE="$(pending_status)"
DIALOG="${APOLLO_SHIP_DIALOG:-$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../../app/ship.py}"
CODE=0
ANSWER="$("$DIALOG" "$REPO" "$BRANCH")" || CODE=$?
if [[ "$CODE" == 2 ]]; then
  notify_user normal "Apollo" "Envoi annulé ($(basename "$REPO"))."
  exit 2
elif [[ "$CODE" != 0 ]]; then
  fail_ship "La fenêtre d'envoi n'a pas pu s'ouvrir"
fi
[[ -n "$MSG" ]] || MSG="${ANSWER:-Mise à jour}"
if [[ "$(pending_status)" != "$STATUS_BEFORE" ]]; then
  fail_ship "Fichiers changés pendant la confirmation"
fi

OUT=""
if ! OUT="$(git -C "$REPO" add -A 2>&1)"; then
  fail_ship "$OUT"
fi

if ! git -C "$REPO" diff --cached --quiet 2>/dev/null; then
  if ! OUT="$(git -C "$REPO" commit -m "$MSG" 2>&1)"; then
    fail_ship "$OUT"
  fi
fi

if git -C "$REPO" rev-parse --abbrev-ref --symbolic-full-name "@{u}" >/dev/null 2>&1; then
  if ! OUT="$(git -C "$REPO" pull --rebase --autostash 2>&1)"; then
    git -C "$REPO" rebase --abort >/dev/null 2>&1 || true
    fail_ship "Conflit avec GitHub, rebase annulé"
  fi
  if ! OUT="$(git -C "$REPO" push 2>&1)"; then
    fail_ship "$OUT"
  fi
else
  if ! OUT="$(git -C "$REPO" push -u origin "$BRANCH" 2>&1)"; then
    fail_ship "$OUT"
  fi
fi

SHORT_HASH="$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo "ok")"
save_state true "$SHORT_HASH"
notify_user normal "Apollo — Envoyé" "$(basename "$REPO") ($BRANCH) -> $SHORT_HASH"
echo "$SHORT_HASH"
