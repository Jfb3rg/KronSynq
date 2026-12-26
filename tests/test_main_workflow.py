"""Publiceringsspärrar med lokal attrapp för Docker och GitHub."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MainWorkflow(unittest.TestCase):
    def run_job(self, **overrides):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            env = {
                "PATH": folder + ":/usr/bin:/bin",
                "TMPDIR": folder,
                "IMAGE": "test",
                "TAG": "v1.0.1",
                "GITHUB_REF": "refs/heads/main",
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_SHA": "prov",
                "GITHUB_ACTOR": "test",
                "GITHUB_REPOSITORY": "test",
                "GH_TOKEN": "test",
                "GITHUB_STEP_SUMMARY": str(root / "summary"),
                "CURRENT": "1.0.0",
                "HEAD": "prov",
            }
            env.update(overrides)
            for binary, body in {
                "git": '[[ "$1" != diff || "$HEAD" != nyare ]]',
                "docker": """
case "$1 $2" in
  'image inspect')
     if [[ "$3" == test:latest ]]; then echo "$CURRENT"
     elif [[ "$3" == test@* && "$5" == *revision* ]]; then echo "${REMOTE:-prov}"
     elif [[ "$5" == *revision* ]]; then echo prov
     else echo "${TAG#v}"; fi ;;
  'buildx imagetools')
     if [[ "$4" == test:latest || -e "$TMPDIR/pushed" || "$EXISTS" == yes ]]; then
         printf 'Digest: sha256:%064d\\n' 0
     else
         echo "${ERROR:-not found}" >&2; exit 1
     fi ;;
  'push '*) echo "$2" >> "$TMPDIR/pushed" ;;
  'inspect '*) echo samma ;;
  'login '*) cat >/dev/null ;;
  'tag '*|'--config '*) exit 0 ;;
  *) exit 2 ;;
esac""",
            }.items():
                f = root / binary
                f.write_text("#!/bin/bash\n" + body)
                f.chmod(0o700)
            r = subprocess.run(
                ["bash", str(ROOT / "tools/release/publicera-avbild.sh")],
                capture_output=True,
                text=True,
                env=env,
                check=False,
                timeout=10,
            )
            file = root / "pushed"
            return r, file.read_text().splitlines() if file.exists() else []

    def test_new_version_then_latest(self):
        r, pushes = self.run_job()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(pushes, ["test:v1.0.1", "test:latest"])

    def test_resume_after_documentation_change(self):
        r, pushes = self.run_job(EXISTS="yes", HEAD="dokumentation")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(pushes, ["test:latest"])

    def test_block_publication(self):
        for case in (
            {"TAG": "v1.0.0"},
            {"CURRENT": "1.1.0"},
            {"EXISTS": "yes", "REMOTE": "annat"},
            {"GITHUB_REF": "refs/heads/dev"},
            {"GITHUB_EVENT_NAME": "workflow_dispatch"},
            {"HEAD": "nyare"},
            {"ERROR": "timeout"},
            {"TAG": "dev"},
        ):
            with self.subTest(case=case):
                r, pushes = self.run_job(**case)
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(pushes)
