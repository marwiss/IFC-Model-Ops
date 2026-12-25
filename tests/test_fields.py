# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the core held to the catalogue's fields, lengths and limits (catalogue 1.48.0 and 1.62.0, P-403): the core's tables are the
catalogue's, every limit that the core holds is read from the table, a field an operation does not have is refused, and too long a
name is shortened with a note.

    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import copy
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
import ifc_model_ops as core  # noqa: E402
import operation_fields  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}
WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W"}


class FieldsTest(unittest.TestCase):
    def checked(self, op):
        cs = core.ChangeSet.__new__(core.ChangeSet)
        cs.notes = []
        return cs.checked_fields(op, op["tool"]), cs.notes

    def test_the_table_is_the_catalogues(self):
        catalogue = json.loads((ROOT / "model-ops.json").read_text(encoding="utf-8"))
        now = operation_fields.parts((ROOT / "ifc_model_ops.py").read_text(encoding="utf-8"))[1]
        self.assertEqual(now, operation_fields.table(catalogue), "run python -I tools/operation_fields.py --write")
        for o in catalogue["operations"]:
            for e in o["examples"]:
                self.assertEqual(self.checked(e["operation"]), (e["operation"], []))

    def test_the_limits_are_the_catalogues(self):
        catalogue = json.loads((ROOT / "model-ops.json").read_text(encoding="utf-8"))
        held = {k: v["value"] for k, v in catalogue["limits"].items() if v["applies"] != "validator"}
        self.assertEqual(core.LIMITS, held)
        source = (ROOT / "ifc_model_ops.py").read_text(encoding="utf-8")
        read = set(re.findall(r'LIMITS\["(\w+)"\]', source))
        # these three are the lengths of the fields' table itself, which checked_fields holds every step to
        self.assertEqual(set(held) - read, {"text_length", "room_number_length", "vertical_datum_length"})
        self.assertEqual(read - set(held), set())
        lengths = {int(n) for row in operation_fields.table(catalogue).splitlines() for n in re.findall(r":(\d+)[ )\"]", row) if row.startswith('    "') and "storey" in row}
        self.assertLessEqual({held["text_length"], held["room_number_length"]}, lengths)

    def test_the_approvals_and_categories_are_shortened(self):
        op = {"tool": "set_approval", "name": "n" * 230, "identifier": None, "status": "s" * 230, "level": None, "description": "d" * 2100, "date": None, "ids": [1], "remove": None}
        got, notes = self.checked(op)
        self.assertEqual([len(got[k]) for k in ("name", "status", "description")] + [len(notes)], [230, 200, 2000, 2])  # its name finds it
        got, _ = self.checked({"tool": "create_cost_item", "schedule": "S", "parent": None, "name": "N", "values": [{"amount": 1, "category": "c" * 230}]})
        self.assertEqual(len(got["values"][0]["category"]), 200)

    def test_the_marks_and_methods_are_shortened(self):
        bar = {"tool": "create_reinforcing_bar", "mark": "m" * 230, "shape_code": "s" * 230}
        got, notes = self.checked(bar)
        self.assertEqual([len(got["mark"]), len(got["shape_code"]), len(notes)], [200, 200, 2])
        for op, where in (({"tool": "set_quantities", "method": "m" * 230}, lambda g: g["method"]),
                          ({"tool": "define_type", "layers": [{"material": "m" * 230, "role": "r" * 230}]}, lambda g: g["layers"][0]["role"]),
                          ({"tool": "create_resource", "costs": [{"category": "c" * 230}]}, lambda g: g["costs"][0]["category"]),
                          ({"tool": "create_load_group", "purpose": "p" * 230}, lambda g: g["purpose"])):
            self.assertEqual(len(where(self.checked(op)[0])), 200, op["tool"])
        # an address is not cut, since a part of it leads nowhere, nor is a material's name, which finds one
        link = {"tool": "set_material", "material": "m" * 230, "resource": {"library_uri": "https://example.org/" + "a" * 230}}
        self.assertEqual(self.checked(link), (link, []))

    def test_the_counts_are_the_catalogues(self):
        cs = core.ChangeSet.__new__(core.ChangeSet)
        line = [[float(i), 0.0, 0.0] for i in range(501)]
        self.assertEqual(len(cs.ground_points(line[:500], "path", 2)), 500)
        with self.assertRaisesRegex(core.ModelOpsError, "2 to 500"):
            cs.ground_points(line, "path", 2)
        with self.assertRaisesRegex(core.ModelOpsError, "at most seven days"):
            cs.work_times([{"name": "Week", "weekdays": [1, 2, 3, 4, 5, 6, 7, 1]}])

    def test_unknown_field(self):
        for op, why in (({**WALL, "colour": "red"}, "create_wall takes no field colour; its fields are storey, start"),
                        ({**STOREY, "storeys": [{"name": "A", "elevation": 0, "height": 3}]}, "create_storeys_and_grid: storeys\\[0\\] takes no field height"),
                        ({**STOREY, "grid": {"x": 1}}, "grid takes no field x")):
            with self.assertRaisesRegex(core.ModelOpsError, why):
                self.checked(op)
        own = {"tool": "set_properties", "ids": [1], "pset": "Own", "properties": {"Any name": 1}}
        self.assertEqual(self.checked(own), (own, []))  # an object of the model's own names takes any

    @unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
    def test_a_long_description(self):
        """P-2689: a description is an IfcText, which is kept whole to 2000 characters and shortened to them with a note."""
        from test_core import rule_errors
        from test_shapes import house, run
        text = " ".join(["Åäö"] * 450)
        steps = [WALL, {"tool": "set_attributes", "items": [{"id": "new-1", "description": text}]}, {"tool": "edit_storey", "storey": "Plan 1", "description": text}, {"tool": "create_group", "name": "G", "ids": ["new-1"], "description": text},
                 {"tool": "create_objective", "name": "O", "description": text}, {"tool": "create_task", "name": "T", "description": text}, {"tool": "create_work_schedule", "name": "S", "description": text},
                 {"tool": "create_phase", "name": "P", "predefined_type": "CONSTRUCTION", "description": text}, {"tool": "set_material", "material": "M", "category": "wood", "description": text},
                 {"tool": "set_document", "ids": ["new-1"], "name": "D", "identification": "D1", "location": "https://example.org/d", "description": text}, {"tool": "assign_layer", "ids": ["new-1"], "name": "L", "description": text},
                 {"tool": "set_approval", "name": "A", "identifier": "A1", "status": "Released", "date": "2026-12-25", "description": text, "ids": ["new-1"]}, {"tool": "create_line", "points": [[0, 5, 0], [1, 5, 0]], "name": "Line", "description": text}]
        before = {"create_task": [{"tool": "create_work_schedule", "name": "S0"}], "set_material": [{"tool": "assign", "ids": ["new-1"], "material": "M", "category": "wood"}]}
        for schema in ("IFC2X3", "IFC4", "IFC4X3"):
            for step in steps[1:]:
                if schema == "IFC2X3" and step["tool"] in ("create_task", "create_work_schedule", "create_phase", "set_material", "set_document"):
                    continue  # fields or classes that schema lacks
                with self.subTest(schema, tool=step["tool"]):
                    model = house(schema)
                    cs = run(model, WALL, *before.get(step["tool"], ()), step)
                    self.assertIn(text, [v for e in model for v in e if isinstance(v, str)])
                    self.assertFalse([n for n in cs.notes if "shortened" in n])
                    self.assertEqual(rule_errors(model), [])
        cs = run(house("IFC4"), {"tool": "create_objective", "name": "O", "description": "x" * 2100})
        self.assertTrue([n for n in cs.notes if "longer than 2000 characters" in n], cs.notes)

    def test_lengths(self):
        op = {**WALL, "name": "n" * 230}
        was = copy.deepcopy(op)
        got, notes = self.checked(op)
        self.assertEqual([len(got["name"]), op == was, len(notes)], [200, True, 1])
        self.assertIn("name was longer than 200 characters", notes[0])
        rooms = {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [1, 1], "index": None, "name": "Hall", "long_name": None, "number": "1" * 80}], "height": None, "default_name": None}
        self.assertEqual(len(self.checked(rooms)[0]["rooms"][0]["number"]), 60)
        # what names something in the model is never shortened: it would find nothing, or something else
        assign = {"tool": "assign", "ids": [1], "storey": None, "material": "m" * 230, "category": None}
        self.assertEqual(self.checked(assign), (assign, []))

    @unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
    def test_applied(self):
        from test_core import base_model
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([STOREY, {**WALL, "name": "n" * 230}])
        self.assertEqual([len(model.by_type("IfcWall")[0].Name), sum("shortened" in n for n in cs.notes)], [200, 1])
        with self.assertRaisesRegex(core.ModelOpsError, r"step 1 \(create_wall\): create_wall takes no field"):
            core.ChangeSet(model).apply([{**WALL, "lenght": 3}])


if __name__ == "__main__":
    unittest.main()
