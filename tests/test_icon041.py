"""Ikonfiler och kanaler för manuell installation i Unraid."""
import struct
import unittest
from pathlib import Path
from xml.etree import ElementTree

from tests.helpers import ROOT, ServerMixin


class IconTest(ServerMixin, unittest.TestCase):
    def test_icon_before_login(self):
        for name, mime in (("kronsynq.png", "image/png"), ("icon.svg", "image/svg+xml")):
            with self.subTest(name=name):
                status, content, headers = self.c.req("GET", "/" + name)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get_content_type(), mime)
                self.assertEqual(content, Path(ROOT, "static", name).read_bytes())
        png = Path(ROOT, "static", "kronsynq.png").read_bytes()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", png[16:24]), (256, 256))


class TemplatesTest(unittest.TestCase):
    def test_separate_channels(self):
        for name, branch, tag, port, channel in [
                ("kronsynq-dev", "dev", "dev", "8315", "dev"),
                ("kronsynq", "main", "latest", "8316", "stable")]:
            with self.subTest(name=name):
                template = ElementTree.parse(Path(ROOT, "unraid", name + ".xml"))
                self.assertEqual(template.findtext("Name"), name)
                self.assertEqual(template.findtext("Icon"),
                                 f"https://raw.githubusercontent.com/Jfb3rg/KronSynq/{branch}/static/kronsynq.png")
                self.assertEqual(template.findtext("Repository"), f"ghcr.io/jfb3rg/kronsynq:{tag}")
                for target, value in [("8080", port), ("CHANNEL", channel),
                                      ("/data", f"/mnt/user/appdata/{name}")]:
                    config = template.find(f"Config[@Target='{target}']")
                    self.assertEqual(config.get("Default"), value)
                    self.assertEqual(config.text, value)
