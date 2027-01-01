# SPDX-License-Identifier: AGPL-3.0-or-later
"""The form of a wall or a slab that is built up in parts changed in one change set, by the rules it was built up by (P-3295, 1.175.0)."""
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
import ifcopenshell  # noqa: E402
import test_layer_parts as walls  # noqa: E402
import test_slab_parts as slabs  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import measure  # noqa: E402
from test_layer_parts import parts  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

FALLS = {"drains": [[1.5, 2], [4.5, 2]], "fall": 1.5, "underside": "level"}


def drawn(e):
    """What the parts of an element are: class, name, material and measures of each, without their GlobalIds."""
    return sorted((p.is_a(), str(p.Name), str(walls.material(p)), round(measure(p)[0], 5), *[round(v, 3) for v in core._ChangeSet(e.file).world_points(p)[0]]) for p in parts(e))


def facts(model, guid):
    return core.ChangeSet(model).layer_parts_facts([guid])[0]


class RebuiltPartsTest(unittest.TestCase):
    def rebuilt(self, model, guid, change, rules):
        """Changes what is built up by rules in one change set, and holds it to the same change made before it is built up."""
        plain = ifcopenshell.file.from_string(model.to_string())
        run(plain, change, {"tool": "layers_to_parts", "ids": [guid], "layers": rules})
        run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": rules})
        told = facts(model, guid)
        self.assertEqual((told["refused"], told["lost"], told["unknown"]), (None, [], []))
        self.assertEqual(told["remade"], len(parts(model.by_guid(guid))))
        errors = rule_errors(model)
        run(model, {"tool": "parts_to_layers", "ids": [guid]}, change, {"tool": "layers_to_parts", "ids": [guid]})
        self.assertEqual(drawn(model.by_guid(guid)), drawn(plain.by_guid(guid)))
        self.assertEqual(rule_errors(model), errors)
        return told

    def wall(self, schema, ops, unit=None):
        model = house(schema)
        if unit:
            run(model, {"tool": "set_units", "length": unit, "convert": True})
        return model, run(model, *ops).refs["new-2"].GlobalId

    def test_a_wall_changed(self):
        """Longer, higher, with another opening, leaning, curved and in a corner: as if it had been built up after the change."""
        wide = dict(walls.RULES[2], spacing=0.45, thickness=0.06, top_plates=2, header=0.22)
        own = [walls.RULES[0], dict(walls.RULES[1], width=0.9), wide, {"layer": 4, "as": "membrane"}, {"layer": 5, "as": "none"}]
        bare = [{"layer": 2, "as": "insulation"}, {"layer": 3, "as": "frame"}, {"layer": 5, "as": "cladding"}]
        straight, longer = walls.layered((0, 0), (4, 0), name="W"), {"end": [6.5, 0]}
        cases = {"longer": ([walls.TYPE, straight, walls.WINDOW], longer, walls.RULES), "own rules": ([walls.TYPE, straight, walls.WINDOW], longer, own), "frame alone": ([walls.TYPE, straight], longer, bare),
                 "higher": ([walls.TYPE, straight, walls.WINDOW], {"height": 3.1}, walls.RULES), "leaning": ([walls.TYPE, dict(straight, slant=10)], longer, walls.RULES),
                 "corner": ([walls.TYPE, straight, walls.layered((0, 0), (0, 3))], longer, walls.RULES),
                 "door": ([walls.TYPE, straight, walls.WINDOW], {"tool": "create_opening", "offset": 3, "width": 0.5, "height": 0.6, "sill": 1, "fill": None}, walls.RULES)}
        for schema in SCHEMAS:
            for name, (ops, change, rules) in cases.items():
                if schema != "IFC4" and name not in ("longer", "larger"):
                    continue
                with self.subTest(schema, case=name):
                    model, guid = self.wall(schema, ops, "mm" if name == "higher" else None)
                    change = dict(change, wall_id=guid) if "tool" in change else dict({"tool": "edit_element", "id": guid}, **change)
                    told = self.rebuilt(model, guid, change, rules)
                    self.assertEqual(told["unsure"], [])
                    self.assertEqual(next(r for r in told["rules"] if r["as"] == "frame").get("spacing"), 0.45 if name == "own rules" else 0.6)

    def test_a_curved_wall_changed(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, guid = self.wall(schema, [walls.TYPE, dict(walls.layered((0, 0), (4, 0), name="W"), through=[2, 0.8])])
                self.rebuilt(model, guid, {"tool": "edit_element", "id": guid, "height": 3.0}, walls.RULES)

    def test_a_slab_changed(self):
        """Larger, with another opening, sloping, with joists of their own way and with falls over a level underside."""
        larger = {"outline": [[0, 0], [7.3, 0], [7.3, 4], [0, 4]]}
        turned = [slabs.RULES[1], dict(slabs.FRAME, direction=0, spacing=0.4, thickness=0.07)]
        skewed = [dict(slabs.FRAME, direction=30)]
        cases = {"larger": ([slabs.TYPE, slabs.slab(), slabs.HOLE], larger, slabs.RULES), "turned": ([slabs.TYPE, slabs.slab()], larger, turned), "skewed": ([slabs.TYPE, slabs.slab()], larger, skewed),
                 "opening": ([slabs.TYPE, slabs.slab()], {"tool": "create_slab_opening", "at": [2, 1], "width": 1.5, "length": 1}, slabs.RULES),
                 "sloping": ([slabs.TYPE, slabs.slab(slope={"direction": 90, "angle": 10})], larger, slabs.RULES), "inner corner": ([slabs.TYPE, slabs.slab(slabs.ELL)], larger, slabs.RULES),
                 "falls": ([slabs.TYPE, slabs.slab(falls=FALLS)], larger, [{"layer": 2, "as": "sheet"}, {"layer": 3, "as": "insulation", "taper": True}])}
        for schema in SCHEMAS:
            for name, (ops, change, rules) in cases.items():
                if schema != "IFC4" and name not in ("longer", "larger"):
                    continue
                with self.subTest(schema, case=name):
                    model, guid = self.wall(schema, ops, "mm" if name == "larger" else None)
                    change = dict(change, slab_id=guid) if "tool" in change else dict({"tool": "edit_element", "id": guid}, **change)
                    self.assertEqual(self.rebuilt(model, guid, change, rules)["unsure"], [])

    def test_what_is_told_and_refused(self):
        up, back = {"tool": "layers_to_parts"}, {"tool": "parts_to_layers"}
        model, guid = self.wall("IFC4", [walls.TYPE, walls.layered((0, 0), (4, 0), name="W"), walls.WINDOW])
        refused(self, model, "only for what parts_to_layers took back earlier in the same change set", dict(up, ids=[guid]))
        self.assertIn("is no wall or slab that layers_to_parts built up", facts(model, guid)["refused"])
        run(model, dict(up, ids=[guid], layers=walls.RULES))
        kept = model.to_string()
        told = facts(model, guid)
        self.assertEqual(model.to_string(), kept)  # nothing is changed by asking
        self.assertEqual(told["rules"][2], {"layer": 3, "as": "frame", "spacing": 0.6, "thickness": 0.045, "top_plates": 1, "header": 0.195, "material": "C24", "material_category": "wood", "fill": True})
        w = model.by_guid(guid)
        stud = next(p for p in parts(w, "IfcMember") if p.Name == "Stud")
        plate = parts(w, "IfcPlate")[0]
        run(model, {"tool": "set_properties", "ids": [plate.GlobalId], "pset": "Pset_PlateCommon", "properties": {"Reference": "G1"}},
            {"tool": "transform_elements", "ids": [stud.GlobalId], "dx": 0.1, "dy": 0})
        told = facts(model, guid)
        self.assertEqual((told["rules"], told["unknown"], len(told["lost"])), (None, ["the frame in layer 3 is not as the rules lay it"], 2))
        longer = {"tool": "edit_element", "id": guid, "end": [6, 0]}
        refused(self, model, "would be lost", dict(back, ids=[guid]), longer, dict(up, ids=[guid]))
        refused(self, model, "the frame in layer 3 is not as the rules lay it. Give a rule per layer", dict(back, ids=[guid], lose=True), longer, dict(up, ids=[guid]))
        # a wall with one sheet and no stud between its ends says too little, and that is told
        model, guid = self.wall("IFC4", [walls.TYPE, walls.layered((0, 0), (0.5, 0), name="W")])
        run(model, dict(up, ids=[guid], layers=walls.RULES))
        self.assertEqual(len(facts(model, guid)["unsure"]), 2)
        cs = run(model, dict(back, ids=[guid]), dict(longer, id=guid), dict(up, ids=[guid]))
        self.assertTrue(any("too short to tell the spacing of its frame, so 0.6 m is taken" in n for n in cs.notes))
        # with another type meanwhile the rules are of other layers
        other = dict(walls.TYPE, name="YV2", layers=walls.TYPE["layers"][:3])
        refused(self, model, "has other layers than when it was built up", other, dict(back, ids=[guid]), {"tool": "change_type", "ids": [guid], "type": "new-1"}, dict(up, ids=[guid]))


if __name__ == "__main__":
    unittest.main()
