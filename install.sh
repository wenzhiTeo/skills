#!/usr/bin/env bash
# Install the skills in this repository for your coding agent.
#
#   ./install.sh                          link every skill into ~/.claude/skills
#   ./install.sh db-query api-doc         only these skills
#   ./install.sh --target codebuddy       claude (default), codebuddy or codex
#   ./install.sh --dir <folder>           any other skills folder
#   ./install.sh --copy                   copy instead of link (links update with "git pull")
#   ./install.sh --uninstall [skill...]   remove links that point to this repository
#   ./install.sh --check                  show which optional tools are installed
#
# Existing files are never overwritten.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd -P)"
SRC="$ROOT/skills"
DEST="$HOME/.claude/skills"
MODE=link
NAMES=()

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; }

check_tools() {
  local line tool why
  while IFS='|' read -r tool why; do
    if command -v "$tool" >/dev/null 2>&1; then line="ok     "; else line="missing"; fi
    printf '  %s  %-15s %s\n' "$line" "$tool" "$why"
  done <<'TOOLS'
python3|all scripts (3.9 or newer)
uv|db-query, opinion-db-query, cls-alert-check (installs Python packages on demand)
node|cls-alert-check, api-test-cases
npx|api-test-cases (runs Newman)
bq|db-query and opinion-db-query, only for BigQuery
go|trace-diagnosis, only for the load test
playwright-cli|wecom-sheet-fill
TOOLS
}

while [ $# -gt 0 ]; do
  case "$1" in
    --target)
      case "${2:-}" in
        claude|codebuddy|codex) DEST="$HOME/.$2/skills" ;;
        *) echo "Unknown target: ${2:-}. Use claude, codebuddy or codex, or --dir <folder>." >&2; exit 1 ;;
      esac
      shift 2 ;;
    --dir) [ -n "${2:-}" ] || { echo "--dir needs a folder" >&2; exit 1; }; DEST="$2"; shift 2 ;;
    --copy) MODE=copy; shift ;;
    --uninstall) MODE=uninstall; shift ;;
    --check) check_tools; exit 0 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
    *) NAMES+=("$1"); shift ;;
  esac
done

if [ ${#NAMES[@]} -eq 0 ]; then
  for d in "$SRC"/*/; do NAMES+=("$(basename "$d")"); done
fi
for n in "${NAMES[@]}"; do
  [ -f "$SRC/$n/SKILL.md" ] || { echo "No such skill: $n" >&2; exit 1; }
done

mkdir -p "$DEST"
skipped=0
for n in "${NAMES[@]}"; do
  to="$DEST/$n"
  if [ "$MODE" = uninstall ]; then
    if [ -L "$to" ] && [ "$(readlink "$to")" = "$SRC/$n" ]; then rm "$to"; echo "removed  $n"; fi
  elif [ -L "$to" ] && [ "$(readlink "$to")" = "$SRC/$n" ]; then
    echo "ok       $n (already linked)"
  elif [ -e "$to" ] || [ -L "$to" ]; then
    echo "skipped  $n ($to already exists)"; skipped=1
  elif [ "$MODE" = copy ]; then
    cp -R "$SRC/$n" "$to"; echo "copied   $n"
  else
    ln -s "$SRC/$n" "$to"; echo "linked   $n"
  fi
done
[ "$MODE" = uninstall ] && exit 0

echo
echo "Installed in $DEST. Restart your agent to load the skills."
[ "$skipped" = 0 ] || echo "Some skills were skipped: move the existing folder away and run this again."
echo "Optional tools (each skill only needs its own):"
check_tools
