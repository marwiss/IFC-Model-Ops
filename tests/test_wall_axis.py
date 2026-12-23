# SPDX-License-Identifier: AGPL-3.0-or-later
"""A wall's Axis in the context Plan/Axis, and walls drawn before in Model/Axis beside it (P-1456, 1.82.0), and in Model/Axis
in a file without a Plan context, which no wall adds one to (P-1725, 1.86.1)."""
import importlib.util
import os
import re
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


def planned(schema):
    """A house whose file has a Plan context from the start, as new_model gives a new one."""
    model = house(schema)
    core.ChangeSet(model).new_plan_contexts()
    return model


SITE = {"tool": "set_site", "latitude": 58.6, "longitude": 15.0, "crs": "EPSG:3006", "eastings": 500000, "northings": 6500000, "elevation": 10}


class WallAxisTest(unittest.TestCase):
    def test_a_wall_adds_no_context(self):
        """What two people both do in the same version when each draws a wall, in a file without a Plan context, changes nothing they
        share: neither IfcProject and its contexts nor the map conversions. An arc, a split and a wall of a facade likewise."""
        for schema in SCHEMAS:
            for site in ((), (SITE,)):
                with self.subTest(schema=schema, site=bool(site)):
                    model = house(schema)
                    if site:
                        run(model, *site)
                    shared = lambda: [str(e) for c in ("IfcProject", "IfcRepresentationContext") + (() if schema == "IFC2X3" else ("IfcCoordinateOperation",)) for e in model.by_type(c)]  # noqa: E731
                    before = shared()
                    run(model, *walls(), {"tool": "create_wall", "storey": "Plan 1", "start": [10, 0], "end": [14, 0], "through": [12, 1], "thickness": 0.2, "height": 3})
                    run(model, {"tool": "split_wall", "id": model.by_type("IfcWall")[2].GlobalId, "at": 2})
                    self.assertEqual(shared(), before)
                    self.assertEqual({where(w) for w in model.by_type("IfcWall")}, {("Model", "Axis", "GRAPH_VIEW")})
                    self.assertEqual(rule_errors(model), [])

    def test_a_new_model_has_its_plan(self):
        for schema in SCHEMAS[1:]:
            model = core.new_model(schema)
            core.ChangeSet(model).new_plan_contexts()
            before = len(model.by_type("IfcRepresentationContext"))
            run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, *walls(),
                {"tool": "create_dimension", "container": "Plan 1", "points": [[0, 0, 0], [6, 0, 0]]})
            self.assertEqual({where(w) for w in model.by_type("IfcWall")}, {("Plan", "Axis", "GRAPH_VIEW")})
            self.assertEqual(len(model.by_type("IfcRepresentationContext")), before)
            self.assertEqual(rule_errors(model), [])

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
                model = planned(schema)
                run(model, *walls(), {"tool": "create_wall", "storey": "Plan 1", "start": [10, 0], "end": [14, 0], "through": [12, 1], "thickness": 0.2, "height": 3},
                    {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "path": [[0, 9, 2], [3, 9, 2]]}})
                self.assertEqual({where(w) for w in model.by_type("IfcWall")}, {("Plan", "Axis", "GRAPH_VIEW")})
                self.assertEqual(where(model.by_type("IfcBeam")[0]), ("Model", "Axis", "GRAPH_VIEW"))
                self.assertEqual(sum(1 for c in model.by_type("IfcGeometricRepresentationContext", include_subtypes=False)), 2)
                self.assertEqual(rule_errors(model), [])

    def test_a_georeferenced_model(self):
        model = planned("IFC4")
        run(model, SITE, *walls())
        self.assertEqual(sorted(c.SourceCRS.ContextType for c in model.by_type("IfcMapConversion")), ["Model", "Plan"])
        self.assertEqual(rule_errors(model), [])

    def test_the_readers_take_both(self):
        """The same steps on a model whose walls stand in either context, and in both, give the same."""
        for schema in ("IFC2X3", "IFC4"):
            got = {}
            for form in ("plan", "model", "mixed", "none"):
                model = house(schema) if form == "none" else planned(schema)
                run(model, *walls((0, 1)))
                if form in ("model", "mixed"):
                    self.older(model)
                run(model, *walls((2, 3)))
                if form == "model":
                    self.older(model)
                name = {w.Name: w for w in model.by_type("IfcWall")}
                kind = run(model, {"tool": "define_type", "kind": "wall", "name": "YV", "layers": [{"material": "Concrete", "thickness": 0.15}, {"material": "Wool", "thickness": 0.2}]}).refs["new-1"].GlobalId
                cs = run(model, {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"name": "101", "at": [2, 2]}]},
                         {"tool": "transform_elements", "ids": [name["Wall 1"].GlobalId], "dx": 1, "dy": 0, "dz": 0, "follow": True},
                         {"tool": "edit_element", "id": name["Wall 0"].GlobalId, "thickness": 0.3},
                         {"tool": "split_wall", "id": name["Wall 2"].GlobalId, "at": 2},
                         {"tool": "change_type", "ids": [name["Wall 3"].GlobalId], "type": kind},
                         {"tool": "create_dimension", "container": "Plan 1", "points": [[0, 0, 0], [6, 0, 0]]},
                         *([] if schema == "IFC2X3" else [{"tool": "create_drawing", "name": "Plan", "target_view": "PLAN_VIEW", "target_scale": 50, "storey": "Plan 1",
                          "camera": {"location": [3, 2, 1.1], "axis": [0, 0, 1], "ref_direction": [1, 0, 0]}, "volume": {"width": 10, "height": 8, "near": 0, "far": 2}}]))
                self.assertEqual(rule_errors(model), [])
                fact = core.facts(model)
                got[form] = {k: fact[k] for k in ("elements", "rooms") if k in fact}, [dict(r, walls=[model.by_id(i).Name for i in r["walls"]], id=None, space=None) for r in core.topology(model)[0].get("rooms") or ()], [re.sub(r"#[0-9]+", "#", n) for n in cs.notes]
            self.assertEqual(got["plan"], got["model"])
            self.assertEqual(got["plan"], got["mixed"])
            self.assertEqual(got["plan"], got["none"])


if __name__ == "__main__":
    unittest.main()
