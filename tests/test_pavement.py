# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of create_pavement (1.111.0): a road's courses made parts of one pavement, with their quantities together.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_pavement
"""
import unittest

from test_planning import HAS_IFCOPENSHELL, Case, rule_errors

LINE = {"tool": "create_alignment", "name": "Line", "start": [0, 0], "direction": 0,
        "horizontal": [{"type": "line", "length": 60}, {"type": "arc", "length": 40, "start_radius": 200}],
        "start_height": 5, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.02}]}
THICK = {"Wearing": 0.05, "Base": 0.15, "Subbase": 0.4}


def courses():
    """Three courses of a road 6 m wide that falls 2.5 % to both sides, each wider than the one on it."""
    out, down = [], 0.0
    for name, t in THICK.items():
        a, b = 3 + down * 1.5, 3 + (down + t) * 1.5
        outline = [[-b, -0.025 * b - down - t], [0, -down - t], [b, -0.025 * b - down - t], [a, -0.025 * a - down], [0, -down], [-a, -0.025 * a - down]]
        out.append({"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCourse", "predefined_type": "PAVEMENT", "name": name,
                    "shape": {"profile": "polygon", "outline": outline, "alignment": {"id": "Line"}}})
        down += t
    return out


PAVEMENT = {"tool": "create_pavement", "ids": ["new-2", "new-3", "new-4"], "name": "Road", "kind": "FLEXIBLE"}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class PavementTest(Case):
    def road(self, *more):
        model, cs = self.start("IFC4X3_ADD2", [LINE] + courses() + list(more))
        return model, cs, {e.Name: e for e in model.by_type("IfcCourse")}

    def sets(self, e):
        import ifcopenshell.util.element as el
        return el.get_psets(e, qtos_only=True)

    def place(self, e):
        import ifcopenshell.util.placement as place
        return [round(float(v), 6) + 0.0 for v in (getattr(place, "get_local_placement", None) or place.get_placement)(e.ObjectPlacement).flatten()]

    def test_the_courses_together(self):
        model, cs, by = self.road()
        before = {n: self.place(e) for n, e in by.items()}
        cs.apply([PAVEMENT])
        cs.base_quantities()
        p = cs.refs["new-5"]
        self.assertEqual((p.is_a(), p.PredefinedType, p.Name, p.Representation), ("IfcPavement", "FLEXIBLE", "Road", None))
        self.assertEqual({e.Name for r in p.IsDecomposedBy for e in r.RelatedObjects}, set(THICK))
        self.assertEqual([len(e.ContainedInStructure) for e in by.values()] + [len(p.ContainedInStructure)], [0, 0, 0, 1])
        self.assertEqual({n: self.place(e) for n, e in by.items()}, before)
        parts = {n: self.sets(e)["Qto_CourseBaseQuantities"] for n, e in by.items()}
        for n, t in THICK.items():
            self.assertAlmostEqual(parts[n]["Thickness"] * cs.scale, t, 6)
        q = self.sets(p)["Qto_PavementBaseQuantities"]
        self.assertAlmostEqual(q["GrossVolume"], sum(v["GrossVolume"] for v in parts.values()), 6)
        self.assertAlmostEqual(q["NetVolume"], q["GrossVolume"], 6)
        self.assertAlmostEqual(q["Depth"] * cs.scale, 0.6, 6)
        self.assertAlmostEqual(q["Length"] * cs.scale, 100 * (1 + 0.02 ** 2) ** 0.5, 4)
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_it_follows_the_line(self):
        """Another line gives every course its new stretch, and the pavement, which nobody touched, its new quantities."""
        from test_core import core
        model, cs, by = self.road(PAVEMENT)
        cs.base_quantities()
        p = cs.refs["new-5"]
        was = self.sets(p)["Qto_PavementBaseQuantities"]["GrossVolume"]
        later = core.ChangeSet(model)
        later.apply([{"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 200}], "start_height": 5, "vertical": [dict(LINE["vertical"][0], start_gradient=0.2)]}])
        later.base_quantities()
        q = self.sets(p)["Qto_PavementBaseQuantities"]
        self.assertAlmostEqual(q["GrossVolume"], sum(self.sets(e)["Qto_CourseBaseQuantities"]["GrossVolume"] for e in by.values()), 6)
        self.assertNotAlmostEqual(q["GrossVolume"], was, 3)
        self.assertEqual(rule_errors(model), [])

    def test_taken_apart(self):
        model, cs, by = self.road(PAVEMENT)
        ids = {n: e.GlobalId for n, e in by.items()}
        before = {n: self.place(e) for n, e in by.items()}
        cs.apply([{"tool": "delete_elements", "ids": ["new-5"], "contents": "move", "confirm": True}])
        self.assertEqual(len(model.by_type("IfcPavement")), 0)
        self.assertEqual({e.Name: e.GlobalId for e in model.by_type("IfcCourse")}, ids)
        self.assertEqual({n: self.place(e) for n, e in by.items()}, before)
        cs.apply([dict(PAVEMENT, ids=["new-2", "new-3"]), {"tool": "add_to_assembly", "whole": "new-6", "ids": ["new-4"]}])
        cs.base_quantities()
        self.assertAlmostEqual(self.sets(cs.refs["new-6"])["Qto_PavementBaseQuantities"]["Depth"] * cs.scale, 0.6, 6)
        self.assertEqual(rule_errors(model), [])

    def test_refused_with_nothing_changed(self):
        model, cs, by = self.road({"tool": "create_wall", "storey": "Plan 1", "start": [0, 20], "end": [4, 20], "height": 2.4, "thickness": 0.2})
        n = len(list(model))
        self.refused(cs, dict(PAVEMENT, ids=["new-2", "new-5"]), "a pavement is made of courses (IfcCourse)")
        self.refused(cs, dict(PAVEMENT, name=" "), "needs a name")
        self.refused(cs, dict(PAVEMENT, kind="ASPHALT"), "ASPHALT")
        self.refused(cs, dict(PAVEMENT, kind="USERDEFINED"), "bject")
        self.assertEqual(len(list(model)), n)
        cs.apply([PAVEMENT])
        self.refused(cs, dict(PAVEMENT, name="Again"), "is a part of the IfcPavement 'Road' already")
        self.assertEqual(rule_errors(model), [])
        for schema in ("IFC4", "IFC2X3"):
            other, cs = self.start(schema, [{"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [9, 0], [9, 9], [0, 9]], "thickness": 0.2}])
            self.refused(cs, dict(PAVEMENT, ids=["new-1"]), "needs IFC 4.3")


if __name__ == "__main__":
    unittest.main()
