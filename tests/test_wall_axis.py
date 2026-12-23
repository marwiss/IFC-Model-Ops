# SPDX-License-Identifier: AGPL-3.0-or-later
"""A wall's Axis in the context Plan/Axis, and walls drawn before in Model/Axis beside it (P-1456, 1.82.0)."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402

BOX = [[0, 0], [6, 0], [6, 4], [0, 4]]


def walls(only=range(4)):
    return [{"tool": "create_wall", "storey": "Plan 1", "name": "Wall %d" % i, "start": BOX[i], "end": BOX[(i + 1) % 4], "thickness": 0.2, "height": 3} for i in only]


def where(e):
    c = next(r.ContextOfItems for r in e.Representation.Representations if r.RepresentationIdentifier == "Axis")
    return c.ContextType, c.ContextIdentifier, c.TargetView


class WallAxisTest(unittest.TestCase):
    def older(self, model):
        """Every wall's Axis moved to Model/Axis, as the versions before wrote it."""
        context = core.ChangeSet(model).axis_context()
        for w in model.by_type("IfcWall"):
            for r in w.Representation.Representations:
                if r.RepresentationIdentifier == "Axis":
                    r.ContextOfItems = context

    def test_contexts(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, *walls(), {"tool": "create_wall", "storey": "Plan 1", "start": [10, 0], "end": [14, 0], "through": [12, 1], "thickness": 0.2, "height": 3},
                    {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "path": [[0, 9, 2], [3, 9, 2]]}})
                self.assertEqual({where(w) for w in model.by_type("IfcWall")}, {("Plan", "Axis", "GRAPH_VIEW")})
                self.assertEqual(where(model.by_type("IfcBeam")[0]), ("Model", "Axis", "GRAPH_VIEW"))
                self.assertEqual(sum(1 for c in model.by_type("IfcGeometricRepresentationContext", include_subtypes=False)), 2)
                self.assertEqual(rule_errors(model), [])

    def test_a_georeferenced_model(self):
        model = house("IFC4")
        run(model, {"tool": "set_site", "latitude": 58.6, "longitude": 15.0, "crs": "EPSG:3006", "eastings": 500000, "northings": 6500000, "elevation": 10}, *walls())
        self.assertEqual(sorted(c.SourceCRS.ContextType for c in model.by_type("IfcMapConversion")), ["Model", "Plan"])
        self.assertEqual(rule_errors(model), [])

    def test_the_readers_take_both(self):
        """The same steps on a model whose walls stand in either context, and in both, give the same."""
        for schema in ("IFC2X3", "IFC4"):
            got = {}
            for form in ("plan", "model", "mixed"):
                model = house(schema)
                run(model, *walls((0, 1)))
                if form != "plan":
                    self.older(model)
                run(model, *walls((2, 3)))
                if form == "model":
                    self.older(model)
                name = {w.Name: w for w in model.by_type("IfcWall")}
                cs = run(model, {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"name": "101", "at": [2, 2]}]},
                         {"tool": "transform_elements", "ids": [name["Wall 1"].GlobalId], "dx": 1, "dy": 0, "dz": 0, "follow": True},
                         {"tool": "edit_element", "id": name["Wall 0"].GlobalId, "thickness": 0.3},
                         {"tool": "split_wall", "id": name["Wall 2"].GlobalId, "at": 2})
                self.assertEqual(rule_errors(model), [])
                fact = core.facts(model)
                got[form] = {k: fact[k] for k in ("elements", "rooms") if k in fact}, core.topology(model)[0].get("rooms"), cs.notes
            self.assertEqual(got["plan"], got["model"])
            self.assertEqual(got["plan"], got["mixed"])


if __name__ == "__main__":
    unittest.main()
