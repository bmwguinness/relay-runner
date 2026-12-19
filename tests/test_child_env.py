"""Offline relay child-environment contract (Python 3, Bash and env only)."""
import os
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
DROP = set("""
GITHUB_ENV GITHUB_OUTPUT GITHUB_PATH GITHUB_STATE GITHUB_STEP_SUMMARY
ACTIONS_RUNTIME_TOKEN ACTIONS_RUNTIME_URL ACTIONS_RESULTS_URL ACTIONS_CACHE_URL
ACTIONS_ID_TOKEN_REQUEST_TOKEN ACTIONS_ID_TOKEN_REQUEST_URL GITHUB_TOKEN GH_TOKEN
""".split())
KEEP = {
    "GITHUB_RUN_ID": "101",
    "GITHUB_RUN_ATTEMPT": "2",
    "WORKER_INDEX": "3",
    "SERVICE_URL": "https://example.invalid",
    "SERVICE_CREDENTIAL": "fixture",
    "PROVIDER_CREDENTIAL": "fixture",
    "REQUEST_PACING": "on",
}


class ChildEnvironmentContract(unittest.TestCase):
    def test_author_and_review_filter_both_python_children(self):
        for role in ("author", "review"):
            with self.subTest(role=role):
                source = (WORKFLOWS / (role + ".yml")).read_text()
                definitions = re.findall(r"(?m)^\s*relay_child_unset=\(([^()]*)\)", source)
                self.assertEqual(len(definitions), 1)
                definition = definitions[0]
                args = shlex.split(definition)
                self.assertEqual(args[::2], ["-u"] * len(DROP))
                self.assertEqual(set(args[1::2]), DROP)
                lookup = [line for line in source.splitlines() if "keep=$(cd" in line]
                worker = [line for line in source.splitlines() if '-B -m ' in line]
                self.assertEqual(len(lookup), 1)
                self.assertEqual(len(worker), 1)
                self.assertIn('env "${relay_child_unset[@]}" "$d/venv/bin/python"', lookup[0])
                self.assertIn('env "${relay_child_unset[@]}" "${drop[@]}" "$d/venv/bin/python"', worker[0])
                # Use the real Bash declaration with a harmless child. The worker's existing per-lane
                # filter composes with the shared filter; the lookup child gets no additional filter.
                shim = (
                    "set -eu\nrelay_child_unset=(" + definition + ")\n"
                    'env "${relay_child_unset[@]}" "$1" -I -c "$2"\n'
                    'env "${relay_child_unset[@]}" -u UNUSED_PROVIDER_KEY "$1" -I -c "$3"\n'
                    'test "$GITHUB_OUTPUT" = fixture\n'
                )
                check = (
                    "import os\n"
                    f"assert not (set({sorted(DROP)!r}) & os.environ.keys())\n"
                    f"assert all(os.environ.get(k) == v for k, v in {KEEP!r}.items())\n"
                )
                done = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-c", shim, "fixture", sys.executable,
                     check + 'assert "UNUSED_PROVIDER_KEY" in os.environ\n',
                     check + 'assert "UNUSED_PROVIDER_KEY" not in os.environ\n'],
                    env={"PATH": os.defpath, **dict.fromkeys(DROP, "fixture"), **KEEP,
                         "UNUSED_PROVIDER_KEY": "fixture"},
                    capture_output=True, text=True, timeout=10, check=False,
                )
                self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
