# Sourced by the guard hooks and the gh shim: refuse (exit 2) on bash older
# than 4.3. They use bash 4 features (`shopt -s globstar`, `${var^^}`,
# `unset 'norm[-1]'`); on macOS's /bin/bash 3.2 a hook would stop on the first
# one with status 1, which Claude Code reads as "let it through", so a guard
# would fail open. Exit 2 fails closed. This file must parse under bash 3.2.
#
# LEARNER_TEST_BASH_VERSION (`major.minor`) is for the tests: it replaces the
# running bash's version only when it is well formed and lower, so it can
# make the check stricter but never skip it.

# learner_bash_version REAL_MAJOR REAL_MINOR OVERRIDE: the version to check.
learner_bash_version() {
  local major minor
  case "$3" in
    [0-9].[0-9]* | [0-9][0-9].[0-9]*)
      major="${3%%.*}"
      minor="${3#*.}"
      case "$major$minor" in
        *[!0-9]*) ;;
        *)
          if [ "$major" -lt "$1" ] ||
            { [ "$major" -eq "$1" ] && [ "$minor" -lt "$2" ]; }; then
            echo "$major.$minor"
            return
          fi
          ;;
      esac
      ;;
  esac
  echo "$1.$2"
}
bash_version="$(learner_bash_version "${BASH_VERSINFO[0]}" "${BASH_VERSINFO[1]}" \
  "${LEARNER_TEST_BASH_VERSION:-}")"
bash_major="${bash_version%%.*}"
bash_minor="${bash_version#*.}"
if [ "$bash_major" -lt 4 ] || { [ "$bash_major" -eq 4 ] && [ "$bash_minor" -lt 3 ]; }; then
  echo "Blocked: the learner plugin's hooks need bash 4.3 or later on PATH;" \
    "this is bash $bash_version. On macOS, install it with Homebrew" \
    "(brew install bash) and put it ahead of /bin/bash on PATH." >&2
  exit 2
fi
unset bash_version bash_major bash_minor
