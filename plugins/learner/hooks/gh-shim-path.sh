#!/usr/bin/env bash
# Claude Code hook: puts the plugin's bin/ first on PATH for the Bash tool, so
# its gh shim checks every gh call an agent makes for an approving review.
#
#   SessionStart -> appends a PATH export to $CLAUDE_ENV_FILE, which Claude
#   Code sources before each Bash tool command. The owner's own shell is
#   untouched. The export adds the directory only once, however many times
#   the session starts, resumes or is cleared.
set -euo pipefail

[ -n "${CLAUDE_ENV_FILE:-}" ] || exit 0
bin_dir="$(cd "$(dirname "$0")/../bin" && pwd)"
# shellcheck disable=SC2016 # $PATH expands when Claude Code sources the file.
printf 'case ":$PATH:" in *:%q:*) ;; *) export PATH=%q:"$PATH" ;; esac\n' \
  "$bin_dir" "$bin_dir" >>"$CLAUDE_ENV_FILE"
