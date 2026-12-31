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


class ReleaseWorkflow(unittest.TestCase):
    """Prova den riktiga Git-historiken i ett tillfälligt repo utan nätverk."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {
            "PATH": tmp.name + ":/usr/bin:/bin",
            "HOME": tmp.name,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_REPOSITORY": "prov/repo",
            "GITHUB_STEP_SUMMARY": tmp.name + "/resultat",
            "RUNNER_TEMP": tmp.name,
            "IMAGE": "prov",
            "TAG": "v1.2.3",
        }
        self.git("init", "-q")
        self.git("config", "user.name", "Prov")
        self.git("config", "user.email", "prov@example.invalid")
        for path in ("app/server.py", "LICENSE", "unraid/kronsynq.xml", "static/kronsynq.png"):
            file = self.root / path
            file.parent.mkdir(exist_ok=True)
            file.write_text("ursprung")
        tools = self.root / "tools/release"
        tools.mkdir(parents=True)
        (tools / "versionsinformation.sh").write_bytes(
            (ROOT / "tools/release/versionsinformation.sh").read_bytes()
        )
        self.notes = tools / "versionsinformation.md"
        self.notes.write_text("## v1.2.3\nNyhet\n## v1.2.2\nÄldre\n## Uppdatera\nGuide\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Prov")
        self.env["GITHUB_SHA"] = self.env["REVISION"] = self.git("rev-parse", "HEAD")
        self.stub("docker", """
case "$1 $2" in
  'buildx imagetools')
    n=0
    if [[ "$4" == prov:latest ]]; then n=${LATEST:-0}; fi
    printf 'Digest: sha256:%064d\\n' "$n" ;;
  'pull '*) exit 0 ;;
  'image inspect')
    if [[ "$5" == *revision* ]]; then echo "$REVISION"; else echo "${VERSION:-1.2.3}"; fi ;;
  *) exit 2 ;;
esac""")
        self.stub("gh", """
case "$*" in
  "api --method POST repos/prov/repo/git/refs -f ref=refs/tags/$TAG -f sha=$REVISION --silent")
    echo tagg >> skrivet
    git tag "$TAG" "$REVISION" ;;
  "api repos/prov/repo/releases/tags/$TAG "*)
    if [[ "$STATUS" == 200 ]]; then echo finns; exit 0; fi
    echo "HTTP ${STATUS:-404}" >&2; exit 1 ;;
  "api repos/prov/repo/commits/$TAG "*) git rev-parse "refs/tags/$TAG^{commit}" ;;
  "release create $TAG --verify-tag --title KronSynq $TAG --notes-file $PWD/utgava.md unraid/kronsynq.xml static/kronsynq.png LICENSE")
    test "$GH_REPO" = "$GITHUB_REPOSITORY" || exit 2
    cp utgava.md unraid/kronsynq.xml "$RUNNER_TEMP/" || exit 2
    echo utgåva >> "$RUNNER_TEMP/skrivet" ;;
  *) exit 2 ;;
esac""")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True
        ).strip()

    def stub(self, name, script):
        file = self.root / name
        file.write_text("#!/bin/bash\n" + script)
        file.chmod(0o700)

    def publish(self, expected=(), ok=True, **settings):
        log = self.root / "skrivet"
        log.unlink(missing_ok=True)
        result = subprocess.run(
            ["bash", str(ROOT / "tools/release/publicera-utgava.sh")],
            cwd=self.root, env=self.env | settings, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertEqual(log.read_text().splitlines() if log.exists() else [], list(expected))

    def test_create_once_and_keep_assets(self):
        self.publish(["tagg", "utgåva"])
        text = (self.root / "utgava.md").read_text()
        self.assertIn("Nyhet", text)
        self.assertIn("Guide", text)
        self.assertIn("prov@sha256:", text)
        self.assertNotIn("Äldre", text)
        self.publish(STATUS="200")
        self.publish(STATUS="503", ok=False)
        self.publish(["utgåva"], STATUS="404")

    def test_block_wrong_image_or_source(self):
        for case in (
            {"GITHUB_REF": "refs/heads/dev"}, {"GITHUB_EVENT_NAME": "pull_request"},
            {"TAG": "latest"}, {"LATEST": "1"}, {"VERSION": "1.2.0"},
            {"REVISION": "1" * 40},
        ):
            with self.subTest(case=case):
                self.publish(ok=False, **case)

    def test_manual_recovery_uses_published_revision(self):
        self.notes.write_text("## v1.2.3\nSenare ändring\n")
        (self.root / "unraid/kronsynq.xml").write_text("ändrad")
        self.git("commit", "-qam", "Dokumentation och mall")
        self.env.update(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_SHA=self.git("rev-parse", "HEAD"))
        self.publish(["tagg", "utgåva"])
        self.assertIn("Nyhet", (self.root / "utgava.md").read_text())
        self.assertEqual((self.root / "kronsynq.xml").read_text(), "ursprung")
        self.assertEqual((self.root / "unraid/kronsynq.xml").read_text(), "ändrad")
        (self.root / "app/server.py").write_text("ändrad")
        self.git("commit", "-qam", "Ny kod")
        self.publish(ok=False, GITHUB_SHA=self.git("rev-parse", "HEAD"))

    def test_conflicting_tag(self):
        self.git("tag", "v1.2.3")
        self.git("commit", "--allow-empty", "-qm", "Ny revision")
        sha = self.git("rev-parse", "HEAD")
        self.publish(ok=False, GITHUB_SHA=sha, REVISION=sha)

    def test_require_unique_notes_and_attachments(self):
        original = self.notes.read_text()
        for text in ("## v1.2.2\nNyhet", "## v1.2.3\n\n## Uppdatera\nGuide", original * 2, original):
            self.notes.write_text(text)
            if text == original:
                (self.root / "LICENSE").write_text("")
            self.git("commit", "-qam", "Ogiltig utgåva")
            sha = self.git("rev-parse", "HEAD")
            self.publish(ok=False, GITHUB_SHA=sha, REVISION=sha)

    def test_release_requires_success(self):
        flow = (ROOT / ".github/workflows/stable.yml").read_text()
        release = flow.split("\n  release:\n")[1]
        self.assertIn("needs: [test, image]", release)
        self.assertIn("!cancelled()", release)
        self.assertIn("needs.test.result == 'success'", release)
        self.assertIn("github.event_name == 'push' && needs.image.result == 'success'", release)
        self.assertIn("github.event_name == 'workflow_dispatch' && needs.image.result == 'skipped'", release)
        self.assertIn("bash tools/release/publicera-utgava.sh", release)
        self.assertIn('bash tools/release/versionsinformation.sh "$tag"', flow.split("\n  image:")[0])
