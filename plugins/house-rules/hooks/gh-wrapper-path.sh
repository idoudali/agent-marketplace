#!/usr/bin/env bash
# Claude Code hook: puts the plugin's bin/ first on PATH for the Bash tool, so
# its gh wrapper sees every gh call an agent makes, and names the session for
# the wrapper's count of repeated reads.
#
#   SessionStart -> appends to $CLAUDE_ENV_FILE, which Claude Code sources
#   before each Bash tool command: a PATH export that adds the directory only
#   once, however many times the session starts, resumes or is cleared, and
#   HOUSE_RULES_GH_SESSION, the session_id from the hook's input. The owner's
#   own shell is untouched.
set -euo pipefail

[ -n "${CLAUDE_ENV_FILE:-}" ] || exit 0
bin_dir="$(cd "$(dirname "$0")/../bin" && pwd)"
# house-rules' attribution guard already needs python3.
session="$(python3 -c 'import json, sys; print(json.load(sys.stdin).get("session_id") or "")' 2>/dev/null || true)"
{
  # shellcheck disable=SC2016 # $PATH expands when Claude Code sources the file.
  printf 'case ":$PATH:" in *:%q:*) ;; *) export PATH=%q:"$PATH" ;; esac\n' \
    "$bin_dir" "$bin_dir"
  [ -z "$session" ] || printf 'export HOUSE_RULES_GH_SESSION=%q\n' "$session"
} >>"$CLAUDE_ENV_FILE"
