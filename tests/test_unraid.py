"""Installationsprov med fiktiv värd. Inga nätanrop eller riktiga Docker-kommandon."""

import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install-unraid.sh"


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "tmp").mkdir()
        self.data = self.root / "mnt/user/appdata"
        self.data.mkdir(parents=True)
        self.base = self.root / "boot/config/plugins"
        self.base.mkdir(parents=True)
        self.templates = self.base / "dockerMan/templates-user"
        self.template = self.templates / "my-kronsynq.xml"
        self.version = self.root / "etc/unraid-version"
        self.version.parent.mkdir()
        self.version.touch()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        # Byt bara sökvägar i provkopian. Produktionsskriptet har ingen testflagga.
        code = SCRIPT.read_text()
        for path in ("/boot", "/mnt", "/etc/unraid-version", "/tmp/kronsynq."):
            code = code.replace(path, str(self.root) + path)
        code = code.replace("export PATH=", f"export PATH={self.bin}:")
        code = code.replace("EUID == 0", "1 == 1")
        self.script = self.root / "install.sh"
        self.script.write_text(code)
        self.stub("mountpoint", '[[ "$2" != */felpool ]]')
        self.stub(
            "docker",
            """
[[ "$1" == --host && "$2" == unix:///var/run/docker.sock ]] || exit 1
case "$3 $4" in
  "info ") [[ -z "$DOCKER_FAIL" ]] ;;
  "container ls") echo abc ;;
  "container inspect") echo "$CONTAINERS" ;;
  *) exit 2 ;;
esac""",
        )
        self.stub("ss", '[[ -z "$SS_FAIL" ]] || exit 1; echo "$BUSY"')
        self.stub(
            "curl",
            """
[[ -z "$DOWNLOAD_FAIL" ]] || exit 22
while [[ "$1" != -o ]]; do
    [[ $# -ge 2 ]] || exit 1
    url=$1
    shift
done
cp "$XML/${url##*/}" "$2"
if [[ -n "$CORRUPT" ]]; then echo x >> "$2"; fi
if [[ -n "$RACE" ]]; then mkdir "$RACE"; fi""",
        )
        self.stub(
            "stat",
            """
if [[ "$1" == "-c" && "$2" == "%u:%a" ]]; then
    uid=0
    [[ ! -f "$TESTDIR/owner" ]] || uid=1000
    echo "$uid:$(/usr/bin/stat -c %a "$3")"
else
    exec /usr/bin/stat "$@"
fi""",
        )
        self.stub(
            "chown",
            '''
[[ "$*" == "1000 ." && -z "$CHOWN_FAIL" ]] || exit 1
pwd > "$TESTDIR/owner"''',
        )

    def stub(self, name, body):
        f = self.bin / name
        f.write_text("#!/bin/bash\n" + body + "\n")
        f.chmod(0o700)

    def invoke(self, *args, ok=False, **env):
        result = subprocess.run(
            ["bash", str(self.script), *args],
            check=False,
            cwd=self.root,
            timeout=10,
            env={"XML": str(ROOT / "unraid"), "TESTDIR": str(self.root), **env},
            capture_output=True,
            text=True,
        )
        message = result.stdout + result.stderr
        self.assertEqual(result.returncode == 0, ok, message)
        self.assertEqual("Klart!" in message, ok, message)
        self.assertFalse(list(self.root.glob("tmp/kronsynq.*")))
        self.assertFalse(list(self.templates.glob(".kron-*")))
        return message

    def test_stable_and_repeat(self):
        self.invoke(ok=True, CONTAINERS="/annan\n8080/udp 8316")
        folder = self.data / "kronsynq"
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / "owner").read_text().strip(), str(folder))
        original = self.template.read_bytes()
        self.assertEqual(
            original,
            (ROOT / "unraid/kronsynq.xml").read_bytes(),
        )
        self.assertIn("Mallen", self.invoke())
        self.assertEqual(self.template.read_bytes(), original)

    def test_existing_dev_is_untouched(self):
        old = self.data / "kronsynq-dev"
        old.mkdir()
        (old / "prov").write_text("bevara")
        self.invoke("dev")
        self.assertFalse(self.template.exists())
        self.invoke(ok=True, CONTAINERS="/kronsynq-dev\n8080/tcp 8315")
        self.assertEqual((old / "prov").read_text(), "bevara")
        self.assertFalse((self.templates / "my-kronsynq-dev.xml").exists())

    def test_port(self):
        for args in [
            ("test",),
            ("dev", "8316"),
            ("stable", "8315"),
            ("stable", ""),
            ("stable", "0"),
            ("stable", "65536"),
            ("dev", "1;2"),
            ("dev", "9000", "x"),
        ]:
            with self.subTest(args=args):
                self.invoke(*args)
        self.invoke("9001", ok=True)
        node = ET.parse(self.template).find("Config[@Type='Port']")
        self.assertEqual(
            (node.text, node.get("Default"), node.get("Target")),
            ("9001", "9001", "8080"),
        )

    def test_environment_and_conflicts(self):
        for env, reason in [
            ({"DOCKER_FAIL": "1"}, "Docker svarar inte"),
            ({"CONTAINERS": "/kronsynq"}, "Containern"),
            ({"CONTAINERS": "/annan\n8080/tcp 8316"}, "upptagen"),
            ({"BUSY": "LISTEN"}, "upptagen"),
            ({"SS_FAIL": "1"}, "kontrollera port"),
            ({"DOWNLOAD_FAIL": "1"}, "hämta mallen"),
            ({"CORRUPT": "1"}, "kontrollsumma"),
            ({"CHOWN_FAIL": "1"}, "åtkomst"),
        ]:
            with self.subTest(env=env):
                self.assertIn(reason, self.invoke(**env))
                self.assertFalse(self.template.exists())
                self.assertFalse((self.data / "kronsynq").exists())
        self.version.unlink()
        self.assertIn("Unraid", self.invoke())

    def test_tcp_without_ss(self):
        net = self.root / "proc/net"
        net.mkdir(parents=True)
        self.script.write_text(
            self.script.read_text()
            .replace("if command -v ss", "if false")
            .replace("/proc/net/", str(net) + "/")
        )
        (net / "tcp").write_text("0: 00000000:207C 00000000:0000 01\n")
        (net / "tcp6").write_text(
            "0: 00000000000000000000000000000000:207C 00000000:0000 0A\n"
        )
        self.assertIn("upptagen", self.invoke())
        (net / "tcp6").unlink()
        self.invoke(ok=True)

    def test_existing_paths_and_links(self):
        folder = self.data / "kronsynq"
        folder.mkdir()
        item = folder / "prov"
        item.write_text("bevara")
        mode = folder.stat().st_mode
        self.invoke()
        self.assertEqual(item.read_text(), "bevara")
        self.assertEqual(folder.stat().st_mode, mode)
        self.assertFalse((self.root / "owner").exists())
        folder.rename(self.data / "tidigare")
        folder.symlink_to(self.data / "saknas")
        self.invoke()
        self.assertTrue(folder.is_symlink())
        folder.unlink()
        self.templates.mkdir(parents=True)
        self.template.symlink_to(self.data / "saknas")
        self.invoke()
        self.assertTrue(self.template.is_symlink())
        self.assertFalse(folder.exists())

    def test_exclusive_share(self):
        self.data.rmdir()
        pool = self.root / "mnt/cache/appdata"
        pool.mkdir(parents=True)
        self.data.symlink_to(pool)
        self.invoke(ok=True)
        self.assertTrue((pool / "kronsynq").is_dir())
        self.assertIn("/mnt/user/appdata/kronsynq", self.template.read_text())

    def test_untrusted_link(self):
        self.data.rmdir()
        self.data.symlink_to(self.root)
        self.invoke()
        self.assertFalse((self.root / "kronsynq").exists())

    def test_changed_during_download(self):
        folder = self.data / "kronsynq"
        self.invoke(RACE=str(folder))
        self.assertTrue(folder.is_dir())
        self.assertFalse(self.template.exists())

    def test_failure_after_creation(self):
        self.stub("mv", "exit 1")
        self.invoke()
        self.assertFalse((self.data / "kronsynq").exists())
        (self.root / "owner").unlink()
        self.stub("mv", 'touch "$TESTDIR/mnt/user/appdata/kronsynq/prov"; exit 1')
        self.invoke()
        self.assertTrue((self.data / "kronsynq/prov").is_file())


class CommunityApps(unittest.TestCase):
    def test_package(self):
        repo = ROOT / "unraid/community-apps"
        self.assertEqual(
            (repo / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes()
        )
        self.assertTrue(ET.parse(repo / "ca_profile.xml").findtext("Profile").strip())
        t = ET.parse(repo / "kronsynq.xml").getroot()
        self.assertEqual((t.tag, t.get("version")), ("Container", "2"))
        self.assertEqual(t.findtext("Repository"), "ghcr.io/jfb3rg/kronsynq:latest")
        for field in ("Name", "Support", "Project", "Overview", "WebUI", "Icon"):
            self.assertTrue(t.findtext(field))
        self.assertEqual(t.findtext("Privileged"), "false")
        self.assertEqual(t.findtext("Category"), "Productivity:")
        self.assertIn("--user=99:100", t.findtext("ExtraParams"))
        configs = t.findall("Config")
        self.assertEqual(
            {e.get("Target"): e.get("Default") for e in configs},
            {
                "8080": "8316",
                "/data": "/mnt/user/appdata/kronsynq",
                "/backup": "",
                "TZ": "Europe/Stockholm",
                "CHANNEL": "stable",
            },
        )
        for e in configs:
            self.assertFalse(e.text)
            self.assertEqual(
                set(e.attrib),
                {
                    "Name",
                    "Target",
                    "Default",
                    "Mode",
                    "Description",
                    "Type",
                    "Display",
                    "Required",
                    "Mask",
                },
            )


class Guide(unittest.TestCase):
    def test_latest(self):
        image = "ghcr.io/jfb3rg/kronsynq:latest"
        for path in ["unraid/kronsynq.xml", "unraid/community-apps/kronsynq.xml"]:
            self.assertEqual(ET.parse(ROOT / path).findtext("Repository"), image)
        self.assertIn(f"image: {image}\n", (ROOT / "compose.yaml").read_text())
        self.assertIn(f"`{image}`", (ROOT / "README.md").read_text())
        digest = hashlib.sha256((ROOT / "unraid/kronsynq.xml").read_bytes()).hexdigest()
        self.assertIn("summa=" + digest, SCRIPT.read_text())

    def test_backup_mount(self):
        for path in ["unraid/kronsynq.xml", "unraid/community-apps/kronsynq.xml"]:
            config = ET.parse(ROOT / path).find("Config[@Target='/backup']")
            self.assertEqual([config.get(k) for k in ("Type", "Mode", "Required", "Default")],
                             ["Path", "rw", "false", ""])
            self.assertFalse(config.text)
        override = (ROOT / "compose.backup.yaml").read_text()
        self.assertIn("target: /backup", override)
        self.assertIn("create_host_path: false", override)

    def test_command(self):
        doc = (ROOT / "README.md").read_text()
        cmd = doc.split("```bash\n", 1)[1].split("\n```", 1)[0]
        self.assertEqual(len(cmd.splitlines()), 1)
        self.assertIn(hashlib.sha256(SCRIPT.read_bytes()).hexdigest(), cmd)
        self.assertRegex(
            cmd,
            r"https://raw\.githubusercontent\.com/Jfb3rg/KronSynq/[a-f0-9]{40}/install-unraid\.sh",
        )
        self.assertIn('sha256sum -c - && bash "$f")', cmd)
        subprocess.run(["bash", "-n", "-c", cmd], check=True)
