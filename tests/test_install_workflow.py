"""Installationsflödet ska starta vid malländringar och aldrig kunna publicera."""

import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from tests import test_unraid

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def workflow(name):
    text = (WORKFLOWS / name).read_text()
    return "".join(
        row for row in text.splitlines(True) if not row.lstrip().startswith("#")
    )


def triggers(name, path):
    """Jämför med GitHubs regler: * stannar vid snedstreck, ** gör det inte."""
    block = re.search(r"\n    paths:\n((?:      - .+\n)+)", workflow(name))[1]
    for pattern in re.findall(r"- '(.+)'", block):
        rx = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
        if re.fullmatch(rx, path):
            return True
    return False


def script(step):
    """Hämta exakt det skal som GitHub kör i ett namngivet steg."""
    text = (WORKFLOWS / "installation.yml").read_text()
    body = text.split(f"- name: {step}\n        run: |\n", 1)[1]
    return textwrap.dedent(re.match(r"(?: {10}.*\n|\n)+", body)[0])


class InstallWorkflow(unittest.TestCase):
    def test_installation_files_start_tests_only(self):
        files = [
            ROOT / "install-unraid.sh",
            ROOT / "README.md",
            *ROOT.glob("compose*.yaml"),
            *(f for f in (ROOT / "unraid").rglob("*") if f.is_file()),
        ]
        self.assertGreaterEqual(len(files), 8)
        for file in files:
            path = file.relative_to(ROOT).as_posix()
            with self.subTest(path=path):
                self.assertTrue(triggers("installation.yml", path))
                self.assertFalse(triggers("stable.yml", path))
        self.assertTrue(triggers("installation.yml", ".github/workflows/stable.yml"))
        # Programkod provas av hela sviten i stable.yml.
        self.assertTrue(triggers("stable.yml", "app/server.py"))
        self.assertFalse(triggers("installation.yml", "app/server.py"))

    def test_cannot_publish(self):
        text = workflow("installation.yml")
        self.assertEqual(re.findall(r"permissions:\n(.+\n)", text), ["  contents: read\n"])
        self.assertNotRegex(
            text, r"\bwrite\b|secrets|GITHUB_TOKEN|github\.token|environment:|\bgh |ghcr"
        )
        self.assertEqual(
            set(re.findall(r"uses: (\S+)", text)),
            {"actions/checkout@v6", "actions/setup-python@v6"},
        )
        self.assertIn("persist-credentials: false", text)
        commands = re.findall(r"\bdocker .*", text)
        self.assertEqual(len(commands), 3)
        for command in commands:
            self.assertRegex(
                command, r"^docker compose (-f compose[.\w]*\.yaml )+config --quiet"
            )
        # En gemensam grupp skulle kunna avbryta en väntande publicering.
        groups = [re.search(r"group: (.+)", workflow(n))[1]
                  for n in ("installation.yml", "stable.yml")]
        self.assertNotEqual(*groups)

    def test_locked_revisions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            env = {
                "PATH": os.environ["PATH"],
                "HOME": folder,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
            }
            for who in ("AUTHOR", "COMMITTER"):
                env |= {f"GIT_{who}_NAME": "Prov", f"GIT_{who}_EMAIL": "prov@example.invalid"}

            def git(*args):
                return subprocess.run(
                    ["git", *args], cwd=root, env=env, check=True,
                    capture_output=True, text=True, timeout=10,
                ).stdout.strip()

            def commit(path, content):
                (root / path).write_text(content)
                git("add", path)
                git("commit", "-qm", "prov")
                return git("rev-parse", "HEAD")

            def check():
                return subprocess.run(
                    ["bash", "-c", script("Kontrollera låsta revisioner")],
                    cwd=root, env=env, check=False, capture_output=True, timeout=10,
                ).returncode

            link = "https://raw.githubusercontent.com/Jfb3rg/KronSynq/{}/{}\n"
            git("init", "-q", "-b", "main")
            (root / "unraid").mkdir()
            template = commit("unraid/kronsynq.xml", "mall")
            install = commit("install-unraid.sh", link.format(template, "unraid/kronsynq.xml"))
            good = link.format(install, "install-unraid.sh")
            commit("README.md", good)
            self.assertEqual(check(), 0)
            for name, readme in {
                "saknad länk": "ingen länk",
                "okänd revision": link.format("0" * 40, "install-unraid.sh"),
                "revision utan filen": link.format(template, "install-unraid.sh"),
            }.items():
                with self.subTest(name):
                    (root / "README.md").write_text(readme)
                    self.assertNotEqual(check(), 0)
            (root / "README.md").write_text(good)
            self.assertEqual(check(), 0)
            # Revisionen måste ingå i den gren som provas.
            git("checkout", "-q", "--orphan", "annan")
            git("commit", "-qm", "prov")
            self.assertNotEqual(check(), 0)
            git("checkout", "-q", "main")
            self.assertEqual(check(), 0)
            commit("unraid/kronsynq.xml", "ändrad mall")
            self.assertNotEqual(check(), 0)


class Interruption(unittest.TestCase):
    """Signaler under hämtning och efter att datamappen har skapats."""

    def test_signal_cleans_up_and_allows_retry(self):
        for tool in ("curl", "mv"):
            for signal in ("INT", "TERM", "HUP"):
                with self.subTest(tool=tool, signal=signal):
                    host = test_unraid.Installation("invoke")
                    self.addCleanup(host.doCleanups)
                    host.setUp()
                    original = host.bin / tool
                    saved = original.read_text() if original.exists() else None
                    host.stub(tool, f'touch "$TESTDIR/avbrott"; kill -s {signal} "$PPID"')
                    message = host.invoke()
                    self.assertTrue((host.root / "avbrott").exists())
                    self.assertNotIn("Stopp.", message)
                    self.assertEqual((host.root / "owner").exists(), tool == "mv")
                    self.assertFalse(host.template.exists())
                    self.assertFalse((host.data / "kronsynq").exists())
                    # Samma kommando ska gå att köra igen.
                    (host.root / "owner").unlink(missing_ok=True)
                    if saved is None:
                        original.unlink()
                    else:
                        original.write_text(saved)
                    host.invoke(ok=True)
                    self.assertTrue(host.template.is_file())
