# SPDX-License-Identifier: AGPL-3.0-or-later
"""The README against the code: its numbers, its links, its commands and its example (tools/try_readme.py tries the installation)."""

import contextlib
import importlib.util
import inspect
import io
import json
import os
import re
import runpy
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ifc_model_ops as core  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


readme_facts, try_readme = tool("readme_facts"), tool("try_readme")
README = (ROOT / "README.md").read_text(encoding="utf-8")
CHANGES = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
UNLISTED = {"derived_global_id", "meridian_convergence", "named_in", "volumes_along"}  # for hosts that carry change sets themselves


def anchor(heading):
    """The anchor GitHub gives a heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


class ReadmeTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(readme_facts.problems(README), [], "run python -I tools/readme_facts.py --write")

    def test_old_numbers_are_found_and_written(self):
        version, count, _ = readme_facts.facts()
        old = README.replace("@v" + version, "@v1.0.0").replace("Version %s has" % version, "Version 1.0.0 has").replace("has %s operations" % count, "has 16 operations")
        self.assertEqual(len(readme_facts.problems(old)), 2)
        self.assertEqual(readme_facts.written(old), README)

    def test_the_version_has_its_note(self):
        """A bullet "- **Title** (1.x.y ..." in CHANGELOG.md, which the release's notes are read from, and none left in the README."""
        self.assertNotRegex(README, r"(?m)^- \*\*.+\*\* \(\d+\.\d+")
        self.assertRegex(CHANGES, r"(?m)^- \*\*.+\*\* \(%s[,)]" % re.escape(core.__version__))

    def test_one_readme(self):
        """The README is the only document beside the list of changes: no second one, and no folder docs/ with text."""
        skipped = {".git", ".venv", "node_modules", ".pytest_cache"}
        found = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
                 if p.suffix.lower() in (".md", ".rst") and not skipped & set(p.relative_to(ROOT).parts)]
        self.assertEqual([p for p in found if re.search(r"(^|/)(readme[^/]*$|docs/)", p, re.I)], ["README.md"])

    def test_functions(self):
        """Every public function the core defines is in the README's table, and the table names no other."""
        public = {n for n, f in vars(core).items() if not n.startswith("_") and inspect.isfunction(f) and f.__module__ == core.__name__}
        table = README[README.index("## More in Python"):README.index("## Latest changes")]
        named = {n for row in re.findall(r"^\| (`.+?) \|", table, re.M) for n in re.findall(r"`(\w+)`", row)}
        self.assertEqual(named - public, set())
        self.assertEqual(public - named, UNLISTED)

    def test_links(self):
        for link in re.findall(r"\]\(([^)\s]+)\)", README):
            if re.match(r"https?://", link):
                continue
            with self.subTest(link=link):
                name, _, part = link.partition("#")
                self.assertTrue((ROOT / (name or "README.md")).exists())
                if part:
                    self.assertIn(part, [anchor(h) for h in re.findall(r"^#+ (.+)$", README, re.M)])

    def test_commands(self):
        for line in try_readme.parts(README)["commands"].splitlines():
            with self.subTest(line=line):
                words = shlex.split(line)
                self.assertEqual(words[0], "ifc-model-ops")
                args = cli.parser().parse_args(words[1:])
                if args.command == "describe":
                    self.assertIsNotNone(cli.describe_operation(args.operation))

    def test_steps(self):
        self.assertEqual(cli.check_steps(json.loads(try_readme.parts(README)["steps"])), [])

    @unittest.skipUnless(importlib.util.find_spec("ifcopenshell"), "IfcOpenShell is not installed")
    def test_example(self):
        part, here, out = try_readme.parts(README), os.getcwd(), io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                Path("steps.json").write_text(part["steps"], encoding="utf-8")
                Path("house.py").write_text(part["house"], encoding="utf-8")
                with contextlib.redirect_stdout(out):
                    runpy.run_path("house.py")
                self.assertTrue(Path("start.ifc").is_file() and Path("house.ifc").is_file())
            finally:
                os.chdir(here)
        for ifc_class, count in try_readme.MADE.items():
            self.assertEqual(out.getvalue().count(ifc_class + " "), count, out.getvalue())
        self.assertIn("Schema faults: []", out.getvalue())


if __name__ == "__main__":
    unittest.main()
