#!/usr/bin/env bash
# Squash each of these layers of a stack into one commit, move the layers above
# onto them, push the stack, and comment on each PR which commits it replaced.
# Run it in the stack's worktree.
#
#   squash_layers.sh --repo <owner/name> --base <default branch>
#                    --messages <folder> [--above <branch>]... <branch>:<pr>...
#
# <branch>:<pr>   the layers to squash, the bottom one first
# --above         a layer above them, which keeps its commits: give every one,
#                 the lowest first
# --messages      holds the message of each layer, <branch>.txt with each / of
#                 the branch as -, and gets the comment of each PR, <pr>.note
# --owner-skips-record <pr>
#                 go on when the review record of this PR does not allow a
#                 squash: only on the owner's word for it
#
# It stops at the first failure. The old commits of each squashed layer stay on
# <branch>-before-squash.
set -euo pipefail

usage() { sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p;}' "$0"; }
skills=$(cd "$(dirname "$0")/.." && pwd)
repo='' base='' messages='' skip=' ' above=() layers=()
while [ $# -gt 0 ]; do
  case $1 in
    --help | -h) usage; exit 0 ;;
    --repo | --base | --messages | --above | --owner-skips-record)
      [ $# -gt 1 ] || { echo "$1 needs a value" >&2; exit 2; }
      case $1 in
        --above) above+=("$2") ;;
        --owner-skips-record) skip+="$2 " ;;
        *) printf -v "${1#--}" %s "$2" ;;
      esac
      shift 2 ;;
    *)
      [[ $1 =~ ^[^-:][^:]*:[0-9]+$ ]] ||
        { echo "not <branch>:<pr>: $1" >&2; exit 2; }
      layers+=("$1"); shift ;;
  esac
done
if [ -z "$repo" ] || [ -z "$base" ] || [ -z "$messages" ] ||
   [ ${#layers[@]} = 0 ]; then
  usage >&2; exit 2
fi
message() { echo "$messages/${1//\//-}.txt"; }
branches=("${layers[@]%:*}")
# An empty array is an error under `set -u` in the bash of macOS.
every=("${branches[@]}" ${above[@]+"${above[@]}"})
highest=${branches[${#branches[@]} - 1]}
top=${every[${#every[@]} - 1]}

for pair in "${layers[@]}"; do
  if [ ! -r "$(message "${pair%:*}")" ]; then
    echo "no message in $(message "${pair%:*}")"; exit 1
  fi
  python3 "$skills/address-pr-comments/squash_ready.py" \
    --repo "$repo" --pr "${pair##*:}" ||
    [[ $? = [34] && $skip = *" ${pair##*:} "* ]]  # 3 and 4: the record
done
git fetch origin
for layer in "${every[@]}"; do  # the push moves them all
  if git show-ref --verify -q "refs/heads/$layer-before-squash"; then
    echo "a backup of $layer is left from an earlier run"; exit 1
  fi
  if ! git merge-base --is-ancestor "origin/$layer" "$layer"; then
    echo "origin/$layer is missing or has commits $layer lacks"; exit 1
  fi
done
pushed=$(git rev-parse "${every[@]/#/origin/}")

git switch --detach
below=$(git merge-base "origin/$base" "${branches[0]}")
was=$below
for pair in "${layers[@]}"; do
  layer=${pair%:*}
  git branch "$layer-before-squash" "$layer"
  tip=$(git commit-tree "$layer^{tree}" -p "$below" -F "$(message "$layer")")
  git branch -f "$layer" "$tip"
  git diff --exit-code --stat "$layer-before-squash" "$layer"
  old=$(git log --format=%h "$was..$layer-before-squash" | tr '\n' ' ')
  echo "Squashed into $(git rev-parse --short "$tip"). Replaced: $old" |
    tee "$messages/${pair##*:}.note"
  below=$layer was=$layer-before-squash
done
if [ "$top" != "$highest" ]; then
  git rebase --update-refs --onto "$highest" "$highest-before-squash" "$top"
fi
git switch "$highest"  # `gh stack push` needs a branch of the stack
# `gh stack push` sets its own lease, which does not know the check above.
git fetch origin
if [ "$(git rev-parse "${every[@]/#/origin/}")" != "$pushed" ]; then
  echo "someone pushed to a layer meanwhile; nothing is pushed"; exit 1
fi
gh stack push
for pair in "${layers[@]}"; do
  gh api "repos/$repo/issues/${pair##*:}/comments" \
    -F body=@"$messages/${pair##*:}.note"
done
