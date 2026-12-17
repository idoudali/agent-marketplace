#!/usr/bin/env bash
# Claude Code hook: keep the agent out of the code the learner writes.
#
#   PreToolUse (Write|Edit|MultiEdit|NotebookEdit) -> exit 2, with the reason
#   on stderr, when the target matches a glob in the project's
#   .claude/learner-paths. A project without that file is not guarded.
#
# The owner unlocks those paths for one session by typing a message that is
# exactly `unlock learner paths` (learner-unlock.sh records it per session
# id), or for a whole run by setting LEARNER_CLAUDE_MAY_WRITE=1 in the
# environment (AICLOS_CLAUDE_MAY_WRITE=1, its older name, still works).
# Shell edits through Bash are not caught here; the skills and the guard's
# message tell the agent not to make them.

set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-.}"
LIST="$ROOT/.claude/learner-paths"

if [ ! -f "$LIST" ] || [ "${LEARNER_CLAUDE_MAY_WRITE:-0}" = "1" ] ||
  [ "${AICLOS_CLAUDE_MAY_WRITE:-0}" = "1" ]; then
  exit 0
fi
# shellcheck source=require-bash.sh disable=SC1091
source "$(dirname "$0")/require-bash.sh"
if ! command -v jq >/dev/null 2>&1; then
  echo "guard-learner-code: jq not found; install it to guard .claude/learner-paths" >&2
  exit 0
fi

input="$(cat 2>/dev/null || true)"
path="$(printf '%s' "$input" \
  | jq -r '.tool_input.file_path // .tool_input.notebook_path // empty')"
[ -n "$path" ] || exit 0

# Only the owner's prompt creates the unlock marker; an edit tool never may.
unlock_dir="${TMPDIR:-/tmp}/claude-learner-unlock"
case "$path" in
  *claude-learner-unlock*)
    echo "Blocked: only the owner unlocks the learner paths, by typing a" \
      "message that is exactly 'unlock learner paths'." >&2
    exit 2
    ;;
esac
session="$(printf '%s' "$input" | jq -r '.session_id // empty')"
case "$session" in
  '' | *[!A-Za-z0-9_-]*) ;;
  *) [ -f "$unlock_dir/$session" ] && exit 0 ;;
esac

# Make the path relative to the repo root. Windows paths use backslashes and
# a drive letter that `pwd` does not match, so the globs are also tried after
# any leading directories below.
path="${path//\\//}"
# Drop empty and `.` segments and resolve `..`, so no other spelling of a
# learner path (`a//b`, `a/./b`, `a/x/../b`) gets past the globs.
IFS=/ read -ra parts <<<"$path"
norm=()
for part in "${parts[@]}"; do
  case "$part" in
    '' | .) ;;
    ..) [ ${#norm[@]} -eq 0 ] || unset 'norm[-1]' ;;
    *) norm+=("$part") ;;
  esac
done
lead=""
[[ $path == /* ]] && lead=/
printf -v path '%s/' "${norm[@]}"
path="$lead${path%/}"
root_abs="$(cd "$ROOT" && pwd)"
rel="${path#"$root_abs"/}"
# The list itself: an emptied list would turn the guard off.
case "$rel" in
  .claude/learner-paths | */.claude/learner-paths)
    echo "Blocked: .claude/learner-paths is the owner's to change; only" \
      "the owner unlocks it, by typing a message that is exactly" \
      "'unlock learner paths'." >&2
    exit 2
    ;;
esac

shopt -s globstar extglob
# A line starting with `!` is an exception: a path it matches stays open even
# when another glob lists it. Exceptions are checked first, so their order in
# the file does not matter.
while IFS= read -r glob; do
  glob="${glob%$'\r'}"
  case "$glob" in '!'*) glob="${glob#!}" ;; *) continue ;; esac
  # shellcheck disable=SC2053 # the glob must stay unquoted to match
  if [[ "$rel" == $glob || "$rel" == */$glob ]]; then
    exit 0
  fi
done <"$LIST"
while IFS= read -r glob; do
  glob="${glob%$'\r'}" # a Windows checkout may give the list CRLF endings
  case "$glob" in '' | \#* | '!'*) continue ;; esac
  # shellcheck disable=SC2053 # the glob must stay unquoted to match
  if [[ "$rel" == $glob || "$rel" == */$glob ]]; then
    {
      echo "Blocked: $rel is on the learner's track (see .claude/learner-paths)."
      echo "Give feedback and hints there, not code: use /learner:rust-review"
      echo "or /learner:rust-hint and describe the change instead. Do not edit"
      echo "it through Bash either. Only the owner can unlock these paths for"
      echo "this session, by typing a message that is exactly"
      echo "'unlock learner paths'. Ask them; do not route around this guard."
    } >&2
    exit 2
  fi
done <"$LIST"
exit 0
