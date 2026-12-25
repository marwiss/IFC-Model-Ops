# SPDX-License-Identifier: AGPL-3.0-or-later
"""The numbers the README states, against the code: the core's version (in the text and in the three install lines), the number of
operations and the catalogue's version.

    python -I tools/readme_facts.py            print what is wrong; exit 1 when something is
    python -I tools/readme_facts.py --write    write the numbers into README.md
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTS = re.compile(r"Version (\S+) has (\d+) operations \(catalogue ([\d.]+)\)")
INSTALL = re.compile(r"((?i:ifc-model-ops)@v)(\d[\d.]*\d)")
INSTALL_LINES = 3


def facts():
    """(version of the core, number of operations, version of the catalogue), read from the code."""
    core = (ROOT / "ifc_model_ops.py").read_text(encoding="utf-8")
    catalogue = json.loads((ROOT / "model-ops.json").read_text(encoding="utf-8"))
    return re.search(r'^__version__ = "(.+)"', core, re.M).group(1), str(len(catalogue["operations"])), catalogue["catalogue"]


def problems(text):
    """What the README's text says of the numbers that the code does not."""
    version, count, catalogue = facts()
    out = []
    said = FACTS.findall(text)
    if said != [(version, count, catalogue)]:
        out.append("the README says %s, and the code has version %s, %s operations and catalogue %s" % (said, version, count, catalogue))
    installed = [m[1] for m in INSTALL.findall(text)]
    if installed != [version] * INSTALL_LINES:
        out.append("the install lines name %s, not v%s in %d places" % (installed, version, INSTALL_LINES))
    return out


def written(text):
    """The README's text with the code's numbers."""
    version, count, catalogue = facts()
    text = FACTS.sub("Version %s has %s operations (catalogue %s)" % (version, count, catalogue), text)
    return INSTALL.sub(lambda m: m.group(1) + version, text)


def main(argv):
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    if "--write" in argv:
        text = written(text)
        path.write_text(text, encoding="utf-8", newline="\n")
    found = problems(text)
    print("\n".join(found) or "The README's numbers are the code's.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
