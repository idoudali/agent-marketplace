#!/usr/bin/env bash
# Print the shared rules into the session context.
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
printf 'House rules (apply in every repo; a repo'"'"'s own AGENTS.md may add to them):\n'
cat "$dir/rules.md"
