"""Finds a real bash 3.x for the learner tests, which run the hooks and the
gh shim under it to check they parse there (no docker: a macOS /bin/bash,
or a `bash3` on PATH)."""
import shutil
import subprocess
import sys

CANDIDATES = ("bash3", "bash-3.2", "/bin/bash", "bash")
SKIP_REASON = ("no bash 3.x found (looked for %s); put one on PATH as "
               "`bash3` to run this test" % ", ".join(CANDIDATES))


def find_bash3():
    for name in CANDIDATES:
        path = shutil.which(name)
        if not path:
            continue
        out = subprocess.run([path, "-c", "echo ${BASH_VERSINFO[0]}"],
                             text=True, capture_output=True).stdout.strip()
        if out == "3":
            return path
    print("learner tests: " + SKIP_REASON, file=sys.stderr)
    return None


BASH3 = find_bash3()
