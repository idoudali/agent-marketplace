# Sourced by the guard hooks and the gh shim: refuse (exit 2) on bash older
# than 4.3. They use bash 4 features (`shopt -s globstar`, `${var^^}`,
# `unset 'norm[-1]'`); on macOS's /bin/bash 3.2 a hook would stop on the first
# one with status 1, which Claude Code reads as "let it through", so a guard
# would fail open. Exit 2 fails closed. This file must parse under bash 3.2.
#
# LEARNER_TEST_BASH_VERSION (`major.minor`) stands in for the running bash's
# version; the tests set it, nothing else should.
bash_version="${LEARNER_TEST_BASH_VERSION:-${BASH_VERSINFO[0]}.${BASH_VERSINFO[1]}}"
bash_major="${bash_version%%.*}"
bash_minor="${bash_version#*.}"
if [ "$bash_major" -lt 4 ] || { [ "$bash_major" -eq 4 ] && [ "$bash_minor" -lt 3 ]; }; then
  echo "Blocked: the learner plugin's hooks need bash 4.3 or later on PATH;" \
    "this is bash $bash_version. On macOS, install it with Homebrew" \
    "(brew install bash) and put it ahead of /bin/bash on PATH." >&2
  exit 2
fi
unset bash_version bash_major bash_minor
