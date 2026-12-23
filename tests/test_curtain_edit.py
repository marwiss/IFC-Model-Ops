# SPDX-License-Identifier: AGPL-3.0-or-later
"""A curtain wall's lines and panels changed (edit_curtain_wall), 1.59.0, catalogue 1.50.0."""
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
from test_geometry import measure  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402

TYPE = {"tool": "define_type", "kind": "curtain_wall", "name": "CW1", "layers": None, "member_width": 0.06, "member_depth": 0.15, "panel_thickness": 0.03}
PLATE = {"tool": "define_type", "kind": "curtain_wall", "name": "Solid", "layers": None, "member_width": 0.06, "member_depth": 0.15, "panel_material": "Steel", "panel_thickness": 0.05}


def facade(schema, typed=True):
    """A curtain wall 6 by 3 m on [1, 2] to [1, 8], three bays by two rows."""
    model = house(schema)
    run(model, *([TYPE, PLATE] if typed else []), {"tool": "create_element", "ifc_class": "IfcCurtainWall", "name": "F1", **({"type": "new-1"} if typed else {}),
        "curtain": {"start": [1, 2], "end": [1, 8], "height": 3, "base": 0.5, "bays": 3, "rows": 2}})
    return model, model.by_type("IfcCurtainWall")[0]


def grid(model, cw):
    return core._ChangeSet(model).parameters(cw)


def edit(model, cw, **fields):
    return run(model, dict({"tool": "edit_curtain_wall", "id": cw.GlobalId}, **fields))


def parts(cw):
    return {p.Name: p for p in cw.IsDecomposedBy[0].RelatedObjects}


class CurtainEditTest(unittest.TestCase):
    def test_lines(self):
        for schema in SCHEMAS:
            for typed in (True, False):
                with self.subTest(schema, typed=typed):
                    model, cw = facade(schema, typed)
                    w = 0.06 if typed else 0.05
                    p = grid(model, cw)
                    self.assertEqual((p["kind"], p["vertical"], len(p["panels"])), (None, [round(w / 2 + i * (6 - w) / 3, 6) for i in range(4)], 6))
                    guids = {k: v.GlobalId for k, v in parts(cw).items()}
                    n = len(list(model))
                    # A line moved: the fields beside it change, every GlobalId stays and nothing is left over.
                    cs = edit(model, cw, lines=[{"direction": "vertical", "line": 2, "at": 1}])
                    self.assertEqual((len(list(model)), cs.created, cs.deleted), (n, [], []))
                    self.assertEqual({k: v.GlobalId for k, v in parts(cw).items()}, guids)
                    self.assertAlmostEqual(grid(model, cw)["vertical"][1], 1, 6)
                    xs = [q[1] - 2 for q in measure(parts(cw)["F1 Panel 1.1"])[1]]
                    self.assertAlmostEqual(min(xs), w, 3)
                    self.assertAlmostEqual(max(xs), 1 - w / 2, 3)
                    ys = [q[0] for q in measure(parts(cw)["F1 Panel 2.2"])[1]]
                    self.assertAlmostEqual((min(ys) + max(ys)) / 2, 1, 4)
                    self.assertEqual(rule_errors(model), [])
                    # A line added each way: a mullion, transoms and panels like those beside them, and the numbers follow.
                    cs = edit(model, cw, lines=[{"direction": "vertical", "at": 5}, {"direction": "horizontal", "at": 2.5}])
                    p = grid(model, cw)
                    self.assertEqual((len(p["vertical"]), len(p["horizontal"]), len(p["panels"])), (5, 4, 12))
                    self.assertEqual(len(cs.created), 1 + (4 * 4 - 3 * 3) + (12 - 6))
                    now = parts(cw)
                    self.assertEqual(len(now), 5 + 16 + 12)
                    self.assertEqual({k: now[k].GlobalId for k in guids if k != "F1 Mullion 4" and "Transom" not in k},
                                     {k: v for k, v in guids.items() if k != "F1 Mullion 4" and "Transom" not in k})
                    self.assertEqual(now["F1 Mullion 5"].GlobalId, guids["F1 Mullion 4"])
                    if typed:
                        self.assertTrue(all(el.get_type(x) is not None for x in now.values()))
                    self.assertTrue(all(el.get_material(x) is not None for x in now.values()))
                    self.assertTrue(all(core._cs_placement(x.ObjectPlacement) and x.ObjectPlacement.PlacementRelTo == cw.ObjectPlacement for x in now.values()))
                    self.assertEqual(rule_errors(model), [])
                    # A line removed: the field before it takes its place, and what went is listed with its GlobalId.
                    gone = now["F1 Mullion 2"].GlobalId
                    cs = edit(model, cw, lines=[{"direction": "vertical", "line": 2, "remove": True}])
                    self.assertIn(gone, [r["guid"] for r in cs.deleted])
                    self.assertEqual(len(cs.deleted), 1 + 4 + 3)
                    p = grid(model, cw)
                    self.assertEqual((len(p["vertical"]), len(p["panels"])), (4, 9))
                    self.assertEqual(sorted(parts(cw)), sorted(["F1 Mullion %d" % (i + 1) for i in range(4)] + ["F1 Transom %d.%d" % (i + 1, j + 1) for i in range(3) for j in range(4)]
                                                               + ["F1 Panel %d.%d" % (i + 1, j + 1) for i in range(3) for j in range(3)]))
                    q = next(v for v in el.get_psets(cw, qtos_only=True).values())
                    self.assertAlmostEqual(q["Length"], 6, 6)
                    self.assertAlmostEqual(q["Height"], 3, 6)
                    self.assertEqual(rule_errors(model), [])

    def test_panels(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cw = facade(schema)
                solid = next(t for t in model.by_type("IfcPlateType") if t.Name == "Solid")
                guids = {k: v.GlobalId for k, v in parts(cw).items()}
                edit(model, cw, panels=[{"bay": 1, "row": 1, "ifc_class": "IfcDoor"}, {"bay": 2, "row": 1, "type": solid.GlobalId}])
                door, plate = parts(cw)["F1 Panel 1.1"], parts(cw)["F1 Panel 2.1"]
                self.assertEqual({k: v.GlobalId for k, v in parts(cw).items()}, guids)
                self.assertEqual((door.is_a(), el.get_type(plate)), ("IfcDoor", solid))
                self.assertAlmostEqual(door.OverallHeight * core._ChangeSet(model).scale, 1.41, 6)
                xs = [q[0] for q in measure(plate)[1]]
                self.assertEqual((round(min(xs), 4), round(max(xs), 4)), (0.975, 1.025))
                self.assertEqual(rule_errors(model), [])
                # The door follows its field, but is not divided; and it can become a plate again.
                edit(model, cw, lines=[{"direction": "vertical", "line": 2, "at": 1.03}])
                self.assertAlmostEqual(door.OverallWidth * core._ChangeSet(model).scale, 0.94, 6)
                with self.assertRaisesRegex(core.DataspatiumError, "divide"):
                    edit(model, cw, lines=[{"direction": "vertical", "at": 0.5}])
                edit(model, cw, panels=[{"bay": 1, "row": 1, "ifc_class": "IfcPlate", "type": solid.GlobalId}], lines=[{"direction": "horizontal", "line": 2, "at": 2}])
                self.assertEqual(parts(cw)["F1 Panel 1.1"].is_a(), "IfcPlate")
                self.assertEqual(parts(cw)["F1 Panel 1.1"].GlobalId, guids["F1 Panel 1.1"])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cw = facade("IFC4")
        for fields, why in (({}, "nothing"), ({"lines": [{"direction": "vertical", "line": 4, "at": 3}]}, "outer"), ({"lines": [{"direction": "vertical", "line": 9, "at": 3}]}, "lines 1 to 4"),
                            ({"lines": [{"direction": "vertical", "line": 2}]}, "one of them"), ({"lines": [{"direction": "vertical", "line": 2, "at": 5}]}, "order"),
                            ({"lines": [{"direction": "vertical", "at": 2.05}]}, "at least 0.05"), ({"lines": [{"direction": "vertical", "at": 7}]}, "between the outer"),
                            ({"panels": [{"bay": 4, "row": 1, "ifc_class": "IfcDoor"}]}, "bays 1 to 3"), ({"panels": [{"bay": 1, "row": 1}]}, "is given type"),
                            ({"panels": [{"bay": 1, "row": 1, "ifc_class": "IfcWall"}]}, "one of")):
            with self.subTest(fields), self.assertRaisesRegex(core.DataspatiumError, why):
                edit(model, cw, **fields)
        with self.assertRaisesRegex(core.DataspatiumError, "edit_curtain_wall"):
            run(model, {"tool": "edit_element", "id": parts(cw)["F1 Mullion 2"].GlobalId, "shape": {"depth": 2}})


if __name__ == "__main__":
    unittest.main()
