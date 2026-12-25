# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is asked for and what is ordered for it: create_action_request, create_project_order and create_task's procedures (P-2549), in the three schemas.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_requests
"""
import unittest

from test_core import rule_errors
from test_planning import HAS_IFCOPENSHELL, SCHEMAS, Case, core

WALL = {"tool": "create_wall", "storey": "Plan 1", "name": "Wall", "start": [0, 0], "end": [4, 0], "height": 2.5, "thickness": 0.2}
PLAN = {"tool": "create_work_schedule", "name": "Upkeep", "identification": "MAINTENANCE", "predefined_type": "PLANNED"}


def request(**more):
    return {"tool": "create_action_request", "name": "Dripping tap", "identification": "F1", **more}


def order(**more):
    return {"tool": "create_project_order", "name": "Mend the tap", "identification": "A1", **more}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class RequestTest(Case):
    def controlled(self, control):
        return [o for r in control.Controls for o in r.RelatedObjects]

    def test_from_the_report_to_the_work_done(self):
        """A fault in a room, the order that answers it and the task with its points, each related as IFC has it."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [WALL, PLAN])
                storey, wall = model.by_type("IfcBuildingStorey")[0], model.by_type("IfcWall")[0]
                cs.apply([request(description="The kitchen", long_description="It drips\nwhen it is shut.", predefined_type="phone", status="Reported", ids=[storey.GlobalId, wall.GlobalId]),
                          {"tool": "create_task", "schedule": "Upkeep", "name": "Mend the tap", "predefined_type": "MAINTENANCE", "procedures": ["Shut the water off", "Try the tap"]},
                          order(predefined_type="MAINTENANCEWORKORDER", status="Ordered", long_description="Change the washer.", ids=[wall.GlobalId], requests=["new-3"], tasks=["new-4"])])
                [r], [o] = model.by_type("IfcActionRequest"), model.by_type("IfcProjectOrder")
                [task] = model.by_type("IfcTask")
                self.assertEqual((r.Identification, r.Description, r.LongDescription, r.PredefinedType, r.Status), ("F1", "The kitchen", "It drips\nwhen it is shut.", "PHONE", "Reported"))
                self.assertEqual((o.Identification, o.LongDescription, o.PredefinedType, o.Status), ("A1", "Change the washer.", "MAINTENANCEWORKORDER", "Ordered"))
                self.assertEqual([self.controlled(r), self.controlled(o)], [[storey, wall, o], [wall, task]])
                self.assertEqual({r, o} - {x for d in model.by_type("IfcRelDeclares") for x in d.RelatedDefinitions}, set(), "both are the project's")
                self.assertEqual([p.Name for p in cs.nested_under(task, "IfcProcedure")], ["Shut the water off", "Try the tap"])
                self.assertEqual(cs.schedule_of(task).Name, "Upkeep", "the order does not take the task from its schedule")
                self.assertEqual([len(model.by_type(c)) for c in ("IfcActor", "IfcPropertySet")], [len(model.by_type("IfcActor")), 0], "no set of its own")
                self.assertEqual([t["name"] for t in cs.schedule_facts()["tasks"]], ["Mend the tap"])
                self.assertEqual(rule_errors(model), [])
                # What comes after uses the operations there are.
                cs.apply([{"tool": "set_entity_attributes", "id": o.GlobalId, "attributes": {"Status": "Completed"}}, {"tool": "assign_actor", "ids": [o.GlobalId], "organization": "Example Ltd", "role": "CONTRACTOR"},
                          {"tool": "set_properties", "ids": [o.GlobalId], "pset": "Pset_ProjectOrderMaintenanceWorkOrder", "properties": {"FaultPriorityType": "HIGH"}}])
                self.assertEqual(o.Status, "Completed")
                self.assertEqual([p.Name for p in model.by_type("IfcPropertySet")], ["Pset_ProjectOrderMaintenanceWorkOrder"])
                self.assertEqual(rule_errors(model), [])

    def test_what_follows_and_what_stays(self):
        """A copy of an element is not reported with it; a task goes with its points; a request goes and leaves what it was about."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [WALL, PLAN, request(ids=["new-1"]), {"tool": "create_task", "schedule": "Upkeep", "name": "Mend", "procedures": ["One", "Two"]},
                                                order(ids=["new-1"], requests=["new-3"], tasks=["new-4"])])
                [r], [o] = model.by_type("IfcActionRequest"), model.by_type("IfcProjectOrder")
                wall, task = cs.refs["new-1"], cs.refs["new-4"]
                cs.apply([{"tool": "copy_elements", "ids": [wall.GlobalId], "dx": 0, "dy": 3}, {"tool": "copy_work_schedule", "schedule": "Upkeep", "name": "Baseline"}])
                self.assertEqual([self.controlled(r), self.controlled(o)], [[wall, o], [wall, task]])
                self.assertEqual([[p.Name for p in cs.nested_under(t, "IfcProcedure")] for t in model.by_type("IfcTask")], [["One", "Two"]] * 2)
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "remove_phase", "id": task.GlobalId, "confirm": True}])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcTask", "IfcProcedure")], [1, 2], "the points go with their task")
                self.assertEqual(self.controlled(o), [wall])
                cs.apply([{"tool": "delete_elements", "ids": [r.GlobalId], "confirm": True}])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcActionRequest", "IfcProjectOrder", "IfcWall")], [0, 1, 2])
                cs.apply([{"tool": "delete_elements", "ids": [wall.GlobalId], "confirm": True}])
                self.assertEqual((len(model.by_type("IfcProjectOrder")), [x for x in model.by_type("IfcRelAssignsToControl") if not x.RelatedObjects]), (1, []))
                self.assertEqual(rule_errors(model), [])

    def test_a_divided_element(self):
        """Each piece of a divided element is what the request and the order were about, and a copy still is not, in the three schemas."""
        corners = [[0, 10], [8, 10], [8, 14], [0, 14]]
        room = [dict(WALL, start=a, end=b) for a, b in zip(corners, corners[1:] + corners[:1])] + [{"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.4}]
        line = {"tool": "create_alignment", "name": "Line", "start": [0, 30], "direction": 0, "start_height": 0, "horizontal": [{"type": "line", "length": 90}],
                "vertical": [{"type": "gradient", "length": 90, "start_gradient": 0}]}
        curtain = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCurtainWall", "curtain": {"start": [0, 40], "end": [4, 40], "height": 3, "base": 0, "bays": 2, "rows": 1}}
        for schema in SCHEMAS:
            pipe = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowSegment" if schema == "IFC2X3" else "IfcPipeSegment", "shape": {"profile": "circle", "radius": 0.05, "path": [[0, 20, 1], [6, 20, 1]]}}
            cases = [([WALL], "IfcWall", lambda i: [{"tool": "split_wall", "id": i, "at": 2}]),
                     ([{"tool": "create_slab", "storey": "Plan 1", "outline": corners, "thickness": 0.2}], "IfcSlab", lambda i: [{"tool": "split_slab", "id": i, "line": [[4, 9], [4, 15]]}]),
                     ([pipe], pipe["ifc_class"], lambda i: [{"tool": "split_segment", "id": i, "at": 2}]),
                     (room, "IfcSpace", lambda i: [dict(WALL, start=[4, 10], end=[4, 14]), {"tool": "split_space", "id": i, "rooms": None}]),
                     ([curtain], "IfcPlate", lambda i: [{"tool": "edit_curtain_wall", "id": model.by_type("IfcCurtainWall")[0].GlobalId, "lines": [{"direction": "vertical", "at": 1.0}]}])]
            if schema.startswith("IFC4X3"):
                kerb = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcKerb", "shape": {"profile": "rectangle", "x": 0.2, "y": 0.4, "alignment": {"id": "Line"}}}
                cases.append(([line, kerb], "IfcKerb", lambda i: [{"tool": "split_along", "id": i, "at": [30, 60]}]))
            for steps, cls, divide in cases:
                with self.subTest(schema=schema, cls=cls):
                    model, cs = self.start(schema, steps)
                    e = model.by_type(cls)[0]
                    cs.apply([request(ids=[e.GlobalId])])
                    [r] = model.by_type("IfcActionRequest")
                    cs.apply([order(ids=[e.GlobalId], requests=[r.GlobalId])])
                    [o] = model.by_type("IfcProjectOrder")
                    before = {x.id() for x in model.by_type(cls)}
                    cs.apply(divide(e.GlobalId))
                    pieces = {e.id()} | {x.id() for x in model.by_type(cls)} - before
                    self.assertGreater(len(pieces), 1)
                    self.assertEqual({x.id() for x in self.controlled(r)}, pieces | {o.id()})
                    self.assertEqual({x.id() for x in self.controlled(o)}, pieces)
                    self.assertEqual(rule_errors(model), [])
                    if cls in ("IfcWall", "IfcSlab"):
                        cs.apply([{"tool": "copy_elements", "ids": [e.GlobalId], "dx": 0, "dy": 50}])
                        self.assertEqual({x.id() for x in self.controlled(o)}, pieces, "a copy is not reported")

    CORNERS = [[0, 10], [8, 10], [8, 14], [0, 14]]
    ROOM = [dict(WALL, start=a, end=b) for a, b in zip(CORNERS, CORNERS[1:] + CORNERS[:1])] + [{"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.4}]
    PART_ROOM = dict(WALL, start=[3, 10], end=[3, 14])

    def test_what_a_divided_room_is_under(self):
        """Both rooms are under what the room that was divided was under, in the three schemas, and the new one gets no properties of the old (1.132.0)."""
        import ifcopenshell.guid
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, self.ROOM)
                space, old = model.by_type("IfcSpace")[0], schema == "IFC2X3"
                history = {"OwnerHistory": model.by_type("IfcOwnerHistory")[0]} if old else {}

                def root(cls, **more):
                    return model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), **history, **more)
                rels = []
                for rel, key, cls, more in (("IfcRelAssignsToControl", "RelatingControl", "IfcCostItem", {}), ("IfcRelAssignsToControl", "RelatingControl", "IfcPermit", {"PermitID": "1"} if old else {}),
                                            ("IfcRelAssignsToControl", "RelatingControl", "IfcPerformanceHistory", {"LifeCyclePhase": "Use"}),
                                            ("IfcRelAssignsToProcess", "RelatingProcess", "IfcTask", {"IsMilestone": False, **({"TaskId": "1"} if old else {})}), ("IfcRelAssignsToGroup", "RelatingGroup", "IfcGroup", {}),
                                            ("IfcRelAssignsToGroup", "RelatingGroup", "IfcZone", {}), ("IfcRelAssignsToGroup", "RelatingGroup", "IfcSystem", {}),
                                            ("IfcRelAssignsToActor", "RelatingActor", "IfcActor", {"TheActor": model.create_entity("IfcOrganization", Name="Example Ltd")})):
                    rels.append(root(rel, RelatedObjects=[space], **{key: root(cls, Name=cls, **more)}))
                rels.append(root("IfcRelAssociatesClassification", RelatedObjects=[space], RelatingClassification=model.create_entity("IfcClassificationReference", Name="Office")))
                rels.append(root("IfcRelAssociatesDocument", RelatedObjects=[space], RelatingDocument=model.create_entity("IfcDocumentReference", Name="Room form")))
                rels.append(root("IfcRelAssociatesConstraint", RelatedObjects=[space], RelatingConstraint=model.create_entity("IfcObjective", Name="Sound", ConstraintGrade="HARD", ObjectiveQualifier="REQUIREMENT"),
                                 **({"Intent": "Requirement"} if old else {})))
                services = root("IfcRelServicesBuildings", RelatingSystem=model.by_type("IfcSystem")[-1], RelatedBuildings=[space])
                cs.apply([{"tool": "set_properties", "ids": [space.GlobalId], "pset": "Pset_SpaceCommon", "properties": {"Reference": "R1"}}])
                cs.apply([self.PART_ROOM, {"tool": "split_space", "id": space.GlobalId, "rooms": None}])
                [new] = [s for s in model.by_type("IfcSpace") if s != space]
                for r in rels:
                    self.assertEqual(list(r.RelatedObjects), [space, new], r.is_a())
                self.assertEqual(list(services.RelatedBuildings), [space, new])
                self.assertNotIn("Reference", str([p.Name for r in new.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcPropertySet") for p in r.RelatingPropertyDefinition.HasProperties]))
                self.assertEqual(rule_errors(model), [])

    def test_the_costs_of_a_divided_element(self):
        """A cost item that follows a quantity follows it on every piece, so that its sum stays; one that would be counted twice stays with the first (1.132.0)."""
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": self.CORNERS, "thickness": 0.2}
        cases = ((([WALL], "IfcWall", "GrossSideArea", 10.0), lambda i: [{"tool": "split_wall", "id": i, "at": 1}]), (([WALL], "IfcWall", "Height", 2.5), lambda i: [{"tool": "split_wall", "id": i, "at": 1}]),
                 (([slab], "IfcSlab", "GrossArea", 32.0), lambda i: [{"tool": "split_slab", "id": i, "line": [[3, 9], [3, 15]]}]),
                 ((self.ROOM, "IfcSpace", "NetFloorArea", None), lambda i: [self.PART_ROOM, {"tool": "split_space", "id": i, "rooms": None}]),
                 ((self.ROOM, "IfcSpace", "Height", 2.4), lambda i: [self.PART_ROOM, {"tool": "split_space", "id": i, "rooms": None}]))
        for schema in ("IFC4", "IFC4X3_ADD2"):
            for (steps, cls, name, whole), divide in cases:
                with self.subTest(schema=schema, cls=cls, name=name):
                    model, cs = self.start(schema, steps)
                    e = model.by_type(cls)[0]
                    cs.apply([{"tool": "create_cost_schedule", "name": "Estimate"}, {"tool": "create_cost_item", "schedule": "Estimate", "name": "Item"}, {"tool": "assign_cost", "item": "Item", "ids": [e.GlobalId], "quantity_name": name}])
                    cs.finish()
                    [item] = model.by_type("IfcCostItem")
                    was = sum(q[3] for q in item.CostQuantities)
                    if whole:
                        self.assertAlmostEqual(was, whole, 6)
                    before, cs = {x.id() for x in model.by_type(cls)}, core.ChangeSet(model)
                    cs.apply(divide(e.GlobalId))
                    cs.finish()
                    [piece] = [x for x in model.by_type(cls) if x.id() not in before]
                    said = [n for n in cs.notes if "twice" in n]
                    if name == "Height":
                        self.assertEqual((sum(q[3] for q in item.CostQuantities), self.controlled(item), len(said)), (was, [e], 1))
                    else:
                        self.assertEqual((len(item.CostQuantities), self.controlled(item), said), (2, [e, piece], []))
                        self.assertAlmostEqual(sum(q[3] for q in item.CostQuantities), was - (0.76 if cls == "IfcSpace" else 0), 6)
                    self.assertEqual(rule_errors(model), [])

    def test_ifc2x3(self):
        """IFC2X3 has a request and an order with an identification of their own, and says what it lacks."""
        model, cs = self.start("IFC2X3", [WALL, dict(PLAN), request(ids=["new-1"]), {"tool": "create_task", "name": "Mend", "identification": "1"},
                                          order(status="Ordered", ids=["new-1"], requests=["new-3"], tasks=["new-4"])])
        [r], [o] = model.by_type("IfcActionRequest"), model.by_type("IfcProjectOrder")
        self.assertEqual((r.RequestID, o.ID, o.PredefinedType, o.Status), ("F1", "A1", "NOTDEFINED", "Ordered"))
        self.assertEqual([self.controlled(r), self.controlled(o)], [[cs.refs["new-1"], o], [cs.refs["new-1"], cs.refs["new-4"]]])
        self.assertEqual(rule_errors(model), [])
        for op, words in ((request(), "no other has"), ({"tool": "create_action_request", "name": "A"}, "requires an identification of every request"),
                          (request(identification="F2", status="Reported"), "has no status"), (request(identification="F2", predefined_type="PHONE", long_description="x"), "no predefined_type and no long_description"),
                          (order(), "no other has"), (order(identification="A2", long_description="x"), "has no long_description"),
                          ({"tool": "create_task", "name": "B", "identification": "2", "procedures": ["One"]}, "IFC4 and later")):
            self.refused(cs, op, words)

    def test_refused(self):
        """What a step names must be there and be of its kind, and a step refused writes nothing."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, [WALL, request()])
                before = model.to_string()
                project = model.by_type("IfcProject")[0].GlobalId
                for op, words in ((request(name=" ", identification="F2"), "name is the request's name"), (request(identification="F2", ids=[project]), "a request is about elements"),
                                  (order(ids=["new-2"]), "an order is about elements"), (order(requests=["new-1"]), "not a request"), (order(tasks=["Mend"]), "no task named"),
                                  (request(identification="F2", predefined_type="LETTER"), "predefined_type"), (order(predefined_type="REPAIR"), "predefined_type"),
                                  (request(identification="F2", long_description="x" * 10001), "at most 10000")):
                    self.refused(cs, op, words)
                self.assertEqual(model.to_string(), before)

    def test_the_same_again(self):
        """The same steps of the same change set give the same GlobalIds, the points' too."""
        ops = [WALL, PLAN, request(ids=["new-1"]), {"tool": "create_task", "name": "Mend", "procedures": ["One"]}, order(requests=["new-3"], tasks=["new-4"])]
        ids = lambda: [e.GlobalId for c in ("IfcActionRequest", "IfcProjectOrder", "IfcProcedure") for e in self.start("IFC4", ops, "same")[0].by_type(c)]  # noqa: E731
        first = ids()
        self.assertEqual(len(first), 3)
        self.assertEqual(first, ids())


if __name__ == "__main__":
    unittest.main()
