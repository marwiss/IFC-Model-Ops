# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of shape.line (1.77.0), the part of a lying profile that its element's line runs along (IFC's CardinalPoint), and of a strip footing
with its top under the wall's base, in IFC2X3, IFC4 and IFC 4.3.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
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
from test_change_type import heights, profiled  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import SCHEMAS, made, wall  # noqa: E402


def beam(line, **more):
    return dict({"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": "B", "at": [0, 0], "z": 3, "shape": {"profile": "rectangle", "x": 0.2, "y": 0.4, "along": "x", "depth": 4, "line": line}}, **more)


class ProfileLineTest(unittest.TestCase):
    def apply(self, model, *ops):
        cs = core.ChangeSet(model)
        cs.apply(list(ops))
        self.assertEqual(rule_errors(model), [])
        return cs

    def test_own_shape(self):
        """The body hangs under a line at its top and stands on one at its underside, and the measures and other sizes follow the line."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([beam("top"), beam("middle"), beam("bottom"), beam(None)], schema)
                e = [cs.refs["new-%d" % i] for i in range(1, 5)]
                self.assertEqual([heights(x) for x in e], [(2.6, 3.0), (2.8, 3.2), (3.0, 3.4), (2.8, 3.2)])
                read = lambda x: (lambda p: (p["base"], p["shape"]["line"]))(core.ChangeSet(model).shape_parameters(x))  # noqa: E731
                self.assertEqual([read(x) for x in e], [(3.0, "top"), (3.0, "middle"), (3.0, "bottom"), (3.0, "middle")])
                self.apply(model, {"tool": "edit_element", "id": e[0].GlobalId, "shape": {"y": 0.6}}, {"tool": "edit_element", "id": e[1].GlobalId, "shape": {"line": "top"}},
                           {"tool": "edit_element", "id": e[2].GlobalId, "shape": {"line": "middle", "y": 0.2}, "base": 2})
                self.assertEqual([heights(x) for x in e[:3]], [(2.4, 3.0), (2.8, 3.2), (1.9, 2.1)], "a line that changes leaves the body where it is")
                self.assertEqual([read(x) for x in e[:3]], [(3.0, "top"), (3.2, "top"), (2.0, "middle")])
                for shape, words in (({"line": "side"}, "top, middle or bottom"),):
                    with self.assertRaisesRegex(core.DataspatiumError, words):
                        core.ChangeSet(model).apply([{"tool": "edit_element", "id": e[0].GlobalId, "shape": shape}])
                with self.assertRaisesRegex(core.DataspatiumError, "straight, lying profile"):
                    made([beam("top", shape={"profile": "rectangle", "x": 0.2, "y": 0.4, "depth": 4, "line": "top"})], schema)

    def test_type(self):
        """With a type's profile the line is the usage's CardinalPoint, and it stays where it is when the type or its profile changes."""
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                shape = {"profile": "type", "along": "x", "depth": 4}
                model, cs = made([profiled("beam", "B1", 0.2, 0.4), profiled("beam", "B2", 0.2, 0.6), beam(None, type="new-1", shape=dict(shape, line="top")), beam(None, type="new-1", shape=shape)], schema)
                a, b = cs.refs["new-3"], cs.refs["new-4"]
                point = lambda x: next(r.RelatingMaterial.CardinalPoint for r in x.HasAssociations if r.is_a("IfcRelAssociatesMaterial"))  # noqa: E731
                self.assertEqual((point(a), point(b), heights(a), heights(b)), (8, 5, (2.6, 3.0), (2.8, 3.2)))
                self.apply(model, {"tool": "change_type", "ids": [a.GlobalId, b.GlobalId], "type": cs.refs["new-2"].GlobalId})
                self.assertEqual((point(a), point(b), heights(a), heights(b)), (8, 5, (2.4, 3.0), (2.7, 3.3)))
                self.apply(model, {"tool": "edit_type", "id": cs.refs["new-2"].GlobalId, "profile": {"profile": "rectangle", "x": 0.2, "y": 0.2}}, {"tool": "edit_element", "id": b.GlobalId, "shape": {"line": "bottom"}})
                self.assertEqual((point(a), point(b), heights(a), heights(b)), (8, 2, (2.8, 3.0), (2.9, 3.1)))

    def test_footing_below(self):
        """create_footings' below puts the top under the wall's base, with a type's profile too."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                steps = [wall([0, 0], [4, 0]), {"tool": "create_footings", "ids": ["new-1"], "width": 0.6, "depth": 0.3, "below": 0.25}]
                if schema != "IFC2X3":
                    steps += [profiled("footing", "F1", 0.6, 0.3), {"tool": "create_footings", "ids": ["new-1"], "type": "new-3", "below": 0.25}]
                model, cs = made(steps, schema)
                self.assertEqual([heights(f) for f in model.by_type("IfcFooting")], [(-0.55, -0.25)] * (1 if schema == "IFC2X3" else 2))
                self.assertEqual(rule_errors(model), [])
                with self.assertRaisesRegex(core.DataspatiumError, "below is how far"):
                    made(steps[:1] + [dict(steps[1], below=-1)], schema)


if __name__ == "__main__":
    unittest.main()
