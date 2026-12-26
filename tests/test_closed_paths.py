# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is drawn along a path that ends where it begins ends on the path's first point itself, not on a copy of it, which buildingSMART's rule GEM111 refuses (1.156.1)."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402

RING = [[0, 0], [4, 0], [4, 3], [0, 3], [0, 0]]
SPACE = [p + [0] for p in RING]


def copied(model):
    """The polylines whose ends lie together on two points (GEM111), and those that repeat a point on the way."""
    out = []
    for line in model.by_type("IfcPolyline"):
        pts = [p.Coordinates for p in line.Points]
        closed = math.dist(pts[0], pts[-1]) < 1e-5
        if closed and line.Points[0] != line.Points[-1]:
            out.append("%s ends on a copy" % line)
        if len({tuple(round(c, 5) for c in p) for p in pts}) != len(pts) - closed:
            out.append("%s repeats a point" % line)
    return out


def bar(cls, kind=None, **shape):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "predefined_type": kind, "shape": dict({"profile": "rectangle", "x": 0.1, "y": 0.2, "path": SPACE}, **shape)}


class ClosedPathTest(unittest.TestCase):
    WAYS = {
        "an edge railing": {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcRailing", "predefined_type": "GUARDRAIL", "railing": {"path": RING, "panel": 0.01}},
        "a handrail": {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcRailing", "railing": {"path": RING, "wall": {"side": "left"}}},
        "a handrail on the other side": {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcRailing", "railing": {"path": RING, "wall": {"side": "right"}}},
        "a kerb": bar("IfcBuildingElementProxy"), "a coping": bar("IfcCovering", "CLADDING"), "a beam": bar("IfcBeam"),
        "a bent beam": bar("IfcBeam", bend=0.4), "a pipe": bar("IfcPipeSegment", profile="circle", x=None, y=None, radius=0.05), "a bent pipe": bar("IfcPipeSegment", profile="circle", x=None, y=None, radius=0.05, bend=0.3),
        "a stirrup": {"tool": "create_reinforcing_bar", "storey": "Plan 1", "path": SPACE, "diameter": 0.01},
    }

    def test_ends_on_its_first_point(self):
        for schema in SCHEMAS:
            for what, op in self.WAYS.items():
                if schema == "IFC2X3" and op.get("ifc_class") == "IfcPipeSegment":
                    op = dict(op, ifc_class="IfcFlowSegment")
                with self.subTest(what, schema=schema):
                    model = house(schema)
                    e = run(model, op).refs["new-1"]
                    self.assertEqual((copied(model), rule_errors(model)), ([], []))
                    guid = e.GlobalId
                    run(model, {"tool": "set_units", "length": "mm", "convert": True}, {"tool": "copy_elements", "ids": [guid], "dx": 0, "dy": 9, "dz": 0},
                        {"tool": "mirror_elements", "ids": [guid], "start": [0, -5], "end": [1, -5]})
                    self.assertEqual((copied(model), rule_errors(model)), ([], []), "in millimetres, copied and mirrored")

    def test_changed(self):
        """An edge railing made open is closed again, and one in millimetres."""
        for unit in ("m", "mm"):
            model = house("IFC4")
            run(model, {"tool": "set_units", "length": unit, "convert": True})
            e = run(model, dict(self.WAYS["an edge railing"], railing={"path": RING[:-1]})).refs["new-1"]
            axis = lambda: next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Axis").Items[0]  # noqa: E731
            self.assertEqual(len({p.id() for p in axis().Points}), 4)
            e = run(model, self.WAYS["an edge railing"]).refs["new-1"]
            self.assertEqual((len(axis().Points), axis().Points[0] == axis().Points[-1], copied(model)), (5, True, []))


if __name__ == "__main__":
    unittest.main()
