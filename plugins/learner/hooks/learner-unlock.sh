#!/usr/bin/env bash
# Claude Code hook: let the owner unlock .claude/learner-paths for a session.
#
#   UserPromptSubmit -> a prompt that is exactly `unlock learner paths`
#   unlocks them for this session; one that is exactly `lock learner paths`
#   locks them again.
#   SessionStart (startup, resume) and SessionEnd -> lock them, so a new or
#   resumed session starts locked and no unlock outlives its session.
#
# A project without .claude/learner-paths has nothing to unlock: the hook
# does nothing there. The unlock is a marker file named after the session
# id; the guard (guard-learner-code.sh) lets edits through while it exists.
# The whole prompt must be the phrase: a prompt that only contains it, such
# as a note or event wrapped around it, never matches. Agents never create
# the marker, and a prompt with an agent_id (one sent to a subagent or a
# teammate) never unlocks. Claude Code gives no field that tells a typed
# prompt from a scheduled-task, /loop or cross-session one; the README's
# Guard limits says so.

set -uo pipefail

[ -f "${CLAUDE_PROJECT_DIR:-.}/.claude/learner-paths" ] || exit 0
if ! command -v jq >/dev/null 2>&1; then
  exit 0
fi

input="$(cat 2>/dev/null || true)"
session="$(printf '%s' "$input" | jq -r '.session_id // empty')"
event="$(printf '%s' "$input" | jq -r '.hook_event_name // empty')"
[ -n "$session" ] || exit 0
case "$session" in *[!A-Za-z0-9_-]*) exit 0 ;; esac

dir="${TMPDIR:-/tmp}/claude-learner-unlock"
marker="$dir/$session"

case "$event" in
  SessionStart | SessionEnd)
    rm -f "$marker"
    exit 0
    ;;
esac

# The whole prompt, trimmed and in lower case, must be the phrase.
prompt="$(printf '%s' "$input" | jq -r '.prompt // empty' \
  | tr '[:upper:]' '[:lower:]' | tr -s '[:space:]' ' ' \
  | sed -e 's/^ //' -e 's/ $//')"

case "$prompt" in
  'lock learner paths')
    rm -f "$marker"
    echo "The owner locked .claude/learner-paths again for this session."
    ;;
  'unlock learner paths')
    if [ -n "$(printf '%s' "$input" | jq -r '.agent_id // empty')" ]; then
      echo "A prompt to a subagent or teammate does not unlock" \
        ".claude/learner-paths; only the owner's message in the main" \
        "conversation does."
      exit 0
    fi
    mkdir -p "$dir" && touch "$marker"
    echo "The owner unlocked .claude/learner-paths for this session. Edit" \
      "those files only within the task the owner gave, and say in the PR" \
      "body which of them changed."
    ;;
esac
exit 0
