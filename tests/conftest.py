# SPDX-License-Identifier: AGPL-3.0-or-later
"""With FOLLOW_KNOWN=<folder> every change set of the suite is tried both ways (tests/both_ways.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
#: What holds the class of a change set itself to something, which is another class then.
OF_THE_CLASS = ("test_public_names", "test_no_part_hides_another", "test_only_the_applying_thread")


def pytest_collection_modifyitems(config, items):
    if os.environ.get("FOLLOW_KNOWN"):
        out = [x for x in items if x.name in OF_THE_CLASS]
        config.hook.pytest_deselected(items=out)
        items[:] = [x for x in items if x not in out]


if os.environ.get("FOLLOW_KNOWN"):
    import both_ways
    both_ways.under_the_suite(os.environ["FOLLOW_KNOWN"])
