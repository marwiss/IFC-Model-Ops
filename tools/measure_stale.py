# SPDX-License-Identifier: AGPL-3.0-or-later
"""How long stale_values takes and how much memory (Dataspatium's P-3109), beside opening the file, on a made-up model of about so many megabytes of storeys
with walls, doors, a slab and rooms: python tools/measure_stale.py 100. A line of JSON for each number of walls whose height was changed without their quantities and
rooms, each in a process of its own; with "kernel" as if no form were the core's, so that ifc5d measures them all."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ifc_model_ops as core  # noqa: E402

ACROSS, DEEP = 6, 4  # rooms on a storey


def model(megabytes, path):
    """A storey of rooms, its rows written again beside it with new ids and GlobalIds until the file is as large."""
    import ifcopenshell.guid
    m = core.new_model("IFC4")
    kept = m.get_max_id()
    storey = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan", "elevation": 0}], "grid": None},
              {"tool": "create_slab", "storey": "Plan", "outline": [[0, 0], [4 * ACROSS, 0], [4 * ACROSS, 5 * DEEP], [0, 5 * DEEP]], "thickness": 0.2, "name": "Floor"}]
    wall = lambda p, q: {"tool": "create_wall", "storey": "Plan", "start": p, "end": q, "thickness": 0.15, "height": 2.7, "name": "W"}  # noqa: E731
    storey += [wall([4 * x, 5 * y], [4 * x + 4, 5 * y]) for y in range(DEEP + 1) for x in range(ACROSS)] + [wall([4 * x, 5 * y], [4 * x, 5 * y + 5]) for x in range(ACROSS + 1) for y in range(DEEP)]
    cs = core.ChangeSet(m)
    cs.apply(storey)
    cs.apply([{"tool": "create_opening", "wall_id": w.GlobalId, "offset": 1.5, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"} for w in m.by_type("IfcWall")])
    cs.apply([{"tool": "create_spaces", "storey": "Plan", "rooms": None, "height": 2.7}])
    text = m.to_string()
    origin = m.by_type("IfcBuildingStorey")[0].ObjectPlacement.RelativePlacement.Location
    if len(m.get_inverse(origin)) > 1:
        raise SystemExit("the storey shares its origin")
    start = text.index("DATA;\n") + 6
    head, body = [], []
    for row in text[start:text.index("ENDSEC;", start)].split("\n"):
        if row:
            (head if int(re.match(r"#(\d+)", row).group(1)) <= kept else body).append(row)
    top, size, k = m.get_max_id(), 0, 0
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(text[:start] + "\n".join(head) + "\n")
        while size < megabytes * 1e6:
            rows = [r if not r.startswith("#%d=" % origin.id()) else "#%d=IFCCARTESIANPOINT((%d.,%d.,0.));" % (origin.id(), 40 * (k % 50), 40 * (k // 50)) for r in body]
            piece = re.sub(r"#(\d+)", lambda x: x.group() if int(x.group(1)) <= kept else "#%d" % (int(x.group(1)) + k * top), "\n".join(rows) + "\n")
            piece = re.sub(r"^(#\d+=IFC\w+\()'[0-9A-Za-z_$]{22}'", lambda x: "%s'%s'" % (x.group(1), ifcopenshell.guid.new()), piece, flags=re.M) if k else piece
            f.write(piece)
            size, k = size + len(piece), k + 1
        f.write("ENDSEC;\nEND-ISO-10303-21;\n")
    walls = {next(i for r in w.Representation.Representations if r.RepresentationIdentifier == "Body" for i in r.Items).id() for w in m.by_type("IfcWall")}
    return top, walls


def lowered(a, b, top, solids, count):
    """The file with the first `count` walls 10 cm lower and nothing else changed."""
    with open(a, encoding="ascii") as f, open(b, "w", encoding="ascii", newline="\n") as g:
        for row in f:
            if count and "=IFCEXTRUDEDAREASOLID(" in row and (int(row[1:row.index("=")]) - 1) % top + 1 in solids:
                row, count = row.replace(",2.7);", ",2.6);"), count - 1
            g.write(row)


def memory():
    """The most memory this process has had, in megabytes; None where the system does not say."""
    try:
        import resource
    except ImportError:
        return None
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


def one(a, b, how):
    told, at = {}, time.perf_counter()
    if how == "open":
        import ifcopenshell
        m = ifcopenshell.open(b)
        told["elements_in_all"] = len(m.by_type("IfcElement")) + len(m.by_type("IfcSpace"))
    else:
        if how == "kernel":
            core._Stale.own_values = lambda self, e: {}
        got = core.stale_values(a, b, max_elements=None if how != "asked" else core.STALE_ELEMENTS)
        told = {k: v for k, v in got.items() if k != "stale"}
    print(json.dumps({"seconds": round(time.perf_counter() - at, 1), "peak_mb": memory(), **told}))


def main():
    if len(sys.argv) == 4:
        return one(*sys.argv[1:])
    megabytes = float(sys.argv[1]) if len(sys.argv) > 1 else 100
    with tempfile.TemporaryDirectory() as folder:
        a, b = os.path.join(folder, "a.ifc"), os.path.join(folder, "b.ifc")
        top, solids = model(megabytes, a)
        for count, how in ((1, "open"), (0, "own"), (1, "own"), (10, "own"), (100, "own"), (300, "own"), (1000, "own"), (3000, "own"), (3000, "asked"), (100, "kernel"), (1000, "kernel")):
            lowered(a, b, top, solids, count)
            said = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), a, b, how], capture_output=True, text=True)
            told = json.loads(said.stdout.splitlines()[-1]) if said.returncode == 0 else {"failed": said.stderr.strip()[-300:]}
            print(json.dumps({"megabytes": round(os.path.getsize(b) / 1e6, 1), "walls_lowered": count, "how": how, **told}), flush=True)


if __name__ == "__main__":
    main()
