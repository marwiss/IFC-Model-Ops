# SPDX-License-Identifier: AGPL-3.0-or-later
"""How long compare_versions and check_changes take beside reading and checking whole files (Dataspatium's P-2310 and P-2311), on a
made-up model of about so many megabytes: python tools/measure_versions.py 50. A line of JSON for each edit. And how long migrate_schema takes to
IFC4X3_ADD2 (P-2683), up to 100 megabytes also with every instance made anew, as before 1.135.0; the answers are compared."""
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ifc_model_ops as core  # noqa: E402


def model(megabytes, path):
    """A storey's walls with doors and properties, its rows written again with new ids and GlobalIds until the file is as large."""
    import ifcopenshell.guid
    m = core.new_model("IFC4")
    core.ChangeSet(m).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}])
    kept = m.get_max_id()
    core.ChangeSet(m).apply([{"tool": "create_wall", "storey": "Plan 1", "start": [0, 3 * y], "end": [6, 3 * y], "thickness": 0.2, "height": 3, "name": "W%d" % y} for y in range(40)])
    steps = []
    for wall in m.by_type("IfcWall"):
        steps += [{"tool": "create_opening", "wall_id": wall.GlobalId, "offset": 2, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                  {"tool": "set_properties", "ids": [wall.GlobalId], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}]
    core.ChangeSet(m).apply(steps)
    head, body = [], []
    text = m.to_string()
    start = text.index("DATA;\n") + 6
    for row in text[start:text.index("ENDSEC;", start)].split("\n"):
        if row:
            (head if int(re.match(r"#(\d+)", row).group(1)) <= kept else body).append(row)
    top, size, k = m.get_max_id(), 0, 0
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(text[:start] + "\n".join(head) + "\n")
        while size < megabytes * 1e6:
            piece = re.sub(r"#(\d+)", lambda x: x.group() if int(x.group(1)) <= kept else "#%d" % (int(x.group(1)) + k * top), "\n".join(body) + "\n")
            piece = re.sub(r"^(#\d+=IFC\w+\()'[0-9A-Za-z_$]{22}'", lambda x: "%s'%s'" % (x.group(1), ifcopenshell.guid.new()), piece, flags=re.M) if k else piece
            f.write(piece)
            size, k = size + len(piece), k + 1
        f.write("ENDSEC;\nEND-ISO-10303-21;\n")


def timed(what):
    at = time.perf_counter()
    out = what()
    return round(time.perf_counter() - at, 2), out


def main():
    import ifcopenshell
    megabytes = float(sys.argv[1]) if len(sys.argv) > 1 else 50
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        a, b = os.path.join(folder, "a.ifc"), os.path.join(folder, "b.ifc")
        model(megabytes, a)
        m = ifcopenshell.open(a)
        wall = m.by_type("IfcWall")[100].GlobalId
        edits = {
            "a wall and a property": [{"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3},
                                      {"tool": "set_properties", "ids": [wall], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 90"}}],
        }
        for name, steps in edits.items():
            core.ChangeSet(m).apply(steps)
            m.write(b)
            elements = len(m.by_type("IfcElement"))
            m = None  # its memory is let go before the versions are read
            told = {"edit": name, "megabytes": round(os.path.getsize(b) / 1e6, 1), "elements": elements}
            told["compare_part_s"], part = timed(lambda: core.compare_versions(a, b))
            told["compare_whole_s"], whole = timed(lambda: core.compare_versions(a, b, whole=True))
            told["read"], told["alike"] = part["read"], {k: v for k, v in part.items() if k not in ("read", "why")} == {k: v for k, v in whole.items() if k not in ("read", "why")}
            told["changed"], told["added"] = len(part["changed"]), len(part["added"])
            told["check_part_s"], quick = timed(lambda: core.check_changes(a, b))
            told["open_s"], again = timed(lambda: ifcopenshell.open(b))
            told["check_part_open_s"], _ = timed(lambda: core.check_changes(a, b, model=again))
            told["checked"], told["instances"], told["ok"] = quick["checked"], quick["instances"], quick["ok"]
            told["check_schema_whole_s"], (_, errors) = timed(lambda: core.ChangeSet(again).findings())
            print(json.dumps(told), flush=True)
            every = list(again)
            told["check_rules_whole_s"], _ = timed(lambda: core._ifc_rules_broken(again, core._ifc_where_rules(again.schema_identifier), every, values_of=every))
            told["global_rules_s"], _ = timed(lambda: core._ifc_rules_broken(again, core._ifc_where_rules(again.schema_identifier), [], files=True))
            told["errors_whole"] = errors
            print(json.dumps(told), flush=True)
        again = every = m = None
        m = ifcopenshell.open(a)
        told = {"upgrade": "IFC4X3_ADD2", "megabytes": round(os.path.getsize(a) / 1e6, 1), "instances": len(m.entity_names())}
        told["taken_over_s"], (new, report) = timed(lambda: core.migrate_schema(m))
        told["again_s"], _ = timed(lambda: core.migrate_schema(m))
        print(json.dumps(told), flush=True)
        if megabytes <= 100:
            text = new.to_string().split("DATA;")[1]
            told["made_anew_s"], (other, said) = timed(lambda: core.migrate_schema(m, whole=True))
            told["alike"] = text == other.to_string().split("DATA;")[1] and report == said
            print(json.dumps(told), flush=True)


if __name__ == "__main__":
    main()
