# SPDX-License-Identifier: AGPL-3.0-or-later
"""A room's height (1.157.0): edit_element changes it in place, and a slab laid or moved into the rooms below is told."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifc_model_ops as core  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_rows_asked import RING, SCHEMAS, house, named  # noqa: E402


def run(model, *ops):
    """The change set's notes on the model, without the usual one that the second-level boundaries follow."""
    change = core.ChangeSet(model)
    change.apply(list(ops))
    return [n for n in change.notes if not n.startswith("the second-level boundaries follow")]


def height(room, h, **more):
    return dict({"tool": "edit_element", "id": room.GlobalId, "height": h}, **more)


def tops(model, room):
    """The highest point of each upright boundary of a room, in its own coordinates."""
    out = []
    for b in model.by_type("IfcRelSpaceBoundary"):
        if b.RelatingSpace != room:
            continue
        plane = b.ConnectionGeometry.SurfaceOnRelatingElement
        points = [p.Coordinates for p in model.traverse(plane) if p.is_a("IfcCartesianPoint") and len(p.Coordinates) == 2]
        axis = plane.BasisSurface.Position.Axis
        if axis is not None and abs(axis.DirectionRatios[2]) < 1e-6 and points:
            z, ref = plane.BasisSurface.Position.Location.Coordinates[2], plane.BasisSurface.Position.RefDirection.DirectionRatios
            m = core._cs_axes(plane.BasisSurface.Position)
            out.append(round(max(z + p[0] * m[0][2] + p[1] * m[1][2] for p in points), 6))
            assert len(ref) == 3
    return out


SLAB = {"tool": "create_slab", "storey": "Plan 1", "outline": RING[:-1], "thickness": 0.2, "top": 2.55, "name": "Attic floor"}


class RoomHeightTest(unittest.TestCase):
    def test_body_quantities_and_boundaries(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                room, other = named(model, "West", "IfcSpace"), named(model, "East", "IfcSpace")
                guid = room.GlobalId
                before, kept = el.get_psets(room, qtos_only=True)["Qto_SpaceBaseQuantities"], el.get_psets(other, qtos_only=True)
                errors = rule_errors(model)
                count = len([b for b in model.by_type("IfcRelSpaceBoundary") if b.RelatingSpace == room])
                was = core.ChangeSet(model).parameters(room)
                self.assertEqual((was["kind"], was["height"]), ("space", 2.5))
                highest = max(tops(model, room))
                self.assertEqual(run(model, height(room, 2.35)), [])
                self.assertEqual(room.GlobalId, guid)
                self.assertEqual(core.ChangeSet(model).parameters(room)["height"], 2.35)
                after = el.get_psets(room, qtos_only=True)["Qto_SpaceBaseQuantities"]
                self.assertEqual(set(after), set(before))
                times = 2.35 / 2.5
                for name, v in before.items():
                    if name == "id":
                        continue
                    want = v * times if name in ("Height", "GrossVolume", "NetVolume", "GrossWallArea") else v
                    if name == "NetWallArea":
                        want = before["GrossWallArea"] * times - (before["GrossWallArea"] - v)
                    self.assertAlmostEqual(after[name], want, places=5, msg=name)
                self.assertEqual(el.get_psets(other, qtos_only=True), kept)
                self.assertAlmostEqual(max(tops(model, room)), highest * times, places=4)
                self.assertEqual(len([b for b in model.by_type("IfcRelSpaceBoundary") if b.RelatingSpace == room]), count)
                self.assertEqual(rule_errors(model), errors)

    def test_told_of_a_slab_that_comes_into_rooms(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                notes = run(model, SLAB)
                self.assertEqual(len(notes), 1, notes)
                self.assertIn("reach 0.15 m into slab", notes[0])
                self.assertIn("give them height 2.35 with edit_element", notes[0])
                west, east = named(model, "West", "IfcSpace"), named(model, "East", "IfcSpace")
                self.assertEqual(run(model, height(west, 2.35), height(east, 2.35)), [])
                notes = run(model, height(west, 2.45))
                self.assertEqual(len(notes), 1, notes)
                self.assertIn("reaches 0.1 m into slab", notes[0])
                slab = named(model, "Attic floor", "IfcSlab").GlobalId
                move = lambda z: {"tool": "transform_elements", "ids": [slab], "dx": 0, "dy": 0, "dz": z}  # noqa: E731
                self.assertEqual(run(model, move(0.5)), [])
                self.assertIn("give it height 2.4 ", " ".join(run(model, move(-0.45))))

    def test_not_told(self):
        """A slab over a small part of the room, one that ends at its top, one in its lower half, and a change to something else."""
        model = house("IFC4")
        self.assertEqual(run(model, dict(SLAB, top=2.7)), [])
        self.assertEqual(run(model, dict(SLAB, top=1.0)), [])
        self.assertEqual(run(model, dict(SLAB, outline=[[0, 0], [1, 0], [1, 4], [0, 4]])), [])
        run(model, dict(SLAB, name="In"))
        self.assertEqual(run(model, {"tool": "set_attributes", "items": [{"id": named(model, "East", "IfcSpace").GlobalId, "description": "a"}]}), [])

    def test_quantities_of_another_method(self):
        model = house("IFC4")
        room = named(model, "West", "IfcSpace")
        own = ifcopenshell.api.pset.add_qto(model, product=room, name="Own_Quantities")
        ifcopenshell.api.pset.edit_qto(model, qto=own, properties={"GrossVolume": 30.0})
        own.MethodOfMeasurement = "Measured on site"
        notes = run(model, height(room, 2.0))
        self.assertEqual(el.get_psets(room, qtos_only=True)["Own_Quantities"]["GrossVolume"], 30.0)
        self.assertIn("Own_Quantities", " ".join(notes))

    def test_coverings(self):
        model = house("IFC4")
        room = named(model, "West", "IfcSpace")
        run(model, {"tool": "create_coverings", "ids": [room.GlobalId], "predefined_type": "CEILING", "thickness": 0.02, "name": "Ceiling"})
        ceiling = model.by_type("IfcCovering")[0]
        for h, more in ((2.3, {}), (2.6, {"under_slab": True})):
            self.assertIn("update_coverings%s fits it" % (" with under_slab true" if more else ""), " ".join(run(model, height(room, h))))
            run(model, dict({"tool": "update_coverings", "ids": [ceiling.GlobalId]}, **more))
            self.assertAlmostEqual(core.ChangeSet(model).prism_of(ceiling)[2], h, places=6)

    def test_refused(self):
        """Another field, a body that is no extrusion, and one that leans: nothing is changed."""
        model = house("IFC4")
        room = named(model, "West", "IfcSpace")
        with self.assertRaisesRegex(core.DataspatiumError, "takes height or name, not thickness"):
            run(model, {"tool": "edit_element", "id": room.GlobalId, "thickness": 1})
        solid = room.Representation.Representations[0].Items[0]
        solid.ExtrudedDirection = model.create_entity("IfcDirection", [0.0, 0.6, 0.8])
        depth = solid.Depth
        with self.assertRaisesRegex(core.DataspatiumError, "not one outline extruded straight up"):
            run(model, height(room, 2.3))
        self.assertEqual(solid.Depth, depth)
        self.assertIn("extruded straight up", core.ChangeSet(model).parameters(room)["note"])
        run(model, {"tool": "edit_element", "id": room.GlobalId, "name": "Hall"})
        self.assertEqual(room.Name, "Hall")


if __name__ == "__main__":
    unittest.main()
