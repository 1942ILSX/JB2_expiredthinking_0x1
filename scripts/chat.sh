#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PROJECT_DIR="$(pwd)"

usage() {
  echo 'Usage: ./scripts/chat.sh [--dataset NAME] [codex | claude | --check]'
}

if [ "${1:-}" = "--dataset" ]; then
  if [ "$#" -lt 2 ]; then usage >&2; exit 2; fi
  case "$2" in ""|.*|*[!a-zA-Z0-9_.-]*) echo 'Invalid dataset name.' >&2; exit 2 ;; esac
  JBROWSE_DATASET="$PROJECT_DIR/datasets/$2"
  if [ ! -f "$JBROWSE_DATASET/dataset.json" ]; then
    echo "Dataset '$2' is missing. Import it with scripts/import_dataset.py first." >&2; exit 2
  fi
  export JBROWSE_DATASET
  shift 2
fi
if [ "$#" -gt 1 ]; then usage >&2; exit 2; fi
client=${1:-}
case "$client" in
  --help|-h) usage; exit 0 ;;
  codex|claude|--check) ;;
  "")
    client=codex
    if [ -t 0 ]; then
      while :; do
        printf 'Choose a chat client:\n  1) Codex (default)\n  2) Claude Code\nSelection [1]: ' >&2
        IFS= read -r choice || exit 0
        case "$choice" in
          ""|1|codex) client=codex; break ;;
          2|claude) client=claude; break ;;
          *) echo 'Enter 1 for Codex or 2 for Claude Code.' >&2 ;;
        esac
      done
    fi ;;
  *) usage >&2; exit 2 ;;
esac

if [ "$client" != "--check" ] && ! command -v "$client" >/dev/null 2>&1; then
  echo "Cannot find '$client' on PATH. Install the selected CLI or choose the other client." >&2
  exit 127
fi
if [ ! -x .venv/bin/python ]; then
  echo "The project Python environment is missing. See README.md for setup." >&2
  exit 1
fi
config="$PROJECT_DIR/mcp-config.json"
if [ -n "${JBROWSE_DATASET:-}" ]; then
  JBROWSE_DEMO_URL=$(.venv/bin/python -m jbrowse_demo.dataset)
  export JBROWSE_DEMO_URL
  config="$JBROWSE_DATASET/mcp-config.json"
  echo "JBrowse session: $JBROWSE_DATASET/session.jbrowse" >&2
fi
.venv/bin/python scripts/ensure_backend.py
if [ "$client" = "--check" ]; then
  exec .venv/bin/python scripts/call_tool.py --check
fi

prompt='Call get_context on jbrowse_demo, report the assembly, samples, and JBrowse connection status, then wait for my question.'
if [ "$client" = "claude" ]; then
  exec claude --mcp-config "$config" -- "$prompt"
fi
if [ -n "${JBROWSE_DATASET:-}" ]; then
  set -- -c "mcp_servers.jbrowse_demo.env.JBROWSE_DEMO_URL=\"$JBROWSE_DEMO_URL\""
else
  set --
fi
exec codex -C "$PROJECT_DIR" \
  -c "mcp_servers.jbrowse_demo.command=\"$PROJECT_DIR/.venv/bin/python\"" \
  -c 'mcp_servers.jbrowse_demo.args=["-m","jbrowse_demo.mcp_server"]' \
  -c "mcp_servers.jbrowse_demo.cwd=\"$PROJECT_DIR\"" \
  "$@" "$prompt"
