# SPDX-License-Identifier: AGPL-3.0-or-later
"""How many parts layers_to_parts would make of a slab, told before it does (P-3313, 1.178.0): always the number the step then makes."""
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
from test_bent_slab_parts import BOW, DECK_RULES, DECK_TYPE, OUTLINES  # noqa: E402
from test_cut_slab_parts import CASES  # noqa: E402
from test_layer_parts import parts  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_slab_parts import HOLE, ROOF_TYPE, RULES, TYPE, slab  # noqa: E402

KINDS = {"IfcBeam": "frame", "IfcMember": "frame", "IfcPlate": "sheet"}
EVEN = [dict(RULES[0], **{"as": "sheet", "width": 0.9}), {"layer": 2, "as": "insulation"}, {"layer": 3, "as": "insulation"}, {"layer": 4, "as": "cladding", "width": 1.2}]
LEVEL, PARALLEL = ({"drains": [[1.5, 2], [4.5, 2]], "fall": 1.5, "underside": u} for u in ("level", "parallel"))
SLABS = {"straight": (TYPE, slab(), [HOLE], RULES), "slopes": (TYPE, slab(slope={"direction": 90, "angle": 20}), [], RULES), "falls": (TYPE, slab(falls=PARALLEL), [HOLE], EVEN), "falls to one drain": (TYPE, slab(falls=dict(PARALLEL, drains=[[3, 1]])), [], EVEN),
         "falls over a level underside": (DECK_TYPE, slab(falls=LEVEL), [HOLE], DECK_RULES), "curved and cut": (TYPE, slab(BOW), CASES["both"], RULES)}
SLABS.update({"cut by " + k: (TYPE, slab(), v, RULES) for k, v in CASES.items()})
SLABS.update({k: (TYPE, slab(v[0]), [], RULES) for k, v in OUTLINES.items()})


def kind(p):
    t = p.is_a()
    return KINDS.get(t) or ("insulation" if getattr(p, "PredefinedType", None) == "INSULATION" or p.ObjectType == "INSULATION" else "cladding" if t == "IfcCovering" and p.PredefinedType != "MEMBRANE" else "membrane" if t == "IfcCovering" else "solid")


class CountPartsTest(unittest.TestCase):
    def test_as_many_as_are_made(self):
        for schema in SCHEMAS:
            for name, (layered, floor, ops, rules) in SLABS.items():
                unit = "mm" if name in ("falls", "a circle", "cut by both") else None
                with self.subTest(schema, slab=name):
                    model = house(schema)
                    if unit:
                        run(model, {"tool": "set_units", "length": unit, "convert": True})
                    guid = run(model, layered, floor, *ops).refs["new-2"].GlobalId
                    before = model.to_string()
                    told, = core.ChangeSet(model).layer_parts_facts([guid], rules)
                    self.assertEqual(model.to_string(), before, "nothing is changed")
                    self.assertIsNone(told["refused"])
                    done = run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": rules})
                    made = parts(model.by_guid(guid))
                    self.assertEqual(told["parts"], len(made))
                    if schema != "IFC2X3":  # where insulation has no class of its own
                        self.assertEqual(told["made"], {k: sum(kind(p) == k for p in made) for k in {kind(p) for p in made}})
                    self.assertEqual(told["notes"], [n for n in done.notes if n in told["notes"]])
                    self.assertTrue(any("is built up in %d parts" % len(made) in n for n in told["notes"]), told["notes"])

    def test_what_is_refused(self):
        """The reason is the step's own, without its number; a wall is not counted so."""
        model = house("IFC4")
        cs = run(model, TYPE, slab(falls=PARALLEL), dict(slab(), name="B", outline=[[10, 0], [14, 0], [14, 4], [10, 4]]))
        ids = [cs.refs[r].GlobalId for r in ("new-2", "new-3")]
        falls, level = core.ChangeSet(model).layer_parts_facts({"ids": ids}, RULES)
        with self.assertRaises(core.ModelOpsError) as got:
            core.ChangeSet(model).apply([{"tool": "layers_to_parts", "ids": ids[:1], "layers": RULES}])
        self.assertEqual("step 1 (layers_to_parts): " + falls["refused"], str(got.exception))
        self.assertEqual((falls["id"], falls["parts"], falls["made"], level["id"], level["refused"]), (ids[0], None, None, ids[1], None))
        self.assertGreater(level["parts"], 10)
        wall = model.by_type("IfcWall")
        if wall:
            with self.assertRaises(core.ModelOpsError):
                core.ChangeSet(model).layer_parts_facts([wall[0].GlobalId], RULES)

    def test_a_roof(self):
        """A roof's slab, whose rafters go by the roof it is of."""
        model = house("IFC4")
        run(model, ROOF_TYPE, {"tool": "create_roof", "outline": [[0, 0], [8, 0], [8, 6], [0, 6]], "shape": "gable", "pitch": 30, "type": "new-1"})
        guid = next(s.GlobalId for r in model.by_type("IfcRoof") for x in r.IsDecomposedBy for s in x.RelatedObjects if s.is_a("IfcSlab"))
        told, = core.ChangeSet(model).layer_parts_facts([guid], RULES)
        run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
        self.assertEqual((told["refused"], told["parts"]), (None, len(parts(model.by_guid(guid)))))


if __name__ == "__main__":
    unittest.main()
