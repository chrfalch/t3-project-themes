#!/usr/bin/env bash
# Build the theme from a config, publish it as T3 Code's environment theme on THIS
# machine, verify it is live and identical to the build, then delete the temp file.
#
#   publish.sh [--dry-run] [CONFIG]
#
# CONFIG defaults to $T3_PROJECT_THEMES_CONFIG or ~/.config/t3-project-themes/config.json.
# --dry-run builds and checks only, and says whether the build differs from what is installed.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DRY=0
if [[ "${1:-}" == "--dry-run" ]]; then DRY=1; shift; fi
CONFIG="${1:-${T3_PROJECT_THEMES_CONFIG:-$HOME/.config/t3-project-themes/config.json}}"
[[ -f "$CONFIG" ]] || { echo "No config at $CONFIG (copy examples/config.example.json there)" >&2; exit 1; }
command -v t3 >/dev/null || { echo "The t3 CLI is not on PATH" >&2; exit 1; }

ID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("themeId","project-accents"))' "$CONFIG")"
T3_HOME="${T3CODE_HOME:-$HOME/.t3}"
INSTALLED="$T3_HOME/userdata/themes/$ID.json"
TMP="$(mktemp -d)"
OUT="$TMP/$ID.json"
trap 'rm -rf "$TMP"' EXIT

python3 "$HERE/t3theme.py" "$CONFIG" "$OUT"

same() {
  [[ -f "$INSTALLED" ]] && python3 - "$OUT" "$INSTALLED" <<'EOF'
import json, sys
a, b = (json.load(open(p)) for p in sys.argv[1:3])
sys.exit(0 if a == b else 1)
EOF
}

if (( DRY )); then
  if same; then echo "Dry run: build is identical to the installed theme."
  else echo "Dry run: build differs from the installed theme (nothing published)."; fi
  exit 0
fi

t3 theme set --id "$ID" "$OUT"
SHOW="$(t3 theme show)"
echo "$SHOW"
grep -q "Environment theme: \"$ID\"" <<<"$SHOW" || { echo "ERROR: \"$ID\" is not the active theme" >&2; exit 1; }
same || { echo "ERROR: installed theme at $INSTALLED does not match the build" >&2; exit 1; }
echo "Verified: \"$ID\" is active and matches the build."
