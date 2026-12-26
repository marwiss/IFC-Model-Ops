# SPDX-License-Identifier: AGPL-3.0-or-later
"""The structure as it is analysed, the resources of the work, and objectives with their metrics, 1.63.0, catalogue 1.54.0."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

FIXED = {d: True for d in ("x", "y", "z", "rx", "ry", "rz")}
PIN = dict(FIXED, rx=False, ry=False, rz=False)


def op(tool, **fields):
    return dict({"tool": tool}, **fields)


def frame(old=False):
    """A portal of two columns and a beam with a slab, two load cases and a combination, and loads of every kind."""
    return [op("create_structural_model", name="Frame"),                                                     # 1
            op("create_structural_connection", name="A", at=[0, 0, 0], support=FIXED),                       # 2
            op("create_structural_connection", name="B", at=[6, 0, 0], support=dict(PIN, rz=50)),            # 3
            op("create_structural_member", name="Column A", start=[0, 0, 0], end=[0, 0, 4]),                 # 4
            op("create_structural_member", name="Column B", start=[6, 0, 0], end=[6, 0, 4]),                 # 5
            op("create_structural_member", name="Beam", start=[0, 0, 4], end=[6, 0, 4], end_release=["ry"]),  # 6
            op("create_structural_member", name="Slab", outline=[[0, 0, 4], [6, 0, 4], [6, 5, 4], [0, 5, 4]], thickness=0.2),  # 7
            op("create_load_group", name="Weight", action_type="PERMANENT_G", action_source="DEAD_LOAD_G"),  # 8
            op("create_load_group", name="Snow", action_type="VARIABLE_Q", action_source="SNOW_S"),          # 9
            op("create_load_group", name="ULS", type="LOAD_COMBINATION", purpose="ULS",
               groups=[{"id": "Weight", "factor": None if old else 1.35}, {"id": "Snow", "factor": None if old else 1.5}]),  # 10
            op("create_structural_load", on="new-6", group="Snow", name="Even", force=[0, 0, -4.5], projected=True),   # 11
            op("create_structural_load", on="new-6", group="Weight", name="Point", force=[0, 0, -12], moment=[0, 3, 0], distance=2),  # 12
            op("create_structural_load", on="new-7", group="Snow", name="Area", force=[0, 0, -1.6]),         # 13
            op("create_structural_load", on="new-2", group="Weight", name="Node", force=[1, 0, 0])]          # 14


def by_name(rows):
    return {r["name"]: r for r in rows}


def facts(model):
    return {k: by_name(v) for k, v in core._ChangeSet(model).structural_facts().items()}


def loose(model):
    """The resources nothing names, which no operation may leave (bSI rule IFC106)."""
    return sorted("#%d %s" % (e.id(), e.is_a()) for e in model if not e.is_a("IfcRoot") and not model.get_total_inverses(e) and not e.is_a("IfcRepresentationContext") and not e.is_a("IfcExternalReferenceRelationship") and not e.is_a("IfcResourceApprovalRelationship"))


class StructureTest(unittest.TestCase):
    def test_the_nodes_names(self):
        """node_names (P-1989, 1.102.0): what is made at the ends is named so, and a node of the model keeps its name."""
        for schema in SCHEMAS:
            model = house(schema)
            run(model, op("create_structural_model", name="Frame"), op("create_structural_connection", name="A", at=[0, 0, 0]),
                op("create_structural_member", start=[0, 0, 0], end=[0, 0, 4], node_names=["Knut 1", "Knut 2"]),
                op("create_structural_member", start=[0, 0, 4], end=[6, 0, 4], node_names=[None, " Knut 3 "]),
                op("create_structural_member", start=[6, 0, 4], end=[6, 0, 0], node_names=None),
                op("create_structural_member", start=[6, 0, 0], end=[9, 0, 0], node_names=[None, None]))
            self.assertEqual({n: r["at"] for n, r in facts(model)["nodes"].items()},
                             {"A": [0, 0, 0], "Knut 2": [0, 0, 4], "Knut 3": [6, 0, 4], "Node 1": [6, 0, 0], "Node 2": [9, 0, 0]})
            self.assertEqual(rule_errors(model), [])
            for words, fields in (("two names", {"node_names": ["Knut 9"]}), ("two names", {"node_names": [1, 2]}), ("two names", {"node_names": "AB"}),
                                  ("is for a line member", {"start": None, "end": None, "outline": [[0, 0, 4], [6, 0, 4], [6, 5, 4]], "node_names": ["a", "b"]})):
                refused(self, model, words, dict(op("create_structural_member", start=[0, 0, 0], end=[0, 5, 0]), **fields))

    def test_a_frame_in_every_schema(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                before = loose(model)
                run(model, *frame(schema == "IFC2X3"))
                self.assertEqual(rule_errors(model), [])
                self.assertEqual(loose(model), before)
                f = facts(model)
                self.assertEqual({n: r["at"] for n, r in f["nodes"].items()}, {"A": [0, 0, 0], "B": [6, 0, 0], "Node 1": [0, 0, 4], "Node 2": [6, 0, 4]})
                self.assertEqual(f["nodes"]["A"]["support"], FIXED)
                self.assertEqual(f["nodes"]["B"]["support"], dict(PIN, rz=50))
                self.assertIsNone(f["nodes"]["Node 1"]["support"])
                self.assertEqual(f["members"]["Beam"]["end_release"], ["ry"])
                self.assertEqual(f["members"]["Beam"]["start_release"], [])
                self.assertEqual(len(f["members"]["Slab"]["nodes"]), 2, "the slab is joined where the frame's nodes are at its corners")
                self.assertAlmostEqual(f["members"]["Slab"]["thickness"], 0.2)
                self.assertEqual([(g["factor"]) for g in f["load_groups"]["ULS"]["groups"]], [None, None] if schema == "IFC2X3" else [1.35, 1.5])
                loads = f["loads"]
                self.assertEqual({n: x["kind"] for n, x in loads.items()}, {"Even": "line", "Point": "point", "Area": "area", "Node": "point"})
                self.assertEqual(loads["Even"]["force"], [0, 0, -4.5])
                self.assertTrue(loads["Even"]["projected"])
                self.assertEqual((loads["Point"]["distance"], loads["Point"]["moment"]), (2, [0, 3, 0]))
                self.assertEqual(len({i.ObjectPlacement.id() for c in ("IfcStructuralItem", "IfcStructuralActivity") for i in model.by_type(c)}) == 1, schema != "IFC2X3", "one placement for all, where IFC allows it")
                self.assertEqual(model.by_type("IfcStructuralLoadPlanarForce")[0].PlanarForceZ, -1600, "newtons per square metre in the file")

    def test_a_file_in_millimetres_and_kilonewtons(self):
        import ifcopenshell.api.unit
        model = house("IFC4")
        ifcopenshell.api.unit.assign_unit(model, units=[ifcopenshell.api.unit.add_si_unit(model, unit_type="LENGTHUNIT", prefix="MILLI"),
                                                        ifcopenshell.api.unit.add_si_unit(model, unit_type="FORCEUNIT", prefix="KILO")])
        run(model, *frame())
        self.assertEqual(rule_errors(model), [])
        f = facts(model)
        self.assertEqual(f["members"]["Beam"]["end"], [6, 0, 4])
        self.assertEqual(f["loads"]["Node"]["force"], [1, 0, 0])
        point = next(a for a in model.by_type("IfcStructuralPointAction") if a.Name == "Node")
        self.assertEqual(point.AppliedLoad.ForceX, 1, "kilonewtons, the file's own unit")
        self.assertEqual(f["loads"]["Even"]["force"], [0, 0, -4.5])
        self.assertEqual(f["nodes"]["B"]["support"]["rz"], 50)

    def test_a_model_placed_apart_from_its_building(self):
        """The building stands moved and turned on its site, and the file's analysis model has coordinates of its own: what is given and
        read is in the building, and what is written lies where it says in the world."""
        import ifcopenshell.util.placement as placement
        at = getattr(placement, "get_local_placement", None) or placement.get_placement
        for schema in SCHEMAS:
            for turn, origin in ((90, (100.0, 50.0, 2.0)), (30, (0.0, 0.0, 0.0)), (0, (0.0, 7.0, 0.0))):
                with self.subTest(schema, turn=turn):
                    model, old = house(schema), schema == "IFC2X3"
                    b = model.by_type("IfcBuilding")[0]
                    axes = lambda o, deg: model.createIfcAxis2Placement3D(model.createIfcCartesianPoint(o), model.createIfcDirection((0.0, 0.0, 1.0)),  # noqa: E731
                                                                          model.createIfcDirection((math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0.0)))
                    b.ObjectPlacement = model.createIfcLocalPlacement(None, axes((10.0, 20.0, 1.0), 15))
                    run(model, op("create_structural_model", name="Frame"), op("create_structural_connection", name="A", at=[0, 0, 0]))
                    # Another program's model: its placement in the world, and a node at its own origin.
                    own = model.createIfcLocalPlacement(None, axes(origin, 15 + turn))
                    node = model.by_type("IfcStructuralPointConnection")[0]
                    was, node.ObjectPlacement = node.ObjectPlacement, own
                    if old:
                        model.remove(was)
                    if not old:
                        model.by_type("IfcStructuralAnalysisModel")[0].SharedPlacement = own
                    world = lambda e, v: [sum(at(e.ObjectPlacement)[i][k] * c for k, c in enumerate(tuple(v.VertexGeometry.Coordinates) + (1.0,))) for i in range(3)]  # noqa: E731
                    home = at(b.ObjectPlacement)
                    inside = lambda p: [sum(home[k][i] * (p[k] - home[k][3]) for k in range(3)) for i in range(3)]  # noqa: E731
                    first = facts(model)["nodes"]["A"]["at"]
                    for got, want in zip(first, inside(origin)):
                        self.assertAlmostEqual(got, want, 6)
                    roller = dict(PIN, y=False)
                    held = PIN if old and turn == 30 else roller
                    run(model, op("edit_structural_item", id=node.GlobalId, at=[1, 2, 3], support=held),
                        op("create_structural_member", name="Beam", start=[1, 2, 3], end=[6, 2, 3], axis=[0, 1, 1]),
                        op("create_structural_member", name="Slab", outline=[[1, 2, 3], [6, 2, 3], [6, 5, 3]], thickness=0.2),
                        op("create_load_group", name="Wind"),
                        op("create_structural_load", on="new-1", group="Wind", name="Side", force=[2, 1, -3]),
                        op("create_structural_load", on="new-1", group="Wind", name="Own", force=[0, 0, -1], coordinates="local"))
                    self.assertEqual(rule_errors(model), [])
                    f = facts(model)
                    self.assertEqual(f["nodes"]["A"]["at"], [1, 2, 3])
                    self.assertEqual(f["nodes"]["A"]["support"], held)
                    self.assertEqual(len(f["nodes"]), 2, "the beam took the node there was")
                    beam = f["members"]["Beam"]
                    self.assertEqual((beam["start"], beam["end"]), ([1, 2, 3], [6, 2, 3]))
                    for got, want in zip(beam["axis"] or (), (0, math.sqrt(0.5), math.sqrt(0.5))):
                        self.assertAlmostEqual(got, want, 6)
                    self.assertEqual(f["members"]["Slab"]["outline"], [[1, 2, 3], [6, 2, 3], [6, 5, 3]])
                    self.assertEqual(f["loads"]["Side"]["force"], [2, 1, -3])
                    self.assertEqual(f["loads"]["Own"]["force"], [0, 0, -1])
                    # In the world: the node where the building says, and the force along the building's axes.
                    lies = inside(world(node, node.Representation.Representations[0].Items[0]))
                    for got, want in zip(lies, (1, 2, 3)):
                        self.assertAlmostEqual(got, want, 6)
                    load = next(a for a in model.by_type("IfcStructuralAction") if a.Name == "Side")
                    v, frame = [load.AppliedLoad.LinearForceX, load.AppliedLoad.LinearForceY, load.AppliedLoad.LinearForceZ], at(load.ObjectPlacement)
                    v = [sum(frame[i][k] * v[k] for k in range(3)) for i in range(3)]
                    for got, want in zip([sum(home[k][i] * v[k] for k in range(3)) for i in range(3)], (2000, 1000, -3000)):
                        self.assertAlmostEqual(got, want, 3)
                    if old and turn == 30:
                        with self.assertRaises(core.DataspatiumError):
                            run(model, op("edit_structural_item", id=node.GlobalId, support=roller))

    def test_units_changed_afterwards(self):
        model = house("IFC4X3_ADD2")
        run(model, *frame(), op("create_structural_load", on="new-6", group="Snow", name="Rising", force=[0, 0, -1], end_force=[0, 0, -3]))
        was = facts(model)
        run(model, op("set_units", length="mm", convert=True))
        self.assertEqual(facts(model), was)
        self.assertEqual(model.by_type("IfcStructuralLoadConfiguration")[0].Locations[1][0], 6000)

    def test_a_node_moves_with_all_that_ends_in_it(self):
        model = house("IFC4X3_ADD2")
        run(model, *frame(), op("create_structural_load", on="new-6", group="Snow", name="Rising", force=[0, 0, -1], end_force=[0, 0, -3]))
        node = by_name(core._ChangeSet(model).structural_facts()["nodes"])["Node 2"]
        n = facts(model)["nodes"]["Node 2"]["id"]
        refused(self, model, "one plane", op("edit_structural_item", id=n, at=[8, 0, 4.5]))
        run(model, op("edit_structural_item", id=n, at=[8, 0, 4]))
        f = facts(model)
        self.assertEqual(f["nodes"]["Node 2"]["id"], node["id"])
        self.assertEqual((f["members"]["Beam"]["end"], f["members"]["Column B"]["end"], f["members"]["Slab"]["outline"][1]), ([8, 0, 4],) * 3)
        self.assertAlmostEqual(f["loads"]["Point"]["distance"], 8 / 3, 6, "a third along, as before")
        self.assertEqual(model.by_type("IfcStructuralLoadConfiguration")[0].Locations[1][0], 8)
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(loose(model), [])
        refused(self, model, "is there already", op("edit_structural_item", id=n, at=[6, 0, 0]))
        refused(self, model, "move with their nodes", op("transform_elements", ids=[f["members"]["Beam"]["id"]], dx=1, dy=0, dz=0))
        refused(self, model, "no local placement", op("copy_elements", ids=[f["members"]["Beam"]["id"]], dx=1, dy=0, dz=0))

    def test_the_parts_change_in_place(self):
        model = house("IFC4")
        cs = run(model, *frame())
        ref = {k: v.GlobalId for k, v in cs.refs.items()}
        run(model, op("edit_structural_item", id=ref["new-3"], name="Support B", support=FIXED),
            op("edit_structural_item", id=ref["new-6"], predefined_type="PIN_JOINED_MEMBER", axis=[0, 1, 0], start_release=["ry", "rz"], end_release=[]),
            op("edit_structural_item", id=ref["new-7"], thickness=0.25, predefined_type="BENDING_ELEMENT"),
            op("edit_structural_item", id=ref["new-9"], coefficient=0.8, purpose="Roof"),
            op("edit_structural_item", id=ref["new-10"], groups=[{"id": "Snow", "factor": 1.5}]),
            op("edit_structural_item", id=ref["new-12"], force=[0, 0, -20], distance=3, group="Snow"),
            op("edit_structural_item", id=ref["new-11"], projected=False, coordinates="local"),
            op("edit_structural_item", id=ref["new-1"], description="Seen from the south", predefined_type="IN_PLANE_LOADING_2D"))
        f = facts(model)
        self.assertEqual({k: f[a][b]["id"] for k, a, b in (("new-3", "nodes", "Support B"), ("new-6", "members", "Beam"), ("new-12", "loads", "Point"))}, {k: ref[k] for k in ("new-3", "new-6", "new-12")})
        self.assertEqual(f["nodes"]["Support B"]["support"], FIXED)
        self.assertEqual((f["members"]["Beam"]["start_release"], f["members"]["Beam"]["end_release"], f["members"]["Beam"]["axis"]), (["ry", "rz"], [], [0, 1, 0]))
        self.assertAlmostEqual(f["members"]["Slab"]["thickness"], 0.25)
        self.assertEqual([g["factor"] for g in f["load_groups"]["ULS"]["groups"]], [1.5])
        point = f["loads"]["Point"]
        self.assertEqual((point["force"], point["moment"], point["distance"], point["group"]), ([0, 0, -20], [0, 3, 0], 3, ref["new-9"]))
        self.assertEqual((f["loads"]["Even"]["coordinates"], f["loads"]["Even"]["projected"]), ("local", False))
        self.assertEqual(f["models"]["Frame"]["predefined_type"], "IN_PLANE_LOADING_2D")
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(loose(model), [])

    def test_a_member_stands_for_an_element(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, op("define_type", kind="wall", name="Wall 200", layers=[{"material": "Concrete", "thickness": 0.2}]),
                         op("create_wall", storey="Plan 1", start=[0, 0], end=[6, 0], thickness=None, height=3, type="new-1"),
                         op("create_element", storey="Plan 1", ifc_class="IfcColumn", name="Post", at=[0, 5], shape={"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 3}),
                         op("assign", ids=["new-3"], material="Timber"),
                         op("create_structural_model", name="Frame"),
                         op("create_structural_member", name="Post", start=[0, 5, 0], end=[0, 5, 3], element="new-3"),
                         op("create_structural_member", name="Wall", outline=[[0, 0, 0], [6, 0, 0], [6, 0, 3], [0, 0, 3]], element="new-2"))
                f = facts(model)["members"]
                self.assertEqual((f["Post"]["element"], f["Wall"]["element"]), (cs.refs["new-3"].GlobalId, cs.refs["new-2"].GlobalId))
                self.assertAlmostEqual(f["Wall"]["thickness"], 0.2, 9, "the layers' own")
                import ifcopenshell.util.element as el
                self.assertEqual(el.get_material(model.by_guid(f["Post"]["id"])).Name, "Timber")
                self.assertEqual(rule_errors(model), [])
                run(model, op("delete_elements", ids=[cs.refs["new-3"].GlobalId], confirm=True))
                self.assertIsNone(facts(model)["members"]["Post"]["element"])
                self.assertEqual(rule_errors(model), [])

    def test_a_node_on_a_member(self):
        model = house("IFC4")
        cs = run(model, *frame())
        column = cs.refs["new-4"].GlobalId
        refused(self, model, "not on the member", op("create_structural_connection", at=[1, 0, 2], members=[column]))
        cs = run(model, op("create_structural_connection", at=[0, 0, 2], members=[column]), op("create_structural_member", name="Brace", start=[0, 0, 2], end=[3, 0, 4]))
        f = facts(model)
        self.assertEqual(len(f["members"]["Column A"]["nodes"]), 3)
        self.assertIn(cs.refs["new-1"].GlobalId, f["members"]["Brace"]["nodes"])
        refused(self, model, "would leave the member", op("edit_structural_item", id=cs.refs["new-1"].GlobalId, at=[0.5, 0, 2]))
        run(model, op("edit_structural_item", id=cs.refs["new-1"].GlobalId, at=[0, 0, 2.5]))
        self.assertEqual(rule_errors(model), [])

    def test_deleting(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                kept, counts = loose(model), len(list(model))
                cs = run(model, *frame(schema == "IFC2X3"))
                ref = {k: v.GlobalId for k, v in cs.refs.items()}
                refused(self, model, "joins 'Column A'", op("delete_elements", ids=[ref["new-2"]], confirm=True))
                run(model, op("delete_elements", ids=[ref["new-4"], ref["new-2"]], confirm=True))
                f = facts(model)
                self.assertNotIn("Node", f["loads"], "the load on the node goes with it")
                self.assertNotIn("Column A", f["members"])
                self.assertEqual(f["members"]["Beam"]["start"], [0, 0, 4], "the vertex they shared stays")
                run(model, op("delete_elements", ids=[ref["new-9"]], confirm=True))
                f = facts(model)
                self.assertEqual((sorted(f["loads"]), sorted(f["load_groups"]), len(f["load_groups"]["ULS"]["groups"])), (["Point"], ["ULS", "Weight"], 1))
                self.assertEqual(rule_errors(model), [])
                self.assertEqual(loose(model), kept)
                cs = run(model, op("delete_elements", ids=[ref["new-1"]], confirm=True))
                self.assertFalse(any(facts(model).values()), "a model goes with all it holds")
                self.assertEqual([c for c in ("IfcStructuralItem", "IfcStructuralActivity", "IfcTopologyRepresentation", "IfcVertexPoint", "IfcBoundaryCondition", "IfcStructuralLoad") if model.by_type(c)], [])
                self.assertEqual(loose(model), kept)
                self.assertLess(len(list(model)), counts + 25, "but the units and the context")
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        refused(self, model, "make one with create_structural_model", op("create_structural_connection", at=[0, 0, 0]))
        run(model, *frame())
        for words, step in (("no length", op("create_structural_member", start=[0, 0, 0], end=[0, 0, 0])),
                            ("one plane", op("create_structural_member", outline=[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 1]])),
                            ("crosses itself", op("create_structural_member", outline=[[0, 0, 0], [1, 1, 0], [1, 0, 0], [0, 1.5, 0]])),
                            ("start and end for a line", op("create_structural_member", name="Nothing")),
                            ("cannot be along", op("create_structural_member", start=[0, 0, 0], end=[1, 0, 0], axis=[2, 0, 0])),
                            ("would not be joined", op("create_structural_member", start=[0, 0, 0], end=[1, 0, 0], start_release=["x", "y", "z"])),
                            ("a node there already", op("create_structural_connection", at=[0, 0, 0])),
                            ("named 'Frame' already", op("create_structural_model", name="Frame")),
                            ("needs groups", op("create_load_group", name="C", type="LOAD_COMBINATION")),
                            ("holds LOAD_GROUP", op("create_load_group", name="C", groups=[{"id": "Snow"}])),
                            ("self_weight is for", op("create_load_group", name="C", type="LOAD_GROUP", self_weight=[0, 0, -1]))):
            refused(self, model, words, step)
        ids = {n: r["id"] for v in facts(model).values() for n, r in v.items()}
        for words, step in (("the load is zero", dict(on="Beam", group="Snow", force=[0, 0, 0])), ("not in the combination", dict(on="Beam", group="ULS", force=[0, 0, 1])),
                            ("0 to the member's length", dict(on="Beam", group="Snow", force=[0, 0, 1], distance=9)), ("has no moment", dict(on="Slab", group="Snow", moment=[1, 0, 0])),
                            ("global axes", dict(on="Beam", group="Snow", force=[0, 0, 1], projected=True, coordinates="local")), ("end_force", dict(on="Slab", group="Snow", force=[0, 0, 1], end_force=[0, 0, 2]))):
            refused(self, model, words, op("create_structural_load", **dict(step, on=ids[step["on"]])))
        refused(self, model, "thickness is not for", op("edit_structural_item", id=ids["Beam"], thickness=0.2))
        refused(self, model, "give what to change", op("edit_structural_item", id=ids["Beam"]))
        old = house("IFC2X3")
        run(old, *frame(True))
        beam = facts(old)["members"]["Beam"]["id"]
        refused(self, old, "IFC4 and later alone", op("create_structural_load", on=beam, group="Snow", force=[0, 0, -1], end_force=[0, 0, -2]))
        refused(self, old, "has no factor", op("create_load_group", name="C", type="LOAD_COMBINATION", groups=[{"id": "Snow", "factor": 1.5}]))
        refused(self, old, "no self weight", op("create_load_group", name="C", self_weight=[0, 0, -1]))

    def test_in_the_building_s_own_place(self):
        """The model stands where the building it serves does."""
        import ifcopenshell.util.placement as up
        model = house("IFC4X3_ADD2")
        building = model.by_type("IfcBuilding")[0]
        building.ObjectPlacement = core._ChangeSet(model).placement(None, 40.0, 10.0, 0.0, 0.0, 1.0)
        run(model, op("create_structural_model", name="Frame", building="Building"), op("create_structural_member", start=[0, 0, 3], end=[6, 0, 3]))
        [member] = model.by_type("IfcStructuralMember")
        self.assertEqual(member.ObjectPlacement, model.by_type("IfcStructuralAnalysisModel")[0].SharedPlacement)
        self.assertTrue((abs((getattr(up, "get_local_placement", None) or up.get_placement)(member.ObjectPlacement) - (getattr(up, "get_local_placement", None) or up.get_placement)(building.ObjectPlacement)) < 1e-9).all())
        [facts_] = facts(model)["models"].values()
        self.assertEqual(facts_["building"], building.GlobalId)
        self.assertEqual(rule_errors(model), [])


class ResourceTest(unittest.TestCase):
    PLAN = [op("create_wall", storey="Plan 1", start=[0, 0], end=[6, 0], thickness=0.2, height=3), op("create_work_schedule", name="Main", identification="M"),
            op("create_task", name="Frame", identification="1"), op("create_task", name="Walls", identification="2"), op("assign_phase", ids=["new-1"], phase="Walls")]

    def test_in_every_schema(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                old, model = schema == "IFC2X3", house(schema)
                steps = [] if old else [op("set_units", currency="SEK")]
                more = {} if old else {"work": 37.5, "usage": 3, "predefined_type": "CARPENTRY", "costs": [{"amount": 520, "category": "Labour", "unit_basis": {"value": 1, "unit": "h"}}]}
                run(model, *self.PLAN[:4 if old else 5], *steps, op("create_resource", name="Crew", kind="crew", identification="R1", tasks=["Frame", "Walls"]),
                    op("create_resource", name="Carpenters", kind="crew" if old else "labor", parent="Crew", tasks=["Walls"], quantity={"value": 8, "unit": "h"}, **more),
                    op("create_resource", name="Studs", kind="material", quantity={"value": 2.5, "unit": "m3"}),
                    *([] if old else [op("assign_phase", ids=["new-1"], phase="Frame")]))
                self.assertEqual(rule_errors(model), [])
                got = by_name(core._ChangeSet(model).resource_facts())
                self.assertEqual({n: r["kind"] for n, r in got.items()}, {"Crew": "crew", "Carpenters": "crew" if old else "labor", "Studs": "material"})
                self.assertEqual((got["Carpenters"]["parent"], len(got["Crew"]["tasks"])), (got["Crew"]["id"], 2))
                self.assertEqual((got["Carpenters"]["quantity"], got["Studs"]["quantity"]), ({"value": 8, "unit": "h"}, {"value": 2.5, "unit": "m3"}))
                if not old:
                    self.assertEqual((got["Carpenters"]["work"], got["Carpenters"]["usage"], got["Carpenters"]["costs"]), (37.5, 3, more["costs"]))
                    self.assertEqual(model.by_type("IfcResourceTime")[0].ScheduleWork, "PT37H30M")
                    self.assertTrue(next(r for r in model.by_type("IfcCrewResource")).HasContext, "declared to the project")
                self.assertFalse([r for r in model.by_type("IfcRelAssignsToProcess") if len({o.is_a("IfcResource") for o in r.RelatedObjects}) > 1], "elements and resources apart")
                run(model, op("assign_resource", resource="Crew", tasks=["Frame"], remove=True), op("edit_resource", resource="Carpenters", description="Own staff", quantity={"value": 1, "unit": "d"}))
                got = by_name(core._ChangeSet(model).resource_facts())
                self.assertEqual((len(got["Crew"]["tasks"]), got["Carpenters"]["description"], got["Carpenters"]["quantity"]["value"]), (1, "Own staff", 1 if old else 24))
                refused(self, model, "is not assigned", op("assign_resource", resource="Crew", tasks=["Frame"], remove=True))
                kept = loose(model)
                run(model, op("delete_elements", ids=[got["Crew"]["id"]], confirm=True))
                self.assertEqual([r["name"] for r in core._ChangeSet(model).resource_facts()], ["Studs"], "with those nested in it")
                self.assertEqual(rule_errors(model), [])
                self.assertEqual(loose(model), kept)
                phases = core._ChangeSet(model).schedule_facts()["tasks"]
                self.assertEqual([len(t["elements"]) for t in phases], [0, 0] if old else [1, 1], "the tasks keep what they build")

    def test_a_task_that_goes_leaves_its_resources(self):
        model = house("IFC4")
        run(model, *self.PLAN, op("create_resource", name="Crane", kind="equipment", tasks=["Walls"], work=8))
        run(model, op("edit_resource", resource="Crane", work=0), op("remove_phase", id=model.by_type("IfcTask")[1].GlobalId, confirm=True))
        [crane] = core._ChangeSet(model).resource_facts()
        self.assertEqual((crane["tasks"], crane["work"]), ([], None))
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        refused(self, model, "kind must be one of", op("create_resource", name="X", kind="person"))
        refused(self, model, "no currency", op("create_resource", name="X", kind="labor", costs=[{"amount": 5, "category": None, "unit_basis": None}]))
        refused(self, model, "must be one of", op("create_resource", name="X", kind="labor", predefined_type="LIFTING"))
        refused(self, house("IFC2X3"), "IFC2X3 nests", op("create_resource", name="A", kind="crew"), op("create_resource", name="B", kind="labor", parent="A"))
        refused(self, house("IFC2X3"), "came with IFC4", op("create_resource", name="X", kind="labor", work=8))

    def test_hours(self):
        hours = core._ChangeSet
        for h, text in ((37.5, "PT37H30M"), (240, "PT240H"), (0.01, "PT36S")):
            self.assertEqual(hours.hours_text(h), text)
            self.assertTrue(math.isclose(hours.hours_of(text), h))
        self.assertEqual(hours.hours_of("P1DT2H"), 26)
        self.assertIsNone(hours.hours_of("P1M"))
        self.assertIsNone(hours.hours_of(None))


class ObjectiveTest(unittest.TestCase):
    WALLS = [op("create_wall", storey="Plan 1", start=[0, y], end=[6, y], thickness=0.2, height=3) for y in (0, 5)]

    def test_in_every_schema(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                old, model = schema == "IFC2X3", house(schema)
                metrics = [{"name": "Area", "benchmark": "GREATERTHANOREQUALTO", "value": 12.5, "unit": "m2", "source": "Brief", "property": None},
                           {"name": "Rating", "benchmark": "EQUALTO", "value": "EI 60", "unit": None, "source": None, "property": {"set": "Pset_WallCommon", "name": "FireRating"}},
                           {"name": "Doors", "benchmark": "LESSTHAN", "value": 3, "unit": "pcs", "source": None, "property": None},
                           {"name": "External", "benchmark": "EQUALTO", "value": True, "unit": None, "source": None, "property": None}][:1 if old else 4]
                cs = run(model, *self.WALLS, op("create_objective", name="Rooms", source="The brief", grade="HARD", qualifier="REQUIREMENT", metrics=metrics, ids=["new-1"], **({} if old else {"aggregator": "LOGICALAND"})),
                         op("create_objective", name="Whole", description="For all"))
                self.assertEqual(rule_errors(model), [])
                self.assertEqual(loose(model), [])
                got = by_name(core._ChangeSet(model).objective_facts())
                one, two = (cs.refs[r].GlobalId for r in ("new-1", "new-2"))
                self.assertEqual((got["Rooms"]["metrics"], got["Rooms"]["objects"], got["Whole"]["objects"]), (metrics, [one], []))
                self.assertEqual(model.by_type("IfcObjective")[0].id(), got["Rooms"]["id"])
                run(model, op("assign_objective", objective="Rooms", ids=[two]), op("assign_objective", objective="Whole", ids=[two]),
                    op("edit_objective", objective="Rooms", name="Rooms A", grade="SOFT", source="", metrics=[dict(metrics[0], value=14)]))
                got = by_name(core._ChangeSet(model).objective_facts())
                self.assertEqual((got["Rooms A"]["objects"], got["Rooms A"]["grade"], got["Rooms A"]["source"], [m["value"] for m in got["Rooms A"]["metrics"]]), ([one, two], "SOFT", None, [14]))
                self.assertEqual(got["Whole"]["objects"], [two])
                self.assertEqual(loose(model), [])
                cs = run(model, op("delete_elements", ids=[one, two], confirm=True))
                self.assertTrue([n for n in cs.notes if "kept on the project" in n], cs.notes)
                self.assertEqual((rule_errors(model), loose(model)), ([], []))
                run(model, op("remove_objective", objective="Rooms A", confirm=True), op("remove_objective", objective="whole", confirm=True))
                self.assertEqual([*model.by_type("IfcConstraint"), *model.by_type("IfcRelAssociatesConstraint"), *loose(model)], [])

    def test_what_for_by_whom_and_from_which_standard(self):
        """P-2685: the intent on every relationship, the organisation that sets it, and the standard as a document that objectives share."""
        standard = {"identification": "STD 1", "name": "A standard", "edition": "2.1", "location": "https://example.org/std", "status": "DRAFT"}
        for schema in SCHEMAS:
            with self.subTest(schema):
                old, model = schema == "IFC2X3", house(schema)
                read = lambda: by_name(core._ChangeSet(model).objective_facts())  # noqa: E731
                more = {"intent": "Quantities", "creating_actor": "Example Estates", "standard": standard}
                cs = run(model, *self.WALLS, op("create_objective", name="A", ids=["new-1"], **more), op("create_objective", name="B", **dict(more, standard=dict(standard, name="Other"))))
                one, two = (cs.refs[r].GlobalId for r in ("new-1", "new-2"))
                self.assertEqual([n for n in cs.notes if "IFC2X3 has no relationship" in n or "with another name, which is kept" in n] != [], True, cs.notes)
                self.assertEqual({k: read()["A"][k] for k in more}, dict(more, standard=None if old else standard))
                self.assertEqual((len(model.by_type("IfcDocumentInformation")), len(model.by_type("IfcDocumentReference")), len([x for x in model.by_type("IfcOrganization") if x.Name == "Example Estates"])), (0, 0, 1) if old else (1, 1, 1))
                self.assertEqual((rule_errors(model), loose(model)), ([], []))
                run(model, op("assign_objective", objective="A", ids=[two]), op("edit_objective", objective="A", name="A2"))
                self.assertEqual({r.Intent for r in model.by_type("IfcRelAssociatesConstraint")}, {"Quantities"})
                run(model, op("assign_objective", objective="A2", ids=[one, two], remove=True))
                self.assertEqual((read()["A2"]["intent"], read()["A2"]["objects"]), ("Quantities", []))
                run(model, op("edit_objective", objective="B", standard=dict(standard, edition="3", status="FINAL")))
                run(model, op("edit_objective", objective="B", standard=dict(standard, edition="3", status="REVISION")))
                if not old:
                    self.assertEqual([(x.Revision, x.Status) for x in model.by_type("IfcDocumentInformation")], [("2.1", "DRAFT"), ("3", "REVISION")])
                run(model, op("edit_objective", objective="A2", intent="", creating_actor="", standard={}))
                self.assertEqual({k: read()["A2"][k] for k in more}, dict.fromkeys(more))
                self.assertEqual(read()["B"]["creating_actor"], "Example Estates")
                self.assertEqual((rule_errors(model), loose(model)), ([], []))
                run(model, op("remove_objective", objective="A2", confirm=True), op("remove_objective", objective="B", confirm=True))
                self.assertEqual([x for c in ("IfcConstraint", "IfcDocumentInformation", "IfcDocumentReference") for x in model.by_type(c)] + [x for x in model.by_type("IfcOrganization") if x.Name == "Example Estates"] + loose(model), [])

    def test_a_document_of_others_and_a_person(self):
        """A document the project has stays when the objective leaves it, and a person's name is never told."""
        model = house("IFC4")
        run(model, op("create_objective", name="A", standard={"name": "Brief"}))
        import ifcopenshell.guid
        doc = model.by_type("IfcDocumentInformation")[0]
        self.assertEqual((doc.Identification, doc.Name), ("Brief", "Brief"))
        model.create_entity("IfcRelAssociatesDocument", GlobalId=ifcopenshell.guid.new(), RelatedObjects=model.by_type("IfcProject"), RelatingDocument=doc)
        run(model, op("edit_objective", objective="A", standard={}))
        self.assertEqual(list(model.by_type("IfcDocumentInformation")), [doc])
        person = model.create_entity("IfcPerson", FamilyName="Made Up")
        o = model.by_type("IfcObjective")[0]
        for actor, want in ((person, None), (model.create_entity("IfcPersonAndOrganization", person, model.create_entity("IfcOrganization", Name="Example")), "Example")):
            o.CreatingActor = actor
            self.assertEqual(core._ChangeSet(model).objective_facts()[0]["creating_actor"], want)
        for words, more in (("never a person", {"creating_actor": "a@example.org"}), ("an identification or a name", {"standard": {"edition": "2"}}), ("status must be", {"standard": {"name": "X", "status": "OLD"}}),
                            ("address", {"standard": {"name": "X", "location": "on the shelf"}})):
            refused(self, model, words, op("create_objective", name="X", **more))

    def test_refusals(self):
        model = house("IFC4")
        run(model, *self.WALLS, op("create_objective", name="Rooms"))
        walls = [w.GlobalId for w in model.by_type("IfcWall")]
        for words, step in (("already: change it", op("create_objective", name="rooms")), ("benchmark must be", op("create_objective", name="X", metrics=[{"name": "A", "benchmark": "ABOVE"}])),
                            ("unit is the unit of a number", op("create_objective", name="X", metrics=[{"name": "A", "benchmark": "EQUALTO", "value": "a", "unit": "m"}])),
                            ("no objective named", op("edit_objective", objective="Y", grade="HARD")), ("give what to change", op("edit_objective", objective="Rooms")),
                            ("does not hold for", op("assign_objective", objective="Rooms", ids=walls, remove=True)), ("confirm", op("remove_objective", objective="Rooms"))):
            refused(self, model, words, step)
        refused(self, house("IFC2X3"), "holds one metric", op("create_objective", name="X", metrics=[{"name": n, "benchmark": "EQUALTO", "value": 1, "unit": "m"} for n in "ab"]))


class JudgementTest(unittest.TestCase):
    """P-2688: a person's judgement of each aspect of a requirement for each object, as an approval tied to the objective or its metric."""
    ASPECTS = [{"name": n, "benchmark": "EQUALTO", "value": v} for n, v in (("Shape", "As built"), ("Parts", "Frame and leaf"))]

    @staticmethod
    def judge(key, ids, status="Approved", **more):
        return op("set_approval", **dict({"name": "Judged", "identifier": key, "status": status, "level": None, "description": "Seen on site", "date": "2026-12-25", "ids": ids}, **more))

    def model(self, schema="IFC4X3_ADD2"):
        model = house(schema)
        run(model, *ObjectiveTest.WALLS, op("create_objective", name="Walls", qualifier="REQUIREMENT", metrics=self.ASPECTS))
        return model, [w.GlobalId for w in model.by_type("IfcWall")]

    def read(self, model, **more):
        return {r["identifier"]: r for r in core._ChangeSet(model).approval_facts(**more)}

    def clean(self, model):
        self.assertEqual((rule_errors(model), loose(model)), ([], []))

    def test_each_aspect_by_itself(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, (one, two) = self.model(schema)
                run(model, self.judge("1/shape", [one], objective="Walls", metric="Shape"), self.judge("1/parts", [one], "Not approved", objective="Walls", metric="Parts"),
                    self.judge("2", [two], objective="Walls", given_by_person={"family_name": "Made Up"}))
                self.clean(model)
                got, o = self.read(model), model.by_type("IfcObjective")[0]
                ids = {m.Name: m.id() for m in o.BenchmarkValues}
                self.assertEqual(got["1/parts"], {"id": got["1/parts"]["id"], "name": "Judged", "identifier": "1/parts", "status": "Not approved", "level": None, "description": "Seen on site",
                                                  "date": "2026-12-25", "person": False, "requested_by": None, "given_by": None, "objects": [one],
                                                  "requirements": [{"objective": "Walls", "objective_id": o.id(), "metric": "Parts", "metric_id": ids["Parts"]}]})
                self.assertEqual((got["2"]["requirements"], got["2"]["person"]), ([{"objective": "Walls", "objective_id": o.id(), "metric": None, "metric_id": None}], True))
                self.assertNotIn("Made Up", str(got))
                self.assertEqual(self.read(model, people=True)["2"]["given_by_person"], {"given_name": None, "family_name": "Made Up"})
                run(model, self.judge("1/shape", [one], "Not applicable"), self.judge("1/parts", [one], objective="Walls", metric=ids["Shape"]), self.judge("2", [two], objective=""))
                got = self.read(model)
                self.assertEqual((got["1/shape"]["status"], [got[k]["requirements"][0]["metric"] for k in ("1/shape", "1/parts")], got["2"]["requirements"]), ("Not applicable", ["Shape", "Shape"], []))
                self.assertEqual(len(model.by_type("IfcResourceApprovalRelationship")), 2)
                self.clean(model)
                run(model, *(self.judge(k, [w], remove=True) for k, w in (("1/shape", one), ("1/parts", one), ("2", two))))
                self.assertEqual([*model.by_type("IfcApproval"), *model.by_type("IfcResourceApprovalRelationship"), *model.by_type("IfcRelAssociatesApproval")], [])
                self.clean(model)

    def test_the_requirement_changed_and_removed(self):
        model, (one, _) = self.model()
        run(model, *(self.judge(n, [one], objective="Walls", metric=n) for n in ("Shape", "Parts")))
        cs = run(model, op("edit_objective", objective="Walls", metrics=self.ASPECTS))
        self.assertEqual([n for n in cs.notes if "approv" in n], [], "the same as before")
        cs = run(model, op("edit_objective", objective="Walls", metrics=[dict(self.ASPECTS[0], value="Exact")]))
        self.assertEqual([n for n in cs.notes if "approv" in n], ["the metric 'Shape' of the objective 'Walls' is changed after it was approved or not; approvals to look at again: 1",
                                                                  "the objective 'Walls' has no metric 'Parts' any more, so its approvals are tied to no requirement now: 1"])
        self.assertEqual([len(r["requirements"]) for r in self.read(model).values()], [1, 0])
        self.assertEqual(len(model.by_type("IfcMetric")), 1)
        self.clean(model)
        cs = run(model, op("remove_objective", objective="Walls", confirm=True))
        self.assertTrue([n for n in cs.notes if "stay with their objects" in n], cs.notes)
        self.assertEqual((len(model.by_type("IfcConstraint")), len(model.by_type("IfcResourceApprovalRelationship")), [r["objects"] for r in self.read(model).values()]), (0, 0, [[one]] * 2))
        self.clean(model)

    def test_a_judged_object_deleted(self):
        """What approves nothing any more goes with the last of its objects, with the person named only there."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                old = schema == "IFC2X3"
                model = house(schema)
                run(model, *ObjectiveTest.WALLS, op("create_objective", name="Walls"))
                one, two = (w.GlobalId for w in model.by_type("IfcWall"))
                people = len(model.by_type("IfcPerson"))
                run(model, self.judge("1", [one], given_by_person={"family_name": "Made Up"}, **({} if old else {"objective": "Walls"})), self.judge("2", [one, two]))
                run(model, op("delete_elements", ids=[one], confirm=True))
                self.assertEqual({k: r["objects"] for k, r in self.read(model).items()}, {"2": [two]})
                self.assertEqual((len(model.by_type("IfcPerson")), len([] if old else model.by_type("IfcResourceApprovalRelationship"))), (people, 0))
                self.clean(model)

    def test_refusals(self):
        model, (one, _) = self.model()
        run(model, op("create_objective", name="Twice", metrics=[self.ASPECTS[0]] * 2))
        ids = [m.id() for m in next(o for o in model.by_type("IfcObjective") if o.Name == "Twice").BenchmarkValues]
        for words, more in (("no metric 'Colour'", {"objective": "Walls", "metric": "Colour"}), ("give the objective too", {"metric": "Shape"}), ("no objective named", {"objective": "Doors"}),
                            ("by its id (%d, %d)" % tuple(ids), {"objective": "Twice", "metric": "Shape"}), ("at most 200", {"identifier": "k" * 201})):
            refused(self, model, words, self.judge("1", [one], **more))
        self.assertFalse(model.by_type("IfcApproval"))
        old = house("IFC2X3")
        run(old, *ObjectiveTest.WALLS, op("create_objective", name="Walls"))
        refused(self, old, "cannot tie an approval", self.judge("1", [old.by_type("IfcWall")[0].GlobalId], objective="Walls"))
        run(old, self.judge("1", [old.by_type("IfcWall")[0].GlobalId]))
        self.assertEqual({k: self.read(old)["1"][k] for k in ("status", "date", "requirements")}, {"status": "Approved", "date": "2026-12-25", "requirements": []})
