#!/usr/bin/env bash
# Squash the commits of one PR into one, push it, and comment on the PR which
# commits it replaced. Run it in the PR's worktree, with its branch checked out.
#
#   squash.sh --repo <owner/name> --pr <n> --head <branch> --base <branch>
#             --message <file>
#
# --owner-skips-record   go on when the review record does not allow a squash:
#                        only on the owner's word for this PR
#
# It stops at the first failure. The old commits stay on <branch>-before-squash.
set -euo pipefail

usage() { sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p;}' "$0"; }
here=$(cd "$(dirname "$0")" && pwd)
repo='' pr='' head='' base='' message='' skip=''
while [ $# -gt 0 ]; do
  case $1 in
    --help | -h) usage; exit 0 ;;
    --owner-skips-record) skip=yes; shift; continue ;;
    --repo | --pr | --head | --base | --message)
      [ $# -gt 1 ] || { echo "$1 needs a value" >&2; exit 2; }
      printf -v "${1#--}" %s "$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
if [ -z "$repo" ] || [ -z "$pr" ] || [ -z "$head" ] || [ -z "$base" ] ||
   [ ! -r "$message" ]; then
  usage >&2; exit 2
fi
backup=$head-before-squash

# 3 and 4 are about the record; any other failure is not the owner's to skip.
python3 "$here/squash_ready.py" --repo "$repo" --pr "$pr" ||
  [[ $?$skip = [34]yes ]]
if git show-ref --verify -q "refs/heads/$backup"; then
  echo "a backup is left from an earlier run: $backup"; exit 1
fi
git fetch origin
pushed=$(git rev-parse "origin/$head")
if ! git merge-base --is-ancestor "$pushed" HEAD; then
  echo "origin/$head has commits this branch lacks"; exit 1
fi
old=$(git log --format=%h "origin/$base..HEAD" | tr '\n' ' ')
git branch "$backup"
git reset --soft "$(git merge-base HEAD "origin/$base")"
git commit -F "$message"
# A commit hook can change files that nobody reviewed.
git diff --exit-code --stat "$backup" HEAD
note="Squashed into $(git rev-parse --short HEAD). Replaced: $old"
echo "$note"
# The lease refuses the push when someone pushed since the check above.
git push --force-with-lease="$head:$pushed" origin "HEAD:$head"
gh api "repos/$repo/issues/$pr/comments" -f body="$note"
