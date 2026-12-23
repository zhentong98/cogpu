"""Validate the public guide navigation in the GitHub-hosted test job."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
# Agent configuration is not part of the bilingual public guide.
AGENT_DOCS = ("AGENTS.md", "GLOSSARY.md", "docs/agents/", "docs/adr/")


class GuideTests(unittest.TestCase):
    def test_links_and_language_pairs(self):
        pages = [*ROOT.glob("*.md"), *(ROOT/"docs").rglob("*.md")]
        for page in pages:
            with self.subTest(page=page.relative_to(ROOT)):
                text = page.read_text()
                self.assertEqual(text.count("```") % 2, 0)
                name = page.relative_to(ROOT).as_posix()
                if not name.startswith(AGENT_DOCS):
                    chinese = "zh-CN" in name
                    if not chinese:
                        self.assertNotRegex(text.replace("[简体中文]", ""), r"[\u4e00-\u9fff]")
                    self.assertIn("[English]" if chinese else "[简体中文]", text)
                for url in re.findall(r"\]\(([^)]+)\)", text):
                    if url.startswith(("https://", "#")):
                        continue
                    target = (page.parent/url.split("#")[0]).resolve()
                    self.assertIn(ROOT, target.parents)
                    self.assertTrue(target.is_file(), url)
