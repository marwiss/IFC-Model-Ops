# SPDX-License-Identifier: AGPL-3.0-or-later
"""What was made faster in 1.154.0 gives what it gave: a storey's topology in a house of many storeys, without the bodies of the other storeys, and once
for each storey after the steps."""
import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import base_model  # noqa: E402

STOREYS = 4


def house(schema="IFC4"):
    """Storeys with six rooms round a court each, under slabs with a hole over the court."""
    model = base_model(schema)
    names = ["V%d" % (i + 1) for i in range(STOREYS)]
    core.ChangeSet(model).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": n, "elevation": 3.0 * i} for i, n in enumerate(names)], "grid": None}])
    for n in names:
        lines = [((0, y), (12, y)) for y in (0, 4, 8, 12)] + [((x, 0), (x, 12)) for x in (0, 4, 8, 12)]
        ops = [{"tool": "create_wall", "storey": n, "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "%s-%d" % (n, k)} for k, (a, b) in enumerate(lines)]
        ops.append({"tool": "create_slab", "storey": n, "outline": [[0, 0], [12, 0], [12, 12], [0, 12]], "thickness": 0.2, "name": "Slab " + n})
        core.ChangeSet(model).apply(ops)
        slab = next(e for e in model.by_type("IfcSlab") if e.Name == "Slab " + n)
        core.ChangeSet(model).apply([{"tool": "create_slab_opening", "slab_id": slab.id(), "outline": [[4.1, 4.1], [7.9, 4.1], [7.9, 7.9], [4.1, 7.9]], "name": "Court"},
                                     {"tool": "create_spaces", "storey": n, "rooms": [{"at": [x, 2], "name": "Room", "number": "%s-%d" % (n, x)} for x in (2, 6, 10)], "height": 2.7}])
    return model


def told(found):
    return json.dumps(found, sort_keys=True, default=str)


def slowly(work):
    """The topology with every body drawn, as before 1.154.0."""
    with mock.patch.object(core._Yards, "height", lambda self, e: None):
        return work()


class TopologyPaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = house()

    def drawn(self, work):
        """(what work gives, how many bodies the geometry kernel drew for it)."""
        import ifcopenshell.geom
        n, real = [0], ifcopenshell.geom.create_shape

        def count(*a, **k):
            n[0] += 1
            return real(*a, **k)
        with mock.patch.object(ifcopenshell.geom, "create_shape", count):
            return work(), n[0]

    def test_one_storey_draws_only_what_reaches_it(self):
        for name in ("V1", "V3", "V%d" % STOREYS):
            fast, few = self.drawn(lambda n=name: core._ifc_topology(self.model, storeys={n}))
            slow, many = self.drawn(lambda n=name: slowly(lambda: core._ifc_topology(self.model, storeys={n})))
            self.assertEqual(told(fast), told(slow), name)
            self.assertLess(few, many, name)
        self.assertTrue(any(s["courtyards"] for s in core._ifc_topology(self.model)), "the house has a court")
        self.assertEqual(told(core._ifc_topology(self.model)), told(slowly(lambda: core._ifc_topology(self.model))))

    def test_the_height_holds_the_body(self):
        """What the file tells of a body's height holds what the kernel draws; a body it cannot be read from is drawn."""
        yards, read = core._Yards(self.model), 0
        for e in self.model.by_type("IfcSpace") + self.model.by_type("IfcSlab") + self.model.by_type("IfcWall"):
            low, high = yards.height(e)
            t = yards.mesh(e)
            self.assertLessEqual(low, float(t[:, :, 2].min()) + 1e-6)
            self.assertGreaterEqual(high, float(t[:, :, 2].max()) - 1e-6)
            read += 1
        self.assertGreater(read, 40)
        m = base_model()
        core.ChangeSet(m).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "V1", "elevation": 0.0}], "grid": None}])
        cs = core.ChangeSet(m)
        cs.apply([{"tool": "create_element", "storey": "V1", "ifc_class": "IfcSlab", "name": "Leaning", "at": [0, 0], "z": 1,
                   "shape": {"profile": "rectangle", "x": 2, "y": 1, "depth": 0.2}}])
        e = m.by_type("IfcSlab")[0]
        self.assertIsNotNone(core._Yards(m).height(e))
        solid = next(i for r in e.Representation.Representations for i in r.Items)
        solid.Position = m.create_entity("IfcAxis2Placement3D", m.create_entity("IfcCartesianPoint", (0.0, 0.0, 0.0)), m.create_entity("IfcDirection", (0.0, 0.6, 0.8)),
                                         m.create_entity("IfcDirection", (1.0, 0.0, 0.0)))
        self.assertIsNone(core._Yards(m).height(e))

    def test_the_topology_after_the_steps(self):
        """topology_after is the topology computed anew, and draws nothing where the steps have read it; a second apply forgets it."""
        model = house()
        ids = {w.Name: w.id() for w in model.by_type("IfcWall")}
        for ops in ([{"tool": "create_wall", "storey": "V2", "start": [2, 0], "end": [2, 4], "thickness": 0.1, "height": 2.7, "name": "New"}],
                    [{"tool": "edit_element", "id": ids["V2-1"], "thickness": 0.3}], [{"tool": "transform_elements", "ids": [ids["V3-5"]], "dx": 0.5, "dy": 0, "dz": 0}],
                    [{"tool": "delete_elements", "ids": [ids["V1-2"]], "confirm": True}]):
            cs = core.ChangeSet(model)
            cs.apply(ops)
            names = {"V1", "V2", "V3"}
            got = cs.topology_after(names)
            self.assertEqual(told(got), told(slowly(lambda: core._ifc_topology(model, storeys=names))), ops)
            again, n = self.drawn(lambda: cs.topology_after(names))
            self.assertEqual((told(again), n), (told(got), 0))
        cs.apply([{"tool": "delete_elements", "ids": [ids["V2-6"]], "confirm": True}])
        self.assertEqual(told(cs.topology_after({"V2"})), told(core._ifc_topology(model, storeys={"V2"})))

    def test_the_file_is_the_same(self):
        """The same steps write the same file whether the bodies of the other storeys are drawn or not, and whether a storey is read once or each time."""
        steps = [{"tool": "create_wall", "storey": "V2", "start": [2, 0], "end": [2, 4], "thickness": 0.1, "height": 2.7, "name": "New"},
                 {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                 {"tool": "transform_elements", "ids": [next(w.id() for w in self.model.by_type("IfcWall") if w.Name == "V2-5")], "dx": 0.3, "dy": 0, "dz": 0}]
        text = self.model.to_string()
        import ifcopenshell

        def made():
            model = ifcopenshell.file.from_string(text)
            cs = core.ChangeSet(model, changeset_id="same")
            cs.apply(steps)
            return model.to_string(), cs.notes, cs.created, list(cs.changed.values())
        with mock.patch.object(core._ChangeSet, "settle_bodies", lambda self: None):
            slow = slowly(made)
        self.assertEqual(made(), slow)


if __name__ == "__main__":
    unittest.main()
