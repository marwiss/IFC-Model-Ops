# SPDX-License-Identifier: AGPL-3.0-or-later
"""A flat of another file fetched with its rooms, and whether its source has changed (append_flat, read_flat_sources; Dataspatium's P-3340, 1.179.0)."""
import collections
import unittest

from test_framing import box
from test_shapes import SCHEMAS, core, el, house, rule_errors, run
import ifcopenshell.util.unit


def wall(name, start, end, **more):
    return dict({"tool": "create_wall", "storey": "Plan 1", "name": name, "start": start, "end": end, "thickness": 0.2, "height": 2.7}, **more)


def hole(wall_id, offset, name, fill="door", width=0.9):
    return {"tool": "create_opening", "wall_id": wall_id, "offset": offset, "width": width, "height": 2.0 if fill == "door" else 1.2, "sill": 0 if fill == "door" else 0.8, "fill": fill, "name": name}


#: A storey with a flat of two rooms, A and B (the zone Flat), and a neighbour N. The front and the corridor's wall go on past the flat.
STEPS = [wall("Front", [0, 0], [12, 0]), wall("Corridor", [12, 6], [0, 6]), wall("Gable", [0, 6], [0, 0]), wall("Party", [6, 0], [6, 6]), wall("Far", [12, 0], [12, 6]),
         wall("Inner", [3, 0], [3, 6], thickness=0.1), hole("new-6", 2, "Inner door"), hole("new-2", 10, "Entrance"), hole("new-1", 4, "Window B", "window"), hole("new-1", 9, "Window N", "window"),
         {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [12, 0], [12, 6], [0, 6]], "thickness": 0.2, "name": "Slab"},
         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcSanitaryTerminal", "name": "Basin", "at": [1, 1], "shape": {"profile": "rectangle", "x": 0.5, "y": 0.4, "depth": 0.8}},
         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFurniture", "name": "Table N", "at": [8, 3], "shape": {"profile": "rectangle", "x": 1, "y": 1, "depth": 0.8}},
         {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [1, 3], "name": "A"}, {"at": [4, 3], "name": "B"}, {"at": [8, 3], "name": "N"}]}]
ZONE = {"tool": "set_group", "kind": "zone", "name": "Flat", "ids": ["new-14", "new-15"]}


def source(schema="IFC4X3_ADD2", *more):
    model = house(schema)
    steps = [dict(x, ifc_class="IfcFurnishingElement" if x["ifc_class"] == "IfcFurniture" else "IfcFlowTerminal") if schema == "IFC2X3" and "ifc_class" in x else x for x in STEPS]
    run(model, *steps, ZONE, *more)
    return model


def fetch(model, lib, *steps, finish=True, before=(), **more):
    cs = core.ChangeSet(model, libraries={"House": {"file": lib, "name": "House"}})
    cs.apply(list(before) + [dict({"tool": "append_flat", "library": "House", "rooms": ["Flat"], "at": [0, 0]}, **dict(more, **x)) for x in steps or ({},)])
    if finish:
        cs.finish()
    return cs


def named(model, cls):
    return collections.Counter(x.Name for x in model.by_type(cls))


def state(model, lib):
    return core.read_flat_sources(model, {"House": {"file": lib}})


class FlatTest(unittest.TestCase):
    def sound(self, model):
        self.assertEqual(rule_errors(model), [])
        guids = [x.GlobalId for x in model.by_type("IfcRoot")]
        self.assertEqual(len(guids), len(set(guids)))

    def test_into_an_empty_storey(self):
        """Everything of the flat comes, in every schema, the long walls cut at its corners, and nothing of the neighbour."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib, model = source(schema), house(schema)
                was = lib.to_string()
                cs = fetch(model, lib, at=[20, 10])
                self.assertEqual(lib.to_string(), was, "the file it came from is as it was")
                self.assertEqual(named(model, "IfcWall"), {"Front": 1, "Corridor": 1, "Gable": 1, "Party": 1, "Inner": 1}, cs.notes)
                self.assertEqual((named(model, "IfcDoor"), named(model, "IfcWindow")), ({"Inner door": 1, "Entrance": 1}, {"Window B": 1}))
                self.assertEqual((named(model, "IfcSpace"), len(model.by_type("IfcSlab"))), ({"A": 1, "B": 1}, 0))
                by = {x.Name: x for x in model.by_type("IfcProduct")}
                self.assertEqual(box(by["Front"]), ((19.8, 9.8, 0), (26, 10, 2.7)), "cut at the middle of the party wall, which it meets")
                self.assertEqual(box(by["A"])[0], (20, 10, 0))
                self.assertEqual([cs.refs[k].is_a() for k in ("new-1", "new-2", "new-3")], ["IfcElementAssembly", "IfcSpace", "IfcSpace"])
                self.assertEqual({x.Name for x in cs.direct_parts(cs.refs["new-1"])}, {"Inner", "Basin"})
                zone = model.by_type("IfcZone")[0]
                self.assertEqual((zone.Name, {x.Name for r in zone.IsGroupedBy for x in r.RelatedObjects}), ("Flat", {"A", "B"}))
                self.assertEqual(len([b for b in model.by_type("IfcRelSpaceBoundary") if b.RelatingSpace.Name == "A"]) > 4, True)
                self.sound(model)

    def test_walls_that_stand_here(self):
        """The model's walls stay where the flat's would lie on them, thicker and drawn the other way too: the flat's door is moved into the one it was in, opening as it did, and no wall is there twice."""
        lib = source()
        for name, way in (("as the flat's", 1), ("the other way", -1)):
            with self.subTest(name):
                model = house("IFC4X3_ADD2")
                party, corridor = [[26, 8], [26, 18]][::way], [[30, 16], [15, 16]][::way]
                cs = core.ChangeSet(model, libraries={"House": {"file": lib, "name": "House"}})
                cs.apply([wall("Own party", *party, thickness=0.3), wall("Own corridor", *corridor, thickness=0.3)])
                own = {w.Name: (w.GlobalId, box(w)) for w in model.by_type("IfcWall")}
                cs = fetch(model, lib, at=[20, 10])
                self.assertEqual(named(model, "IfcWall"), {"Front": 1, "Gable": 1, "Inner": 1, "Own party": 1, "Own corridor": 1})
                by = {x.Name: x for x in model.by_type("IfcProduct") if not x.is_a("IfcOpeningElement")}
                for k, (guid, size) in own.items():
                    self.assertEqual(by[k].GlobalId, guid)
                    self.assertEqual([p[2] for p in box(by[k])], [p[2] for p in size])
                self.assertEqual(cs.host_of(by["Entrance"]), by["Own corridor"])
                there = {x.Name: x for x in lib.by_type("IfcDoor")}["Entrance"]
                for k in range(2):  # its axes run as in the file it came from, which was only moved
                    for a, b in zip(core._cs_placement(by["Entrance"].ObjectPlacement)[k], core._cs_placement(there.ObjectPlacement)[k]):
                        self.assertAlmostEqual(a, b, 6)
                at = [sum(c) / 2 - d for c, d in zip(zip(*box(by["Entrance"])), (19.9, 9.9, 0))], [sum(c) / 2 for c in zip(*box(there))]
                self.assertAlmostEqual(at[0][0], at[1][0], 2)
                self.assertLess(abs(at[0][1] - at[1][1]), 0.2)
                self.assertTrue(any("stand here already" in n for n in cs.notes), cs.notes)
                self.assertTrue(any("1 doors, windows and openings" in n for n in cs.notes), cs.notes)
                self.assertEqual([(r["ifc_class"], r["name"]) for r in cs.deleted], [])
                self.sound(model)

    def test_a_wall_that_reaches_half_way(self):
        """Where a wall here covers a part of a flat's, the flat's goes on from where it ends, and a window there is the one that stands here already."""
        lib, model = source(), house("IFC4X3_ADD2")
        cs = fetch(model, lib, at=[20.1, 10.1], before=[wall("Own front", [15, 10], [25.5, 10]), hole("new-1", 9, "Own window", "window")])
        self.assertEqual(named(model, "IfcWall")["Front"], 1)
        front = next(w for w in model.by_type("IfcWall") if w.Name == "Front")
        self.assertEqual(box(front)[0][0], 25.5)
        self.assertIn(box(front)[1][0], (25.9, 26.1), "to the corner with the party wall")
        self.assertEqual(named(model, "IfcWindow"), {"Own window": 1}, cs.notes)

    def test_moved_and_turned(self):
        """The flat lies as in its file, turned about the anchor and moved to where that goes, whatever way its storey lies."""
        lib = source()
        storey = lib.by_type("IfcBuildingStorey")[0]
        cs = core.ChangeSet(lib)
        cs.set_local(storey.ObjectPlacement, [[0.6, 0.8, 0.0], [-0.8, 0.6, 0.0], [0.0, 0.0, 1.0], [7.0, -3.0, 5.0]])
        for turn, anchor in ((90, None), (37, [6, 6])):
            model = house("IFC4X3_ADD2")
            fetch(model, lib, at=[20, 10], rotation=turn, anchor=anchor)
            c, s = core.math.cos(core.math.radians(turn)), core.math.sin(core.math.radians(turn))
            ax, ay = anchor or (0.1, 0.1)  # the corner of its rooms, at the face of its walls
            theirs, ours = core.ChangeSet(lib), core.ChangeSet(model)
            inv = core._cs_invert(core._cs_placement(storey.ObjectPlacement))
            for name in ("Basin", "A", "Inner door", "Window B", "Gable"):  # a wall's ends follow the walls it meets here
                a, b = (next(x for x in m.by_type("IfcProduct") if x.Name == name) for m in (lib, model))
                was = [sum(v) / len(v) for v in zip(*(core._cs_at(inv, p) for p in theirs.corners_in(a, core._cs_axes(None))))]
                now = [sum(v) / len(v) for v in zip(*ours.corners_in(b, core._cs_axes(None)))]
                want = (20 + c * (was[0] - ax) - s * (was[1] - ay), 10 + s * (was[0] - ax) + c * (was[1] - ay), was[2])
                for p, q in zip(now, want):
                    self.assertLess(abs(p - q), 0.11 if name == "Gable" else 0.005, "%s turned %s" % (name, turn))

    def test_where_it_lies_in_its_file(self):
        lib, model = source(), house("IFC4X3_ADD2")
        fetch(model, lib, at=None)
        for name in ("Basin", "B", "Entrance"):
            self.assertEqual(*(box(next(x for x in m.by_type("IfcProduct") if x.Name == name)) for m in (lib, model)))

    def test_twice(self):
        """The same flat beside itself: the wall between them is one, the assemblies are of one type, which the types and materials are too, and every GlobalId is its own. On top of itself it is refused."""
        lib = source()
        run(lib, {"tool": "assign", "ids": [next(w.GlobalId for w in lib.by_type("IfcWall") if w.Name == n) for n in ("Inner", "Gable")], "material": "Brick"})
        model = house("IFC4X3_ADD2")
        cs = fetch(model, lib, {"at": [0, 0], "name": "Lgh 1"}, {"at": [6, 0], "name": "Lgh 2"})
        self.assertEqual(named(model, "IfcWall"), {"Front": 2, "Corridor": 2, "Gable": 1, "Party": 2, "Inner": 2}, cs.notes)
        self.assertEqual((named(model, "IfcSpace"), named(model, "IfcDoor")), ({"A": 2, "B": 2}, {"Inner door": 2, "Entrance": 2}))
        self.assertEqual((named(model, "IfcMaterial"), named(model, "IfcZone")), ({"Brick": 1}, {"Lgh 1": 1, "Lgh 2": 1}))
        flats = model.by_type("IfcElementAssembly")
        self.assertEqual([x.Name for x in flats], ["Lgh 1", "Lgh 2"])
        self.assertEqual(el.get_type(flats[0]), el.get_type(flats[1]))
        self.assertTrue(any("names that other rooms" in n for n in cs.notes), cs.notes)
        self.assertEqual(state(model, lib)["count"], 2)
        self.sound(model)
        before = model.to_string()
        with self.assertRaisesRegex(core.ModelOpsError, "would lie over the room"):
            fetch(model, lib, finish=False)
        self.assertEqual(model.to_string(), before)

    def test_a_wall_in_the_way(self):
        lib, model = source(), house("IFC4X3_ADD2")
        with self.assertRaisesRegex(core.ModelOpsError, "'Across' stands in the way of the room 'A'"):
            fetch(model, lib, at=[0, 0], before=[wall("Across", [-2, 3], [2, 3])], finish=False)

    def test_units(self):
        """A file in millimetres, and a model in them, give the same flat; what the file said is the same whatever the model counts in."""
        lib, metres = source(), house("IFC4X3_ADD2")
        fetch(metres, lib, at=[20, 10])
        want = {x.Name: box(x) for x in metres.by_type("IfcElement") if x.Representation}
        small = ifcopenshell.util.unit.convert_file_length_units(lib, "MILLIMETRE")
        for name, file, model in (("library", small, house("IFC4X3_ADD2")), ("model", lib, ifcopenshell.util.unit.convert_file_length_units(house("IFC4X3_ADD2"), "MILLIMETRE"))):
            with self.subTest(name):
                fetch(model, file, at=[20, 10])
                self.assertEqual({x.Name: box(x) for x in model.by_type("IfcElement") if x.Representation}, want)
                self.assertEqual(state(model, file)["flats"][0]["state"], "same")

    def test_schemas(self):
        """A file of an earlier schema is rewritten in a copy, and its source is still known by what the file itself says; one of a later schema is refused."""
        for old, new in (("IFC2X3", "IFC4"), ("IFC2X3", "IFC4X3_ADD2"), ("IFC4", "IFC4X3_ADD2")):
            with self.subTest(old, new=new):
                lib, model = source(old), house(new)
                was = lib.to_string()
                cs = fetch(model, lib, at=[20, 10])
                self.assertEqual(lib.to_string(), was)
                self.assertEqual(sum(named(model, "IfcWall").values()), 5)
                self.assertTrue(any("rewritten to" in n for n in cs.notes))
                self.assertEqual(state(model, lib)["flats"][0]["state"], "same")
                self.sound(model)
        with self.assertRaisesRegex(core.ModelOpsError, "not taken back"):
            fetch(house("IFC4"), source("IFC4X3_ADD2"), finish=False)

    def test_types_the_model_has(self):
        """A type with the GlobalId of the flat's is the model's own, and one of the same name alone is another."""
        lib = source("IFC4X3_ADD2", {"tool": "define_type", "kind": "door", "name": "D9", "width": 0.9, "height": 2.0})
        t = lib.by_type("IfcDoorType")[0]
        doors = [d.GlobalId for d in lib.by_type("IfcDoor")]
        run(lib, {"tool": "swap_fill", "id": doors[0], "fill": "door", "type": t.GlobalId, "width": 0.9, "height": 2.0})
        model = house("IFC4X3_ADD2")
        cs = core.ChangeSet(model, libraries={"House": {"file": lib, "name": "House"}})
        cs.apply([{"tool": "append_type", "library": "House", "type": "D9"}])
        fetch(model, lib, {"at": [0, 0]}, {"at": [20, 0]})
        self.assertEqual([(x.GlobalId, len(x.Types[0].RelatedObjects)) for x in model.by_type("IfcDoorType")], [(t.GlobalId, 2)])

    def test_rooms_by_name(self):
        """Rooms named one by one give the same flat without the zone's reference, and what is not one flat is refused."""
        lib, model = source(), house("IFC4X3_ADD2")
        cs = fetch(model, lib, rooms=["A", next(x.GlobalId for x in lib.by_type("IfcSpace") if x.Name == "B")], name="Mine")
        self.assertEqual((named(model, "IfcSpace"), named(model, "IfcZone"), cs.refs["new-1"].Name), ({"A": 1, "B": 1}, {"Mine": 1}, "Mine"))
        for rooms, why in ((["C"], "no room or zone named 'C'"), ([], "rooms must list"), (["Front"], "no room or zone"), ([lib.by_type("IfcWall")[0].GlobalId], "not a room or a zone")):
            with self.assertRaisesRegex(core.ModelOpsError, why):
                fetch(house("IFC4X3_ADD2"), lib, rooms=rooms, finish=False)


class SourceTest(unittest.TestCase):
    """read_flat_sources: what the source says otherwise, and only that."""
    def changes(self, model, lib):
        row = state(model, lib)["flats"][0]
        return row["state"], {k: sorted(x["name"] for x in row[k]) for k in ("changed", "added", "removed") if row[k]}

    def test_what_changed(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib, model = source(schema), house(schema)
                cs = fetch(model, lib, at=[20, 10], rotation=30)
                self.assertEqual(self.changes(model, lib), ("same", {}))
                # What is changed here, or beside the flat there, is no change of the flat there.
                mine = {x.Name: x.GlobalId for x in model.by_type("IfcProduct")}
                run(model, {"tool": "transform_elements", "ids": [mine["Basin"]], "dx": 0.5, "dy": 0, "dz": 0}, {"tool": "delete_elements", "ids": [mine["Inner door"]], "confirm": True})
                theirs = {x.Name: x.GlobalId for x in lib.by_type("IfcProduct")}
                run(lib, {"tool": "transform_elements", "ids": [theirs["Table N"]], "dx": 0.5, "dy": 0, "dz": 0}, {"tool": "delete_elements", "ids": [theirs["Window N"]], "confirm": True})
                lib = type(lib).from_string(lib.to_string())
                model = type(model).from_string(model.to_string())
                self.assertEqual(self.changes(model, lib), ("same", {}))
                run(lib, {"tool": "transform_elements", "ids": [theirs["Basin"]], "dx": 0.5, "dy": 0, "dz": 0}, {"tool": "delete_elements", "ids": [theirs["Window B"]], "confirm": True},
                    {"tool": "set_attributes", "items": [{"id": theirs["B"], "name": "B2"}]}, hole(theirs["Inner"], 4, "New door"))
                self.assertEqual(self.changes(model, lib), ("changed", {"changed": ["B2", "Basin"], "added": ["New door"], "removed": ["Window B"]}))
                row = state(model, lib)["flats"][0]
                here = {x["name"]: [model.by_id(i).Name for i in x["here"]] for x in row["changed"] + row["removed"]}
                self.assertEqual(here, {"Basin": ["Basin"], "B2": ["B"], "Window B": ["Window B"]})
                # Fetched once more elsewhere it is of the new source, and the first still of the old.
                fetch(model, lib, at=[60, 10])
                self.assertEqual(sorted(f["state"] for f in state(model, lib)["flats"]), ["changed", "same"])
                if schema != "IFC2X3":
                    self.assertEqual(len({el.get_type(a).Name for a in model.by_type("IfcElementAssembly")}), 2)

    def test_a_flat_repeated_here(self):
        """A copy of the flat made here (copy_elements) knows its source too."""
        lib, model = source(), house("IFC4X3_ADD2")
        cs = fetch(model, lib, at=[20, 10])
        run(model, {"tool": "copy_elements", "ids": [cs.refs["new-1"].GlobalId], "dx": 0, "dy": 40, "dz": 0})
        got = state(model, lib)
        self.assertEqual([f["state"] for f in got["flats"]], ["same", "same"])

    def test_gone_and_not_open(self):
        lib, model = source(), house("IFC4X3_ADD2")
        fetch(model, lib)
        self.assertEqual(core.read_flat_sources(model)["flats"][0]["state"], "not_open")
        self.assertEqual(state(model, source())["flats"][0]["state"], "gone", "another file, with other GlobalIds")
        self.assertEqual(core.read_flat_sources(house("IFC4")), {"count": 0, "changed": 0, "flats": []})

    def test_a_flat_without_parts(self):
        """One room without anything in it has no assembly, and its zone keeps the source."""
        lib, model = source(), house("IFC4X3_ADD2")
        cs = fetch(model, lib, rooms=["B"])
        self.assertEqual((cs.refs["new-1"].is_a(), cs.refs["new-2"].Name, len(model.by_type("IfcElementAssembly"))), ("IfcZone", "B", 0))
        self.assertEqual(state(model, lib)["flats"][0]["state"], "same")

    def test_what_a_file_said_is_read_the_same(self):
        """The print of a room and a wall kept in files: a later version of the core has to read the same, or every flat would read as changed."""
        import ifcopenshell
        model = ifcopenshell.file.from_string(PRINTED)
        cs = core.ChangeSet(model)
        storey = model.by_type("IfcBuildingStorey")[0]
        self.assertEqual([cs.source_print(model.by_type(c)[0], storey) for c in ("IfcSpace", "IfcWall")], PRINTS)


PRINTED = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');
FILE_NAME('','2027-01-01T00:00:00',(''),(''),'','','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('0000000000000000000001',$,'P',$,$,$,$,(#4),#2);
#2=IFCUNITASSIGNMENT((#3));
#3=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);
#4=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#7,$);
#5=IFCCARTESIANPOINT((0.,0.,0.));
#6=IFCCARTESIANPOINT((1250.,-300.5,0.));
#7=IFCAXIS2PLACEMENT3D(#5,$,$);
#8=IFCAXIS2PLACEMENT3D(#6,$,$);
#9=IFCLOCALPLACEMENT($,#8);
#10=IFCLOCALPLACEMENT(#9,#8);
#11=IFCBUILDINGSTOREY('0000000000000000000002',$,'S',$,$,#9,$,$,.ELEMENT.,0.);
#12=IFCRECTANGLEPROFILEDEF(.AREA.,$,$,4000.,200.);
#13=IFCDIRECTION((0.,0.,1.));
#14=IFCEXTRUDEDAREASOLID(#12,#7,#13,2700.);
#15=IFCSHAPEREPRESENTATION(#4,'Body','SweptSolid',(#14));
#16=IFCPRODUCTDEFINITIONSHAPE($,$,(#15));
#17=IFCSPACE('0000000000000000000003',$,'101',$,$,#10,#16,'Hall',.ELEMENT.,.INTERNAL.,$);
#18=IFCWALL('0000000000000000000004',$,'W',$,$,#10,#16,$,.PARTITIONING.);
#19=IFCRELAGGREGATES('0000000000000000000005',$,$,$,#11,(#17));
#20=IFCRELCONTAINEDINSPATIALSTRUCTURE('0000000000000000000006',$,$,$,(#18),#11);
#21=IFCPROPERTYSINGLEVALUE('FireRating',$,IFCLABEL('EI60'),$);
#22=IFCPROPERTYSET('0000000000000000000007',$,'Pset_WallCommon',$,(#21));
#23=IFCRELDEFINESBYPROPERTIES('0000000000000000000008',$,$,$,(#18),#22);
#24=IFCMATERIAL('Brick',$,$);
#25=IFCRELASSOCIATESMATERIAL('0000000000000000000009',$,$,$,(#18),#24);
ENDSEC;
END-ISO-10303-21;
"""
PRINTS = ["ni:///sha-256;hV7Kal1VM9f2vRPdLPFTWqpTNwA92w3V4tWslEnDpRw", "ni:///sha-256;zMc6AzQLGHZNBAB2FSXH3bjw2QYvB8vepLMxmxLpqrw"]


if __name__ == "__main__":
    unittest.main()
