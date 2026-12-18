#!/usr/bin/env bash
# Claude Code hook: an agent never approves a pull request.
#
#   PreToolUse (Bash, GitHub MCP tools) -> exit 2, with the reason on stderr,
#   when the call would post an approving review.
#
# Approving is the owner's call: on the owner's own PR GitHub rejects the
# approval anyway, and on someone else's PR it would speak for the owner.
# Either way the review goes up as a comment that says whether it would
# approve. It runs in every repo the plugin is enabled in, with or without
# .claude/learner-paths.
#
# It reads the command's text, so it is a backstop: the gh shim in the
# plugin's bin/ checks the real arguments of every gh the Bash tool runs by
# name.

# shellcheck disable=SC2154 # approve_event and no_approval: approval-rule.sh
set -uo pipefail

# shellcheck source=require-bash.sh disable=SC1091
source "$(dirname "$0")/require-bash.sh"

# shellcheck source=approval-rule.sh disable=SC1091
source "$(dirname "$0")/approval-rule.sh"

if ! command -v jq >/dev/null 2>&1; then
  echo "guard-approval: jq not found; install it to guard PR approvals" >&2
  exit 0
fi

input="$(cat 2>/dev/null || true)"
tool="$(printf '%s' "$input" | jq -r '.tool_name // empty')"

block() {
  echo "Blocked: $no_approval" >&2
  exit 2
}

if [ "$tool" != "Bash" ]; then
  event="$(printf '%s' "$input" | jq -r '.tool_input.event // empty')"
  [ "${event^^}" = "APPROVE" ] && block
  exit 0
fi

command="$(printf '%s' "$input" | jq -r '.tool_input.command // empty')"

case "$command" in
  *"gh pr review"*)
    # Only the review's own flags count: quoted text (its body) is dropped,
    # and the match stops at a command chained after it.
    unquoted="$(sed -E "s/'[^']*'//g; s/\"[^\"]*\"//g" <<<"$command")"
    grep -Eq -- 'gh pr review[^;&|]*[[:space:]](--approve|-a)([[:space:];&|]|$)' \
      <<<"$unquoted" && block
    ;;
esac

case "$command" in
  # The REST path says /reviews; the GraphQL mutations addPullRequestReview
  # and submitPullRequestReview say PullRequestReview, unless the query is in
  # a file, so every GraphQL call is checked.
  *"gh api"*/reviews* | *"gh api"*PullRequestReview* | *"gh api graphql"*)
    [[ $command =~ $approve_event ]] && block
    # The payload can also be in a file: the --input body, or a field's
    # `@path` (`-F query=@mutation.graphql`). `-` is stdin, whose heredoc is
    # in the command and was checked above. A file it cannot read, such as a
    # path in a variable or relative to an earlier cd, is left to the gh shim,
    # which sees the real path.
    file_ref="(--input[[:space:]=]+|=@)[\"']?([^\"'[:space:]]+)"
    rest=$command
    while [[ $rest =~ $file_ref ]]; do
      file=${BASH_REMATCH[2]}
      rest=${rest#*"${BASH_REMATCH[0]}"}
      [ "$file" != "-" ] && [ -r "$file" ] || continue
      grep -Eq -- "$approve_event" "$file" && block
    done
    ;;
esac

exit 0
