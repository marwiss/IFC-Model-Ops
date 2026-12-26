# SPDX-License-Identifier: AGPL-3.0-or-later
"""create_footings on a slab on ground (1.162.0, catalogue 1.136.0): the footings lie under it, and reach as far as the walls' bodies."""
import sys
import unittest
from pathlib import Path

import ifcopenshell.geom

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_core import base_model, core  # noqa: E402

SQUARE = [[0, 0], [10, 0], [10, 8], [0, 8]]


def wall(start, end, **more):
    return dict({"tool": "create_wall", "storey": "Plan 1", "start": start, "end": end, "thickness": 0.3, "height": 2.7, "name": None}, **more)


class FootingsOnSlabTest(unittest.TestCase):
    def made(self, *steps, elevation=0.0, slab=None):
        """Four joined walls (new-1 to new-4) on a slab (new-5) 0.2 m thick out to their outer faces, and the steps after them."""
        model = base_model()
        cs = core.ChangeSet(model)
        outline = slab or [[-0.15, -0.15], [10.15, -0.15], [10.15, 8.15], [-0.15, 8.15]]
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": elevation}], "grid": None}]
                 + [wall(SQUARE[i], SQUARE[(i + 1) % 4], name="Y%d" % (i + 1)) for i in range(4)]
                 + [{"tool": "join_walls", "ids": ["new-%d" % (i + 1), "new-%d" % ((i + 1) % 4 + 1)], "join": "mitre"} for i in range(4)]
                 + [{"tool": "create_slab", "storey": "Plan 1", "outline": outline, "thickness": 0.2, "top": 0, "name": "Platta"}] + list(steps))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        return model, cs

    def boxes(self, model):
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        out = []
        for f in model.by_type("IfcFooting"):
            v = ifcopenshell.geom.create_shape(settings, f).geometry.verts
            out.append([round(x, 6) for k in range(3) for x in (min(v[k::3]), max(v[k::3]))])
        return out

    @staticmethod
    def footings(ids, **more):
        return dict({"tool": "create_footings", "ids": ids, "width": 0.6, "depth": 0.3, "name": "Sula"}, **more)

    def test_under_the_slab_and_out_to_the_corners(self):
        model, cs = self.made(self.footings(["new-1", "new-3"]), elevation=1.5)
        self.assertEqual(self.boxes(model), [[-0.15, 10.15, -0.3, 0.3, 1.0, 1.3], [-0.15, 10.15, 7.7, 8.3, 1.0, 1.3]])
        said = [n for n in cs.notes if "under slab" in n]
        self.assertEqual(len(said), 1, cs.notes)
        for word in ("Y1", "Y3", "Platta", "0.2 m", "walls stand on it"):
            self.assertIn(word, said[0])

    def test_all_four_meet(self):
        model, _cs = self.made(self.footings(["new-1", "new-2", "new-3", "new-4"]))
        self.assertEqual(self.boxes(model), [[-0.3, 10.3, -0.3, 0.3, -0.5, -0.2], [9.7, 10.3, 0.3, 7.7, -0.5, -0.2],
                                             [-0.3, 10.3, 7.7, 8.3, -0.5, -0.2], [-0.3, 0.3, 0.3, 7.7, -0.5, -0.2]])

    def test_of_a_type(self):
        model, _cs = self.made({"tool": "define_type", "kind": "footing", "name": "F60", "layers": None, "predefined_type": None, "material": "Betong",
                                "material_category": "concrete", "profile": {"profile": "rectangle", "x": 0.6, "y": 0.4}},
                               self.footings(["new-1"], width=None, depth=None, type="new-6"))
        self.assertEqual(self.boxes(model), [[-0.15, 10.15, -0.3, 0.3, -0.6, -0.2]])

    def test_below_given(self):
        """What below says holds, 0 too; one that ends in the slab is told, and one under it is not."""
        for below, top, told in ((0, 0.0, True), (0.1, -0.1, True), (0.2, -0.2, False), (0.5, -0.5, False)):
            with self.subTest(below=below):
                model, cs = self.made(self.footings(["new-1"], below=below))
                self.assertEqual(self.boxes(model)[0][4:], [round(top - 0.3, 6), top])
                self.assertEqual(any("in slab" in n and "below 0.2, or null" in n for n in cs.notes), told, cs.notes)
                self.assertFalse(any("under slab" in n for n in cs.notes), cs.notes)

    def test_a_slab_within_the_walls(self):
        """The walls stand beside a slab that ends at their inner faces, so their footings start at their base."""
        model, cs = self.made(self.footings(["new-1"]), slab=[[0.15, 0.15], [9.85, 0.15], [9.85, 7.85], [0.15, 7.85]])
        self.assertEqual(self.boxes(model), [[-0.15, 10.15, -0.3, 0.3, -0.3, 0.0]])
        self.assertFalse([n for n in cs.notes if "slab" in n], cs.notes)

    def test_layers_of_slabs(self):
        """Insulation as a slab of its own under the slab: the footing goes under both."""
        model, _cs = self.made({"tool": "create_slab", "storey": "Plan 1", "outline": [[-0.15, -0.15], [10.15, -0.15], [10.15, 8.15], [-0.15, 8.15]], "thickness": 0.1, "top": -0.2, "name": "Isolering"},
                               self.footings(["new-1"]))
        self.assertEqual(self.boxes(model)[0][4:], [-0.6, -0.3])


if __name__ == "__main__":
    unittest.main()
