# SPDX-License-Identifier: AGPL-3.0-or-later
"""With FOLLOW_KNOWN=<folder> every change set of the suite is tried both ways (tests/both_ways.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.environ.get("FOLLOW_KNOWN"):
    import both_ways
    both_ways.under_the_suite(os.environ["FOLLOW_KNOWN"])
