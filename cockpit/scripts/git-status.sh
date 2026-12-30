#!/usr/bin/env bash
set -euo pipefail

CONFIG_FILE="${APOLLO_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/apollo/config.json}"
[[ -f "$CONFIG_FILE" ]] || CONFIG_FILE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../config.example.json"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/cockpit"
SHIP_STATE="$CACHE_DIR/ship-state.json"

if [[ ! -f "$CONFIG_FILE" ]]; then
  jq -n '{repos: [], summary: {total: 0, dirty: 0, blocked: 0, status: "warn"}, error: "config.json introuvable"}'
  exit 0
fi

PROTECTED_JSON="$(jq -c '.git.protected_branches // ["main","master"]' "$CONFIG_FILE")"
NOW_TS="$(date +%s)"

discover_repos() {
  local entry
  while IFS= read -r entry; do
    [[ -z "$entry" ]] && continue
    entry="${entry/#\~/$HOME}"
    if [[ -e "$entry/.git" ]] && git -C "$entry" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      printf '%s\n' "$entry"
    elif [[ -d "$entry" ]]; then
      local found=0
      while IFS= read -r sub; do
        if [[ -e "$sub/.git" ]]; then
          printf '%s\n' "$sub"
          found=1
        fi
      done < <(find "$entry" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sort)
      if [[ "$found" -eq 0 ]]; then
        printf 'MISSING:%s\n' "$entry"
      fi
    else
      printf 'MISSING:%s\n' "$entry"
    fi
  done < <(jq -r '.git.repos[]? // empty' "$CONFIG_FILE")
}

TMP_ITEMS="$(mktemp)"
trap 'rm -f "$TMP_ITEMS"' EXIT

while IFS= read -r repo; do
  [[ -z "$repo" ]] && continue

  if [[ "$repo" == MISSING:* ]]; then
    missing_path="${repo#MISSING:}"
    jq -n --arg name "$(basename "$missing_path")" --arg path "$missing_path" \
      '{name: $name, path: $path, branch: "-", is_protected: false, dirty: 0, ahead: 0, behind: 0, has_upstream: false, state: "missing", ship_ok: null, ship_badge: ""}' >> "$TMP_ITEMS"
    continue
  fi

  if ! git -C "$repo" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    continue
  fi

  name="$(basename "$repo")"
  branch="$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "detached")"
  if [[ "$branch" == "HEAD" ]]; then
    branch="$(git -C "$repo" rev-parse --short HEAD 2>/dev/null || echo "detached")"
  fi

  is_protected="$(jq -n --arg b "$branch" --argjson p "$PROTECTED_JSON" '($p | index($b)) != null')"

  dirty="$(git -C "$repo" status --porcelain 2>/dev/null | wc -l | tr -d ' ' || echo 0)"
  ahead=0
  behind=0
  has_upstream=false

  if git -C "$repo" rev-parse --abbrev-ref --symbolic-full-name "@{u}" >/dev/null 2>&1; then
    has_upstream=true
    counts="$(git -C "$repo" rev-list --left-right --count "@{u}...HEAD" 2>/dev/null || echo "0	0")"
    behind="$(awk '{print $1}' <<<"$counts")"
    ahead="$(awk '{print $2}' <<<"$counts")"
  elif [[ -n "$(git -C "$repo" remote 2>/dev/null)" ]] && git -C "$repo" symbolic-ref -q HEAD >/dev/null; then
    # Branche jamais envoyée : ses commits attendent aussi un push.
    ahead="$(git -C "$repo" rev-list --count HEAD --not --remotes 2>/dev/null || echo 0)"
  fi

  state="clean"
  if [[ "$ahead" -gt 0 && "$behind" -gt 0 ]]; then
    state="diverged"
  elif [[ "$behind" -gt 0 ]]; then
    state="behind"
  elif [[ "$dirty" -gt 0 ]]; then
    state="dirty"
  elif [[ "$ahead" -gt 0 ]]; then
    state="ahead"
  fi

  ship_ok="null"
  ship_badge=""
  if [[ -f "$SHIP_STATE" ]]; then
    ship_entry="$(jq -c --arg p "$repo" '.[$p] // empty' "$SHIP_STATE" 2>/dev/null || true)"
    if [[ -n "$ship_entry" ]]; then
      ship_ts="$(jq -r '.ts // 0' <<<"$ship_entry")"
      if (( NOW_TS - ship_ts < 86400 )); then
        ship_ok="$(jq -r '.ok' <<<"$ship_entry")"
        ship_badge="$(jq -r '.badge // ""' <<<"$ship_entry")"
      fi
    fi
  fi

  last="$(git -C "$repo" log -1 --invert-grep --grep='^chore: mise à jour du' --grep='^Update project$' --format='%ct%x09%s' 2>/dev/null || true)"
  last_ts="${last%%$'\t'*}"
  last_msg="${last#*$'\t'}"

  jq -n \
    --argjson last_ts "${last_ts:-0}" \
    --arg last_msg "$last_msg" \
    --arg name "$name" \
    --arg path "$repo" \
    --arg branch "$branch" \
    --argjson is_protected "$is_protected" \
    --argjson dirty "${dirty:-0}" \
    --argjson ahead "${ahead:-0}" \
    --argjson behind "${behind:-0}" \
    --argjson has_upstream "$has_upstream" \
    --arg state "$state" \
    --argjson ship_ok "$ship_ok" \
    --arg ship_badge "$ship_badge" \
    --arg id "$(printf '%s' "$repo" | sha1sum | cut -c1-12)" \
    '{id: $id, name: $name, path: $path, branch: $branch, is_protected: $is_protected, dirty: $dirty, ahead: $ahead, behind: $behind, has_upstream: $has_upstream, state: $state, ship_ok: $ship_ok, ship_badge: $ship_badge, last_ts: $last_ts, last_msg: $last_msg}' >> "$TMP_ITEMS"
done < <(discover_repos)

mkdir -p "$CACHE_DIR"
jq -s --argjson accents "$(jq -c '.accents // {}' "$CONFIG_FILE")" '
  def prio:
    if (.state == "diverged" or .state == "missing" or .ship_ok == false) then 0
    elif (.dirty > 0 or .ahead > 0 or .behind > 0) then 1
    else 2
    end;
  def accent:
    $accents[.name] // "em";
  map(. + {accent: accent}) | (sort_by([prio, .name])) as $all |
  {
    repos: $all,
    attention: [$all[] | select(prio < 2)],
    clean: [$all[] | select(prio == 2)],
    focus: ($all[0].id // ""),
    summary: {
      total: length,
      dirty: ([.[] | select(.dirty > 0 or .state == "ahead")] | length),
      blocked: ([.[] | select(.state == "diverged" or .state == "missing" or .ship_ok == false)] | length),
      clean_count: ([.[] | select(.state == "clean")] | length),
      status: (
        if ([.[] | select(.state == "diverged" or .state == "missing" or .ship_ok == false)] | length) > 0 then "blocked"
        elif ([.[] | select(.dirty > 0 or .ahead > 0 or .behind > 0)] | length) > 0 then "warn"
        else "nominal"
        end
      )
    }
  }
' "$TMP_ITEMS" | tee "$CACHE_DIR/repos.json.$$"
mv "$CACHE_DIR/repos.json.$$" "$CACHE_DIR/repos.json"
