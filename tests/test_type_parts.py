# SPDX-License-Identifier: AGPL-3.0-or-later
"""A type made of parts, from a whole that is drawn, and occurrences set out from it (P-2635, 1.133.0): a road sign that stands by itself, a
steel node in two levels with many bolts alike, and a door in an opening, in IFC4 and IFC 4.3."""
import collections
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
import ifcopenshell.validate  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import box, measure  # noqa: E402
from test_parts import wall  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

SCHEMAS = ("IFC4", "IFC4X3")


def piece(cls, name, at, z, x, y, depth, **more):
    return dict({"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "name": name, "at": at, "z": z, "shape": {"profile": "rectangle", "x": x, "y": y, "depth": depth}}, **more)


def parts(e):
    return core.ChangeSet.own_parts(e)


def leaves(e):
    below = parts(e)
    return [x for p in below for x in leaves(p)] if below else [e]


def volume(e):
    return sum(measure(p)[0] for p in leaves(e))


class TypePartsTest(unittest.TestCase):
    def valid(self, model):
        self.assertEqual(rule_errors(model), [])
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        self.assertEqual([x["message"] for x in log.statements], [])

    def alike(self, a, b):
        """An occurrence is as another one, only elsewhere: its parts by name, class, type and size, and its volume."""
        rows = lambda e: sorted((p.Name, p.is_a(), el.get_type(p).id(), [round(q - o, 3) + 0.0 for q, o in zip(box(p)[1], box(p)[0])]) for p in leaves(e))  # noqa: E731
        self.assertEqual(rows(a), rows(b))
        self.assertAlmostEqual(volume(a), volume(b), 6)

    def test_a_road_sign(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, piece("IfcMember", "Post", [2, 2], 0, 0.08, 0.08, 3, predefined_type="POST" if schema != "IFC4" else "POST"), piece("IfcPlate", "Board", [2, 2.05], 2.3, 0.6, 0.01, 0.6),
                         piece("IfcFooting", "Base", [2, 2], -0.6, 0.4, 0.4, 0.6, predefined_type="PAD_FOOTING"),
                         {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3"], "name": "Sign", "object_type": "Road sign", "predefined_type": "USERDEFINED"})
                sign, was = cs.refs["new-4"], [box(cs.refs["new-%d" % i]) for i in (1, 2, 3)]
                facts = core.facts(model)
                cs = run(model, {"tool": "define_type_from_element", "id": sign.GlobalId, "name": "Sign A"})
                t = cs.refs["new-1"]
                self.assertEqual((t.is_a(), t.Name, el.get_type(sign)), ("IfcElementAssemblyType", "Sign A", t))
                self.assertEqual([(p.Name, p.is_a(), p.Representation, el.get_type(p).Name) for p in parts(t)],
                                 [("Post", "IfcMember", None, "Post"), ("Board", "IfcPlate", None, "Board"), ("Base", "IfcFooting", None, "Base")])
                self.assertEqual([box(p) for p in parts(sign)], was, "nothing moved")
                self.assertEqual({r.RelatingObject.id() for p in parts(sign) for r in p.IsDeclaredBy}, {p.id() for p in parts(t)})
                now = core.facts(model)
                self.assertEqual([x["element"] for x in now["elements"]], [x["element"] for x in facts["elements"]], "the type's parts are not built")
                count = 5
                cs = run(model, *({"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcElementAssembly", "name": "Sign %d" % i, "type": t.GlobalId, "at": [10 * i, 1], "z": 0.5, "rotation": 90 * i} for i in range(1, count)))
                for i in range(1, count):
                    e = cs.refs["new-%d" % i]
                    self.assertAlmostEqual(volume(e), volume(sign), 6)
                    self.assertEqual([p.Name for p in parts(e)], ["Post", "Board", "Base"])
                    self.assertEqual({el.get_container(p).Name for p in parts(e)}, {"Plan 1"})
                self.assertEqual(box(parts(cs.refs["new-1"])[0])[0][2], 0.5)
                self.assertEqual({len(el.get_types(el.get_type(p))) for p in parts(sign)}, {count + 1}, "the occurrences and the type's own part")
                self.assertEqual(len(model.by_type("IfcExtrudedAreaSolid")), 3, "the shapes are in the types alone")
                self.valid(model)
                run(model, {"tool": "copy_elements", "ids": [sign.GlobalId], "dx": 0, "dy": 5, "dz": 0})
                copied = [e for e in model.by_type("IfcElementAssembly") if el.get_type(e) == t][-1]
                self.alike(sign, copied)
                self.assertTrue(all(p.IsDeclaredBy for p in parts(copied)))
                self.valid(model)
                run(model, {"tool": "delete_elements", "ids": [e.GlobalId for e in el.get_types(t)] + [t.GlobalId], "confirm": True})
                self.assertFalse([e for e in model.by_type("IfcElement")], "with the type go its parts")
                self.assertFalse(model.by_type("IfcRelDefinesByObject"))
                self.valid(model)

    def test_a_steel_node(self):
        """Two levels: a node of two plates, each a plate with four bolts alike."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                steps, n = [], 0
                for side in (0, 1):
                    steps.append(piece("IfcPlate", "Gusset", [1 + side * 0.5, 1], 1, 0.3, 0.02, 0.4))
                    first = n + 1
                    steps += [piece("IfcMechanicalFastener", "Bolt", [0.9 + side * 0.5 + 0.2 * (k % 2), 1], 1.1 + 0.2 * (k // 2), 0.02, 0.06, 0.02, predefined_type="BOLT") for k in range(4)]
                    steps.append({"tool": "create_assembly", "ids": ["new-%d" % i for i in range(first, first + 5)], "name": "Plate with bolts"})
                    n += 6
                cs = run(model, *steps, {"tool": "create_assembly", "ids": ["new-6", "new-12"], "name": "Node"}, {"tool": "define_type_from_element", "id": "new-13", "name": "Node 1"})
                node, t = cs.refs["new-13"], cs.refs["new-14"]
                self.assertEqual([p.Name for p in parts(t)], ["Plate with bolts 1", "Plate with bolts 2"])
                self.assertTrue(any("numbered" in x for x in cs.notes), cs.notes)
                inner = {el.get_type(p) for p in parts(t)}
                self.assertEqual(len(inner), 1, "the two are alike, so they are of one type")
                self.assertEqual([p.Name for p in parts(inner.pop())], ["Gusset", "Bolt 1", "Bolt 2", "Bolt 3", "Bolt 4"])
                self.assertEqual(collections.Counter(len(el.get_types(x)) for x in model.by_type("IfcMechanicalFastenerType")), {8 + 4: 1})
                self.valid(model)
                cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcElementAssembly", "name": "Node B", "type": t.GlobalId, "at": [6, 6], "z": 2, "rotation": 45})
                other = cs.refs["new-1"]
                self.assertEqual(len(leaves(other)), 10)
                self.assertAlmostEqual(volume(other), volume(node), 6)
                self.assertAlmostEqual(volume(node), 2 * (0.3 * 0.02 * 0.4 + 4 * 0.02 * 0.06 * 0.02), 6)
                self.valid(model)

    def test_a_door(self):
        """A door drawn as a frame, a leaf and a handle, set out in an opening, without a shape of its own."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, piece("IfcBuildingElementProxy", "Frame left", [0.025, 9], 0, 0.05, 0.1, 2.1), piece("IfcBuildingElementProxy", "Leaf", [0.475, 9], 0, 0.85, 0.05, 2.05),
                         piece("IfcDiscreteAccessory", "Handle", [0.85, 9.05], 1, 0.12, 0.05, 0.02), piece("IfcBuildingElementProxy", "Frame right", [0.925, 9], 0, 0.05, 0.1, 2.1),
                         {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3", "new-4"], "name": "Door"}, {"tool": "change_class", "ids": ["new-5"], "ifc_class": "IfcDoor", "predefined_type": "DOOR"})
                door = model.by_type("IfcDoor")[0]
                was = [box(p) for p in parts(door)]
                cs = run(model, {"tool": "define_type_from_element", "id": door.GlobalId, "name": "D 9x21"})
                t = cs.refs["new-1"]
                self.assertEqual((t.is_a(), [p.Name for p in parts(t)]), ("IfcDoorType", ["Frame left", "Leaf", "Handle", "Frame right"]))
                self.assertEqual([box(p) for p in parts(door)], was, "nothing moved")
                self.assertEqual([round(v, 6) for v in (door.OverallWidth, door.OverallHeight)], [0.95, 2.1])
                thick = 0.2
                cs = run(model, dict(wall((0, 0), (6, 0)), thickness=thick), {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "sill": 0, "type": t.GlobalId, "name": "Door 1"},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "sill": 0, "type": t.GlobalId, "name": "Door 2", "side": "right"})
                for r in ("new-2", "new-3"):
                    e = cs.refs[r]
                    self.assertTrue(e.is_a("IfcDoor") and e.FillsVoids)
                    self.assertIsNone(e.Representation)
                    self.assertAlmostEqual(volume(e), volume(door), 6)
                    low, high = zip(*(box(p) for p in parts(e)))
                    at = 2 if r == "new-2" else 4
                    self.assertGreaterEqual(min(v[0] for v in low), at - 0.001)
                    self.assertLessEqual(max(v[0] for v in high), at + 0.951)
                    frame = [box(p) for p in parts(e) if p.Name.startswith("Frame")]
                    self.assertEqual({(lo[2], hi[2]) for lo, hi in frame}, {(0, 2.1)})
                    side = 1 if r == "new-2" else 0
                    self.assertEqual({abs((lo, hi)[side][1]) for lo, hi in frame}, {thick / 2}, "flush with the wall's face")
                    handle, leaf = (next(box(p) for p in parts(e) if p.Name == n) for n in ("Handle", "Leaf"))
                    self.assertGreater((handle[side][1] - leaf[side][1]) * (1 if side else -1), 0, "the side it opens toward faces the wall's face")
                self.valid(model)
                refused(self, model, "made of parts", {"tool": "swap_fill", "id": cs.refs["new-2"].GlobalId, "fill": "window"})

    def test_what_a_type_cannot_hold(self):
        model = house("IFC4X3")
        cs = run(model, wall((0, 0), (4, 0)), piece("IfcMember", "Post", [2, 2], 0, 0.1, 0.1, 3), {"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "W"})
        refused(self, model, "follows its length", {"tool": "define_type_from_element", "id": cs.refs["new-3"].GlobalId})
        self.assertFalse(model.by_type("IfcTypeObject"), "nothing was made of a refused step")
        model = house("IFC2X3")
        cs = run(model, piece("IfcMember", "Post", [2, 2], 0, 0.1, 0.1, 3), {"tool": "create_assembly", "ids": ["new-1"], "name": "W"})
        refused(self, model, "IFC4 or later", {"tool": "define_type_from_element", "id": cs.refs["new-2"].GlobalId, "name": "T"})


if __name__ == "__main__":
    unittest.main()
