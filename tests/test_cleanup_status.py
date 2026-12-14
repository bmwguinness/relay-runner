"""Exercise cleanup's inline script without contacting any service."""
import contextlib
import io
import json
import os
import re
import subprocess
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "cleanup.yml"
OLD = "2000-01-01T00:00:00Z"
REPO_PATH = "/repos/sample/relay-fixture/actions"


class CleanupStatusContract(unittest.TestCase):
    def test_reports_existing_delete_failures_and_fails_run(self):
        scripts = re.findall(r"(?ms)^[ \t]+python3 - <<'PY'\n(.*?)^[ \t]+PY[ \t]*$", WORKFLOW.read_text())
        self.assertEqual(len(scripts), 1)
        script = compile(textwrap.dedent(scripts[0]), str(WORKFLOW), "exec")

        for run_status, art_status in ((204, 204), (403, 204), (204, 503), (403, 503)):
            with self.subTest(run_status=run_status, artifact_status=art_status):
                to_delete = {
                    f"{REPO_PATH}/runs/11": run_status,
                    f"{REPO_PATH}/artifacts/22": art_status,
                }
                delete_calls = []
                deleted = set()

                def fake_gh(args, *, capture_output, text, timeout):
                    self.assertEqual(args[:3], ["gh", "api", "-X"])
                    self.assertTrue(capture_output and text)
                    self.assertEqual(timeout, 30)
                    method, url = args[3:]
                    if method == "DELETE":
                        delete_calls.append(url)
                        status = to_delete[url]
                        if status == 204:
                            deleted.add(url)
                            return subprocess.CompletedProcess(args, 0, "", "")
                        return subprocess.CompletedProcess(args, 1, "", f"mock HTTP {status}")
                    self.assertEqual(method, "GET")
                    if url.startswith(f"{REPO_PATH}/runs?"):
                        path = f"{REPO_PATH}/runs/11"
                        payload = {"workflow_runs": [] if path in deleted else [
                            {"id": 11, "status": "completed", "created_at": OLD}
                        ]}
                    elif url.startswith(f"{REPO_PATH}/artifacts?"):
                        path = f"{REPO_PATH}/artifacts/22"
                        payload = {"artifacts": [] if path in deleted else [
                            {"id": 22, "expired": False, "created_at": OLD}
                        ]}
                    else:
                        self.fail(f"unexpected read {url}")
                    return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")

                output = io.StringIO()
                failed = (run_status != 204 or art_status != 204)
                with patch.dict(os.environ, {"REPO": "sample/relay-fixture", "SELF_RUN_ID": "33",
                                             "KEEP_HOURS_RAW": "24"}, clear=True), \
                     patch("subprocess.run", side_effect=fake_gh), contextlib.redirect_stdout(output):
                    if failed:
                        with self.assertRaises(SystemExit) as raised:
                            exec(script, {})
                        self.assertEqual(raised.exception.code, 1)
                    else:
                        exec(script, {})
                self.assertCountEqual(delete_calls, list(to_delete))
                lines = output.getvalue().splitlines()
                self.assertEqual(len(lines), 1)
                self.assertTrue(lines[0].startswith("relay cleanup: "))
                fields = dict(word.split("=", 1) for word in lines[0].split()[2:])
                self.assertEqual(fields["deleted_runs"], str(int(run_status == 204)))
                self.assertEqual(fields["failed_runs"], str(int(run_status != 204)))
                self.assertEqual(fields["deleted_artifacts"], str(int(art_status == 204)))
                self.assertEqual(fields["failed_artifacts"], str(int(art_status != 204)))
                self.assertNotIn("mock HTTP", lines[0])


if __name__ == "__main__":
    unittest.main()
