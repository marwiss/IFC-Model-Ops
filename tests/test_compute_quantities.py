# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for compute_quantities (catalogue 1.37.0): base quantities measured on the geometry with ifc5d's IfcOpenShell calculator.

Skipped without IfcOpenShell and ifc5d:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import importlib.util  # noqa: E402
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None or importlib.util.find_spec("ifc5d") is None:
    raise unittest.SkipTest("needs IfcOpenShell and ifc5d")
import ifcopenshell  # noqa: E402
import ifcopenshell.api.geometry  # noqa: E402
import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.api.spatial  # noqa: E402
import ifcopenshell.util.element  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.representation as rep  # noqa: E402

HOUSE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
         {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W1"},
         {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "S1"},
         {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D1"}]


def own(e, name):
    """The element's own quantity set of the name, without its id, and its MethodOfMeasurement."""
    for r in getattr(e, "IsDefinedBy", None) or ():
        d = r.RelatingPropertyDefinition if r.is_a("IfcRelDefinesByProperties") else None
        if d is not None and d.is_a("IfcElementQuantity") and d.Name == name:
            return {q.Name: q[3] for q in d.Quantities}, d.MethodOfMeasurement, len(r.RelatedObjects)
    return None, None, 0


def strip_quantities(m):
    """Every quantity set taken out, as in a model exported without them."""
    for r in list(m.by_type("IfcRelDefinesByProperties")):
        if r.RelatingPropertyDefinition.is_a("IfcElementQuantity"):
            d = r.RelatingPropertyDefinition
            m.remove(r)
            for q in d.Quantities:
                m.remove(q)
            m.remove(d)


def proxy(m, name, length, height, thickness):
    """A box made the way another program would, outside the core's forms: an IfcBuildingElementProxy on the storey."""
    e = ifcopenshell.api.root.create_entity(m, ifc_class="IfcBuildingElementProxy", name=name)
    body = rep.get_context(m, "Model", "Body", "MODEL_VIEW")
    r = ifcopenshell.api.geometry.add_wall_representation(m, context=body, length=length, height=height, thickness=thickness)
    ifcopenshell.api.geometry.assign_representation(m, product=e, representation=r)
    ifcopenshell.api.geometry.edit_object_placement(m, product=e)
    ifcopenshell.api.spatial.assign_container(m, products=[e], relating_structure=m.by_type("IfcBuildingStorey")[0])
    return e


class ComputeQuantities(unittest.TestCase):
    def house(self, schema):
        m = core.new_model(schema)
        core.ChangeSet(m).apply(HOUSE)
        return m

    def test_strip_footing(self):
        """A footing swept along its wall is measured as long as the wall, its profile's width and height the right way round (1.57.0)."""
        rectangle = {"profile": "rectangle", "x": 0.8, "y": 0.3, "radius": None, "wall": None, "flange": None, "fillet": None, "section": None}
        for schema in ("IFC4", "IFC4X3_ADD2"):
            m = self.house(schema)
            core.ChangeSet(m).apply([{"tool": "define_type", "kind": "footing", "name": "G", "layers": None, "predefined_type": None, "profile": rectangle},
                                     {"tool": "create_footings", "ids": [m.by_type("IfcWall")[0].GlobalId], "width": None, "depth": None, "name": None, "type": "new-1"}])
            strip_quantities(m)
            footing = m.by_type("IfcFooting")[0]
            core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [footing.GlobalId]}])
            q = own(footing, "Qto_FootingBaseQuantities")[0]
            self.assertEqual({k: round(q[k], 6) for k in ("Length", "Width", "Height", "GrossVolume")}, {"Length": 6.0, "Width": 0.8, "Height": 0.3, "GrossVolume": 1.44}, schema)

    def test_whole_model_after_the_sets_are_gone(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            m = self.house(schema)
            before = {e.Name: own(e, n)[0] for e, n in ((x, "Qto_WallBaseQuantities") for x in m.by_type("IfcWall"))}
            strip_quantities(m)
            box = proxy(m, "Box", 2.0, 1.0, 0.5)
            cs = core.ChangeSet(m)
            cs.apply([{"tool": "compute_quantities", "ids": None}])
            wall = m.by_type("IfcWall")[0]
            values, method, _ = own(wall, "Qto_WallBaseQuantities")
            self.assertEqual(method, "BaseQuantities", schema)
            for k, v in before["W1"].items():
                if k != "id":
                    self.assertAlmostEqual(values[k], v, 6, "%s %s" % (schema, k))
            slab = [e for e in m.by_type("IfcSlab") if e.Name == "S1"][0]
            values, method, _ = own(slab, "Qto_SlabBaseQuantities")
            self.assertAlmostEqual(values["Width"], 0.25, 6, schema + ": a slab's Width is its thickness, as the template says")
            self.assertAlmostEqual(values["Depth"], 4.0, 6, schema)
            self.assertAlmostEqual(values["GrossVolume"], 6.0, 6, schema)
            values, method, _ = own(box, "Qto_BuildingElementProxyQuantities")
            self.assertEqual(method, "BaseQuantities", schema)
            self.assertAlmostEqual(values["NetVolume"], 1.0, 6, schema + ": the proxy's volume measured on its body")
            door = m.by_type("IfcDoor")[0]
            values, _, _ = own(door, "Qto_DoorBaseQuantities")
            self.assertAlmostEqual(values["Width"], 1.0, 6, schema)
            self.assertAlmostEqual(values["Area"], 2.1, 6, schema)
            self.assertTrue(any(r["id"] == box.id() for r in cs.changed.values()), schema + ": the box is changed")
            self.assertTrue(any(n.startswith("quantities measured on ") for n in cs.notes), cs.notes)

    def test_beside_a_project_library(self):
        """A file in millimetres with a project library, of which IfcOpenShell 0.9.0 reads no units, is measured as without it (1.66.0)."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            found = []
            for library in (False, True):
                m = self.house(schema)
                proxy(m, "Box", 2.0, 1.0, 0.5)
                core.ChangeSet(m).apply([{"tool": "set_units", "length": "mm", "area": "m2", "volume": "m3", "angle": "deg", "convert": True}])
                if library:
                    m.create_entity("IfcProjectLibrary", ifcopenshell.guid.new(), Name="Types")
                strip_quantities(m)
                core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": None}])
                found.append({(e.Name, s, k): round(v, 5) for e in m.by_type("IfcElement") for s, q in el.get_psets(e, qtos_only=True).items()
                              for k, v in q.items() if k != "id" and isinstance(v, float)})
            self.assertTrue(found[0], schema)
            self.assertEqual(found[1], found[0], schema)

    def test_measuring_leaves_the_topology_alone(self):
        """Measuring alone neither bounds the spaces anew nor sets IsExternal."""
        m = core.new_model("IFC4X3_ADD2")
        box = [[0, 0], [6, 0], [6, 4], [0, 4]]
        ops = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
        ops += [{"tool": "create_wall", "storey": "Plan 1", "start": box[i], "end": box[(i + 1) % 4], "thickness": 0.2, "height": 3, "name": "W%d" % i} for i in range(4)]
        ops += [{"tool": "create_spaces", "storey": None, "rooms": None, "height": 2.5, "default_name": "Room {n}"}]
        core.ChangeSet(m).apply(ops)
        strip_quantities(m)
        for p in m.by_type("IfcPropertySingleValue"):
            if p.Name == "IsExternal":
                p.NominalValue = None
        bounds = sorted(r.id() for r in m.by_type("IfcRelSpaceBoundary"))
        cs = core.ChangeSet(m)
        cs.apply([{"tool": "compute_quantities", "ids": None}])
        self.assertEqual(sorted(r.id() for r in m.by_type("IfcRelSpaceBoundary")), bounds, "the boundaries stay")
        self.assertEqual([n for n in cs.notes if not n.startswith("quantities measured on ")], [], cs.notes)
        self.assertTrue(all(p.NominalValue is None for p in m.by_type("IfcPropertySingleValue") if p.Name == "IsExternal"))
        space = m.by_type("IfcSpace")[0]
        values, method, _ = own(space, "Qto_SpaceBaseQuantities")
        self.assertEqual(method, "BaseQuantities")
        self.assertGreater(values["NetFloorArea"], 20.0)
        self.assertEqual(len(cs.changed), 5, "the walls and the space are changed, for their history")

    def test_file_units(self):
        """A model in millimetres gets its quantities in millimetres, square metres and cubic metres as its units say."""
        m = self.house("IFC4")
        strip_quantities(m)
        unit = [u for u in m.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT"][0]
        unit.Prefix = "MILLI"
        for p in m.by_type("IfcCartesianPoint"):
            p.Coordinates = tuple(c * 1000 for c in p.Coordinates)
        for x in m.by_type("IfcExtrudedAreaSolid"):
            x.Depth = x.Depth * 1000
        for x in m.by_type("IfcRectangleProfileDef"):
            x.XDim, x.YDim = x.XDim * 1000, x.YDim * 1000
        box = proxy(m, "Box", 2.0, 1.0, 0.5)  # the API takes metres and writes millimetres
        hole = m.by_type("IfcOpeningElement")[0]
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [box.GlobalId, hole.GlobalId]}])
        values, _, _ = own(box, "Qto_BuildingElementProxyQuantities")
        self.assertAlmostEqual(values["NetVolume"], 1.0, 6)
        values, _, _ = own(hole, "Qto_OpeningElementBaseQuantities")
        self.assertAlmostEqual(values["Width"], 1000.0, 3)
        self.assertAlmostEqual(values["Area"], 2.1, 6)

    def test_a_shared_set(self):
        """A set shared with others stays shared when the measured values are its own, and is copied for an element whose differ."""
        m = self.house("IFC4X3_ADD2")
        a, b, c = proxy(m, "A", 2.0, 1.0, 0.5), proxy(m, "B", 1.0, 1.0, 1.0), proxy(m, "C", 1.0, 2.0, 0.5)
        q = ifcopenshell.api.pset.add_qto(m, product=a, name="Qto_BuildingElementProxyQuantities")
        ifcopenshell.api.pset.edit_qto(m, qto=q, properties={"NetVolume": 1.0, "NetSurfaceArea": 7.0})
        rel = [r for r in m.by_type("IfcRelDefinesByProperties") if r.RelatingPropertyDefinition == q][0]
        rel.RelatedObjects = [a, b, c]
        cs = core.ChangeSet(m)
        cs.apply([{"tool": "compute_quantities", "ids": [a.GlobalId, b.GlobalId, c.GlobalId]}])
        values, _, _ = own(a, "Qto_BuildingElementProxyQuantities")
        self.assertEqual((values["NetVolume"], round(values["NetSurfaceArea"], 6)), (1.0, 7.0), "A's values are the set's")
        sets = {e.Name: ifcopenshell.util.element.get_pset(e, "Qto_BuildingElementProxyQuantities")["id"] for e in (a, b, c)}
        self.assertEqual(sets["A"], q.id(), "A keeps the shared set")
        self.assertEqual(sets["C"], q.id(), "C has the same box turned, so it shares the set with A still")
        self.assertNotEqual(sets["B"], q.id(), "B's surface differs: a set of its own")
        values, _, _ = own(b, "Qto_BuildingElementProxyQuantities")
        self.assertEqual((values["NetVolume"], round(values["NetSurfaceArea"], 6)), (1.0, 6.0))
        self.assertEqual([r["name"] for r in cs.changed.values()], ["B"])

    def test_a_slab_s_sides_whichever_way_it_lies(self):
        """Length, Depth and Width go from the longest side to the shortest, for a slab whose thickness lies along its local Y (as
        Tekla's hollow-core slabs), given as a mesh, which the core's own forms do not read."""
        m = self.house("IFC4")
        body = rep.get_context(m, "Model", "Body", "MODEL_VIEW")
        side = ifcopenshell.api.root.create_entity(m, ifc_class="IfcSlab", name="Sideways")
        x, y, z = 5.4, 0.32, 1.2
        v = [(0, 0, 0), (x, 0, 0), (x, y, 0), (0, y, 0), (0, 0, z), (x, 0, z), (x, y, z), (0, y, z)]
        f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        r = ifcopenshell.api.geometry.add_mesh_representation(m, context=body, vertices=[v], faces=[f])
        ifcopenshell.api.geometry.assign_representation(m, product=side, representation=r)
        ifcopenshell.api.geometry.edit_object_placement(m, product=side)
        ifcopenshell.api.spatial.assign_container(m, products=[side], relating_structure=m.by_type("IfcBuildingStorey")[0])
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [side.GlobalId]}])
        values, _, _ = own(side, "Qto_SlabBaseQuantities")
        self.assertEqual([round(values[k], 6) for k in ("Length", "Depth", "Width")], [5.4, 1.2, 0.32])
        self.assertAlmostEqual(values["NetVolume"], x * y * z, 6)
        self.assertFalse(any(k.startswith("(") for k in values), "the sides' helpers are not written")

    def test_a_door_without_geometry_gets_its_size(self):
        m = self.house("IFC4")
        d = ifcopenshell.api.root.create_entity(m, ifc_class="IfcDoor", name="Loose")
        d.OverallWidth, d.OverallHeight = 0.9, 2.0
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [d.GlobalId]}])
        values, method, _ = own(d, "Qto_DoorBaseQuantities")
        self.assertEqual((round(values["Area"], 6), round(values["Perimeter"], 6), method), (1.8, 5.8, "BaseQuantities"))

    def test_a_slab_swept_along_the_ground(self):
        """A thickened edge, its section swept along the ground, is as thick as its section, not as its sweep is long."""
        m = self.house("IFC4")
        cs = core.ChangeSet(m)
        cs.apply([{"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [0.6, 0], [0.6, 0.2], [0, 0.2]], "thickness": 4.0, "name": "Edge"}])
        edge = next(e for e in m.by_type("IfcSlab") if e.Name == "Edge")
        at = edge.ObjectPlacement.RelativePlacement
        at.Axis, at.RefDirection = m.createIfcDirection((1.0, 0.0, 0.0)), m.createIfcDirection((0.0, 1.0, 0.0))
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [edge.GlobalId]}])
        values, _, _ = own(edge, "Qto_SlabBaseQuantities")
        self.assertEqual([round(values[k], 6) for k in ("Length", "Depth", "Width")], [4.0, 0.6, 0.2])
        profile = edge.Representation.Representations[0].Items[0]
        profile.SweptArea = m.createIfcArbitraryClosedProfileDef("AREA", None, m.createIfcPolyline(
            [m.createIfcCartesianPoint(p) for p in ((0.0, 0.0), (0.6, 0.0), (0.4, 0.2), (0.0, 0.2), (0.0, 0.0))]))
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [edge.GlobalId]}])
        self.assertEqual([round(own(edge, "Qto_SlabBaseQuantities")[0][k], 6) for k in ("Length", "Depth", "Width")], [4.0, 0.6, 0.2])
        lying = m.by_type("IfcSlab")[0]
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [lying.GlobalId]}])
        self.assertEqual(round(own(lying, "Qto_SlabBaseQuantities")[0]["Width"], 6), 0.25)

    def test_the_whole_s_opening_cuts_its_parts(self):
        """A wall that is a part of an assembly with an opening is measured net of it, and never as gross by its own form."""
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.feature
        m = self.house("IFC4")
        core.ChangeSet(m).apply([{"tool": "create_wall", "storey": "Plan 1", "start": [0, 6], "end": [5, 6], "thickness": 0.2, "height": 3, "name": "Part"}])
        wall = next(e for e in m.by_type("IfcWall") if e.Name == "Part")
        whole = ifcopenshell.api.root.create_entity(m, ifc_class="IfcElementAssembly", name="Whole")
        ifcopenshell.api.geometry.edit_object_placement(m, product=whole)
        ifcopenshell.api.aggregate.assign_object(m, products=[wall], relating_object=whole)
        hole = ifcopenshell.api.root.create_entity(m, ifc_class="IfcOpeningElement", name="Hole")
        body = rep.get_context(m, "Model", "Body", "MODEL_VIEW")
        r = ifcopenshell.api.geometry.add_wall_representation(m, context=body, length=1.0, height=2.0, thickness=1.0)
        ifcopenshell.api.geometry.assign_representation(m, product=hole, representation=r)
        import numpy as np
        at = np.eye(4)
        at[:3, 3] = (2.0, 5.5, 0.5)
        ifcopenshell.api.geometry.edit_object_placement(m, product=hole, matrix=at)
        ifcopenshell.api.feature.add_feature(m, feature=hole, element=whole)
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [wall.GlobalId]}])
        values, _, _ = own(wall, "Qto_WallBaseQuantities")
        self.assertEqual((round(values["GrossVolume"], 6), round(values["NetVolume"], 6)), (3.0, 2.6))
        self.assertEqual((round(values["GrossSideArea"], 6), round(values["NetSideArea"], 6)), (15.0, 13.0))

    def test_a_board_that_stands(self):
        """A covering without a layer usage that stands is as thick as its thinnest side, and its area is its face's; one that lies
        keeps its thickness along Z."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            m = self.house(schema)
            boards = []
            for name, (x, y, z) in (("Standing", (0.02, 0.25, 3.6)), ("Sheet", (2.0, 0.02, 3.0)), ("Lying", (3.0, 2.0, 0.02))):
                e = proxy(m, name, x, z, y)
                e = ifcopenshell.api.root.reassign_class(m, product=e, ifc_class="IfcCovering")
                boards.append(e)
            layers = m.createIfcMaterialLayerSet([m.createIfcMaterialLayer(m.createIfcMaterial("Steel"), 0.02)])
            m.createIfcRelAssociatesMaterial(ifcopenshell.guid.new(), None, None, None, [boards[1]], m.createIfcMaterialLayerSetUsage(layers, "AXIS2", "POSITIVE", 0.0))
            core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [e.GlobalId for e in boards]}])
            got = [own(e, "Qto_CoveringBaseQuantities")[0] for e in boards]
            self.assertEqual([tuple(round(v[k], 6) for k in ("Width", "GrossArea", "NetArea")) for v in got],
                             [(0.02, 0.9, 0.9), (0.02, 6.0, 6.0), (0.02, 6.0, 6.0)], schema)
            self.assertFalse(any(k.startswith("(") for v in got for k in v))

    def test_a_door_that_states_no_size_takes_its_opening_s(self):
        """IFC: an omitted OverallWidth and OverallHeight are taken from the opening the door is inserted in."""
        m = self.house("IFC4")
        d = m.by_type("IfcDoor")[0]
        strip_quantities(m)
        d.OverallWidth = d.OverallHeight = None
        core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [d.GlobalId]}])
        values, _, _ = own(d, "Qto_DoorBaseQuantities")
        self.assertEqual({k: round(v, 6) for k, v in values.items()}, {"Width": 1.0, "Height": 2.1, "Area": 2.1, "Perimeter": 6.2})
        self.assertIsNone(d.OverallWidth, "measuring writes no attribute")

    def test_ifc2x3_rules_only_name_its_classes(self):
        m = ifcopenshell.file(schema="IFC2X3")
        cs = core.ChangeSet(m)
        import ifc5d.qto as qto
        rules = cs.qto_rules(qto)
        schema = ifcopenshell.ifcopenshell_wrapper.schema_by_name("IFC2X3")
        names = {d.name() for d in schema.declarations()}
        import re
        queries = rules["calculators"]["IfcOpenShell"]
        self.assertTrue(queries and all(set(re.findall(r"\bIfc[A-Za-z0-9]+", q)) <= names for q in queries))
        self.assertIn("IfcWall", queries)

    def test_cylinders_and_cones_of_csg(self):
        """A block less a cylinder, a cone, a pyramid and a sphere, and a cylinder alone (P-1976, 1.102.0): the volumes, and the model's shapes as they were."""
        import math
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                m = self.house(schema)
                strip_quantities(m)
                body = rep.get_context(m, "Model", "Body", "MODEL_VIEW")
                k = 1 / core.ChangeSet(m).scale

                def solid(name, at, *sizes):
                    return m.create_entity(name, m.create_entity("IfcAxis2Placement3D", m.create_entity("IfcCartesianPoint", tuple(c * k for c in at))), *[v * k for v in sizes])
                tools = {"cylinder": (("IfcRightCircularCylinder", (1.5, 2, -1), 7, 0.5), 60 - math.pi * 0.25 * 5), "cone": (("IfcRightCircularCone", (1.5, 2, 0), 4, 0.5), 60 - math.pi / 3),
                         "pyramid": (("IfcRectangularPyramid", (1, 1, 0), 1, 1, 3), 59), "sphere": (("IfcSphere", (1.5, 2, 2.5), 0.5), 60 - math.pi / 6),
                         "alone": (("IfcRightCircularCylinder", (1.5, 2, -1), 7, 0.5), math.pi * 0.25 * 7)}
                made = {}
                for name, (tool, _) in tools.items():
                    e = proxy(m, name, 1, 1, 1)
                    root = solid(*tool) if name == "alone" else m.create_entity("IfcBooleanResult", "DIFFERENCE", solid("IfcBlock", (0, 0, 0), 3, 4, 5), solid(*tool))
                    [shape] = e.Representation.Representations
                    shape.Items, shape.RepresentationType, shape.ContextOfItems = [m.create_entity("IfcCsgSolid", root)], "CSG", body
                    made[name] = e
                count = len(m.by_type("IfcCsgSolid"))
                core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": [e.GlobalId for e in made.values()]}])
                for name, e in made.items():
                    got = [v for q in el.get_psets(e, qtos_only=True).values() for key, v in q.items() if "Volume" in key]
                    self.assertTrue(got, name)
                    for v in got:
                        self.assertLess(abs(v - tools[name][1]), 0.02, name)
                self.assertEqual((len(m.by_type("IfcCsgSolid")), len(m.by_type("IfcRightCircularCylinder")), len(m.by_type("IfcRightCircularCone"))), (count, 2, 1))

    def test_without_ifc5d(self):
        m = self.house("IFC4")
        saved = sys.modules.get("ifc5d.qto")
        sys.modules["ifc5d.qto"] = None
        try:
            with self.assertRaises(core.ModelOpsError) as caught:
                core.ChangeSet(m).apply([{"tool": "compute_quantities", "ids": None}])
            self.assertIn("ifc5d", str(caught.exception))
        finally:
            if saved is not None:
                sys.modules["ifc5d.qto"] = saved
            else:
                del sys.modules["ifc5d.qto"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
