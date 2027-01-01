#!/usr/bin/env bash
# Mark an issue as taken: push its agent branch with an empty commit.
#
#   mark_issue.sh --issue <n> --branch <branch> --agent <agent ID> --from <ref>
#   mark_issue.sh --issue <n> --branch <branch> --agent <agent ID> --heartbeat
#
# --from        what the branch starts from; the push is refused when the
#               branch is already on the remote
# --heartbeat   add an empty commit to the branch instead: the work is live
set -euo pipefail

usage() { sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p;}' "$0"; }
issue='' branch='' agent='' from='' heartbeat=''
while [ $# -gt 0 ]; do
  case $1 in
    --help | -h) usage; exit 0 ;;
    --heartbeat) heartbeat=yes; shift ;;
    --issue | --branch | --agent | --from)
      [ $# -gt 1 ] || { echo "$1 needs a value" >&2; exit 2; }
      printf -v "${1#--}" %s "$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
# One of --from and --heartbeat, not both.
if [ -z "$issue" ] || [ -z "$branch" ] || [ -z "$agent" ] ||
   [ "${from:+x}" = "${heartbeat:+x}" ]; then
  usage >&2; exit 2
fi

git fetch origin
# The agent ID and the time keep the commits of two agents apart: a push of the
# same commit again would pass as "up to date".
stamp="#$issue ($agent, $(date -u +%Y-%m-%dT%H:%M:%S.%NZ))"
if [ -n "$heartbeat" ]; then
  mark=$(git commit-tree "origin/$branch^{tree}" -p "origin/$branch" \
    -m "chore: continue $stamp")
  # The lease refuses a branch that was deleted, or moved, since the fetch.
  git push origin "$mark:refs/heads/$branch" \
    --force-with-lease="refs/heads/$branch:$(git rev-parse "$mark^")"
else
  mark=$(git commit-tree "$from^{tree}" -p "$from" -m "chore: start $stamp")
  # The empty lease means "the branch must not exist". Without it, the push
  # would pass as a fast-forward of the other agent's branch.
  git push origin "$mark:refs/heads/$branch" \
    --force-with-lease="refs/heads/$branch:"
fi
