# SPDX-License-Identifier: AGPL-3.0-or-later
"""Steps written with one version of the core and applied again with another (1.82.0): what they name is found again, or refused."""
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
from test_shapes import SCHEMAS, house  # noqa: E402

BOX = [[0, 0], [6, 0], [6, 4], [0, 4]]
WALLS = [{"tool": "create_wall", "storey": "Plan 1", "name": "Wall %d" % i, "start": BOX[i], "end": BOX[(i + 1) % 4], "thickness": 0.2, "height": 3} for i in range(4)]
ROOM = {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"name": "101", "at": [2, 2]}]}


def column(x, name="Post"):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": name, "at": [x, 1],
            "shape": {"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 3}}


def rename(given, name="Named"):
    return {"tool": "set_attributes", "items": [{"id": given, "name": name}]}


class ReplayTest(unittest.TestCase):
    def apply(self, model, steps, cid=None, **more):
        cs = core.ChangeSet(model, changeset_id=cid, **more)
        cs.apply(steps)
        return cs

    def test_early_joins_leave_the_numbers_of_a_step(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = self.apply(model, WALLS + [ROOM], "cs-1")
                self.assertEqual(model.by_guid(core.derived_global_id("cs-1", 5, 1)).is_a(), "IfcSpace", "as before 1.77.0")
                joins = model.by_type("IfcRelConnectsPathElements")
                self.assertEqual([r.GlobalId for r in joins], [core.derived_global_id("cs-1", 0, n) for n in range(1, 5)])
                self.assertEqual(len({g for _, _, g in cs.derived}), len(cs.derived))

    def chain(self, schema, before):
        """A model of three posts by a change set as another version would have made it: `before` more things first in it."""
        model = house(schema)
        kept = model.get_max_id()
        self.apply(model, before + [column(1), column(3), column(5)], "cs-1")
        return model, kept, sorted((e for e in model.by_type("IfcColumn") if e.Name == "Post"), key=lambda e: e.ObjectPlacement.RelativePlacement.Location.Coordinates[0])

    def test_found_again(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                then, kept, posts = self.chain(schema, [])
                for given in (posts[1].id(), posts[1].GlobalId):
                    named = core.named_in(then, [rename(given)])
                    self.assertEqual([(r["step"], r["given"], r["ifc_class"], r["name"]) for r in named], [(1, given, "IfcColumn", "Post")])
                    now, _, moved = self.chain(schema, [column(9)])
                    cs = self.apply(now, [rename(given)], written={"core": "1.71.0", "named": named, "kept": kept})
                    self.assertEqual([e.Name for e in moved], ["Post", "Named", "Post", "Post"], "the one in its place, not the one of its number")
                    self.assertEqual(len(cs.notes), 1)
                    self.assertIn("when the step was written, which is", cs.notes[0])

    def test_the_same_model_says_nothing(self):
        then, kept, posts = self.chain("IFC4", [])
        named = core.named_in(then, [rename(posts[2].id())])
        cs = self.apply(then, [rename(posts[2].id())], written={"core": None, "named": named, "kept": kept})
        self.assertEqual((posts[2].Name, cs.notes), ("Named", []))
        self.assertEqual(cs.named, named, "the change set keeps the same records")

    def test_refused(self):
        then, kept, posts = self.chain("IFC4", [])
        given = posts[1].id()
        told = {"core": "1.71.0", "named": core.named_in(then, [rename(given)]), "kept": kept}
        now = house("IFC4")
        self.apply(now, [column(2.4), column(3.5)], "cs-2")
        with self.assertRaisesRegex(core.ModelOpsError, r"step 1 \(set_attributes\): #%d was IfcColumn 'Post' at \(3.00, 1.00, 0.00\).*2 of that class and name" % given):
            self.apply(now, [rename(given)], written=told)
        now, _, _ = self.chain("IFC4", [column(9)])
        for written in ({"core": "1.71.0", "kept": kept}, {}):
            with self.assertRaisesRegex(core.ModelOpsError, "is a STEP id that an earlier step gave"):
                self.apply(now, [rename(given)], written=written)
        cs = self.apply(now, [rename(posts[0].GlobalId)], written={})
        self.assertIn("check that it is the right one", cs.notes[0])
        self.apply(now, [rename(given)], written={"core": core.__version__})
        storey = now.by_type("IfcBuildingStorey")[0]
        self.apply(now, [rename(storey.id(), "Plan A")], written={"kept": kept})
        self.assertEqual(storey.Name, "Plan A", "what the chain began with keeps its STEP id")
        for bad in ([], {"cores": 1}, {"kept": True}, {"named": [{"given": 1}]}):
            with self.assertRaises(core.ModelOpsError):
                core.ChangeSet(now, written=bad)

    def test_moved_by_a_changed_step(self):
        """An earlier step changed by hand: the element keeps its GlobalId and is taken where it stands now, with a note."""
        then, kept, posts = self.chain("IFC4", [])
        named = core.named_in(then, [rename(posts[2].id())])
        now = house("IFC4")
        self.apply(now, [column(1), column(3), column(6)], "cs-1")
        cs = self.apply(now, [rename(posts[2].id())], written={"named": named, "kept": kept})
        self.assertEqual([e.Name for e in now.by_type("IfcColumn")], ["Post", "Post", "Named"])
        self.assertIn("stands 1.00 m from where it stood", cs.notes[0])

    def test_a_profile_by_its_step_id(self):
        then, _, _ = self.chain("IFC4", [])
        profile = then.by_type("IfcRectangleProfileDef")[0]
        record = core.named_in(then, [{"tool": "x", "id": profile.id()}])[0]
        self.assertEqual((record["guid"], record["ifc_class"], record["at"]), (None, "IfcRectangleProfileDef", None))


if __name__ == "__main__":
    unittest.main()
