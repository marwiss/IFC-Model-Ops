# SPDX-License-Identifier: AGPL-3.0-or-later
"""A slab that another element or a plane cuts, built up in parts that are cut as it is, and taken back (P-3294, 1.176.0)."""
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
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import measure  # noqa: E402
from test_layer_parts import parts  # noqa: E402
from test_rebuilt_parts import drawn, facts  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_slab_parts import FRAME, HOLE, RULES, TYPE, slab, state  # noqa: E402
from test_stairs import refused  # noqa: E402

COLUMN = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "name": "C1", "at": [4, 2], "z": -1, "rotation": 30,
          "shape": {"profile": "rectangle", "x": 0.9, "y": 0.7, "depth": 3, "along": "z"}}
#: a slab that leans across the floor, whose underside takes a corner of it: whole sheets, joists and boards too
ABOVE = {"tool": "create_slab", "storey": "Plan 1", "name": "K", "thickness": 0.2, "top": -1.5, "outline": [[-1, -1], [7, -1], [7, 5], [-1, 5]], "slope": {"direction": 0, "angle": 40}}
CASES = {"a column": [COLUMN, {"tool": "clip_elements", "ids": ["new-2"], "by": "new-3"}],
         "a plane": [ABOVE, {"tool": "clip_elements", "ids": ["new-2"], "by": "new-3", "keep": "below"}],
         "both": [COLUMN, {"tool": "clip_elements", "ids": ["new-2"], "by": "new-3"}, ABOVE, {"tool": "clip_elements", "ids": ["new-2"], "by": "new-4", "keep": "below"}]}


class CutSlabPartsTest(unittest.TestCase):
    def cut(self, schema, *ops, floor=None, unit=None):
        model = house(schema)
        if unit:
            run(model, {"tool": "set_units", "length": unit, "convert": True})
        guid = run(model, TYPE, floor or slab(), *ops).refs["new-2"].GlobalId
        return model, guid

    def test_there_and_back(self):
        """The parts are cut as the slab was, together as much as it, and the slab comes back as it was, with what cuts it."""
        for schema in SCHEMAS:
            for name, ops in CASES.items():
                unit = "mm" if name == "both" else None
                with self.subTest(schema, case=name):
                    model, guid = self.cut(schema, *ops, unit=unit)
                    run(model, dict(HOLE, slab_id=guid))
                    e = model.by_guid(guid)
                    before, errors = state(e), rule_errors(model)
                    self.assertLess(before[-1], 24 * 0.277 - 0.277 * 1.5 - 0.05)
                    run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
                    made = parts(e)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in made), before[-1], delta=2e-4 * before[-1])
                    self.assertEqual(rule_errors(model), errors)
                    kinds = {r.RepresentationType for p in made for r in p.Representation.Representations}
                    self.assertTrue(kinds & {"Clipping", "CSG", "SolidModel"}, kinds)
                    for p in made:
                        have = {k: v for q in el.get_psets(p, qtos_only=True).values() for k, v in q.items()}
                        if "NetVolume" in have:
                            self.assertAlmostEqual(have["NetVolume"], measure(p)[0], places=4, msg=p.Name)
                    told = facts(model, guid)
                    self.assertEqual((told["refused"], told["lost"], told["unknown"]), (None, [], []))
                    run(model, {"tool": "parts_to_layers", "ids": [guid]})
                    self.assertEqual(state(model.by_guid(guid)), before)
                    self.assertEqual(rule_errors(model), errors)

    def test_changed_in_one_step(self):
        """By the same rules after a change of its opening: as if built up after the change."""
        ops = CASES["both"]
        plain, guid = self.cut("IFC4", *ops)
        run(plain, dict(HOLE, slab_id=guid), {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
        model, guid = self.cut("IFC4", *ops)
        run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
        run(model, {"tool": "parts_to_layers", "ids": [guid]}, dict(HOLE, slab_id=guid), {"tool": "layers_to_parts", "ids": [guid]})
        self.assertEqual(drawn(model.by_guid(guid)), drawn(plain.by_type("IfcSlab")[0]))

    def test_a_roof(self):
        """A sloping slab cut by a plane and by a column."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                floor = slab(slope={"direction": 90, "angle": 20})
                model, guid = self.cut(schema, *CASES["both"], floor=floor)
                before, errors = state(model.by_guid(guid)), rule_errors(model)
                run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
                made = parts(model.by_guid(guid))
                self.assertTrue(any(p.is_a("IfcMember") for p in made))
                self.assertAlmostEqual(sum(measure(p)[0] for p in made), before[-1], delta=2e-4 * before[-1])
                self.assertEqual(facts(model, guid)["lost"], [])
                run(model, {"tool": "parts_to_layers", "ids": [guid]})
                self.assertEqual(state(model.by_guid(guid)), before)
                self.assertEqual(rule_errors(model), errors)

    def test_what_is_left_out_told_and_refused(self):
        level = dict(ABOVE, slope=None, top=0.0)  # its underside 0.2 m down: two layers of the floor lie wholly above that
        model, guid = self.cut("IFC4", level, {"tool": "clip_elements", "ids": ["new-2"], "by": "new-3", "keep": "below"})
        before = state(model.by_guid(guid))
        cs = run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
        self.assertTrue(any("layer 1, 2 of slab" in n and "lies wholly in what cuts the slab" in n for n in cs.notes), cs.notes)
        made = parts(model.by_guid(guid))
        self.assertAlmostEqual(sum(measure(p)[0] for p in made), before[-1], places=4)
        self.assertEqual(facts(model, guid)["lost"], [])
        joist = next(p for p in made if p.is_a("IfcBeam"))
        name = joist.Name
        run(model, dict(COLUMN, at=[3, 0], rotation=0))
        run(model, {"tool": "clip_elements", "ids": [next(p.GlobalId for p in made if p.is_a("IfcBeam"))], "by": model.by_type("IfcColumn")[0].GlobalId})
        self.assertTrue(any(name in x and "not cut as the slab is" in x for x in facts(model, guid)["lost"]), facts(model, guid)["lost"])
        model, guid = self.cut("IFC4", *CASES["a column"])
        body = next(r for r in model.by_guid(guid).Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]
        body.Operator = "UNION"
        refused(self, model, "is joined to another body or intersected with one", {"tool": "layers_to_parts", "ids": [guid], "layers": [FRAME]})


if __name__ == "__main__":
    unittest.main()
