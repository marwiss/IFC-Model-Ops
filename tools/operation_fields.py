# SPDX-License-Identifier: AGPL-3.0-or-later
"""The core's table of the fields each operation takes (OPERATION_FIELDS in ifc_model_ops.py), written from model-ops.json, so that
the core refuses a field the catalogue does not know and shortens a text to the catalogue's length without reading the catalogue.

    python -I tools/operation_fields.py            checks that the table is the catalogue's (exit 1 when it is not)
    python -I tools/operation_fields.py --write    writes it anew; run it after every change of the catalogue's fields
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BEGIN = "# ---- the operations' fields, written by tools/operation_fields.py from model-ops.json: begin ----\n"
END = "# ---- the operations' fields: end ----\n"
# The fields whose text the operation gives something: too long a text is shortened. Any other text names what the model or a
# library has already, and is taken as it is, since a shortened name would find nothing or something else.
GIVEN = ("name", "long_name", "description", "object_type", "room_type", "number", "designation", "rename", "status", "level", "identifier",
         "identification", "text", "revision", "site_name", "type_name", "vertical_datum", "land_id", "edition", "source",
         "panel", "mullion", "transom", "system_description")
NOT_GIVEN = {("set_group", "name"), ("set_approval", None), ("create_drawing", "sheet"), ("update_drawing", "sheet"),  # found by them
             ("define_pset_template", "properties"), ("set_document", None), ("set_attributes", None), ("remove_representation", None), ("set_responsible_party", None)}
# those of 255 characters are the core's own already (party_text_length, document_text_length, attribute_length)


def fields(schema, op, path=()):
    """An object schema's fields as text: the names, :n for a text shortened at n characters, (...) for the fields of an object or of
    the objects of a list. An object that takes any field has none."""
    out = []
    for key, s in schema["properties"].items():
        if key == "tool" and not path:
            continue
        inner = s.get("items", {}) if "properties" not in s else s
        text = key
        if "properties" in inner and inner.get("additionalProperties") is False:
            text += "(%s)" % fields(inner, op, path + (key,))
        elif s.get("maxLength") and key in GIVEN and not op.startswith("remove_") and (op, None) not in NOT_GIVEN and (op, path[0] if path else key) not in NOT_GIVEN:
            text += ":%d" % s["maxLength"]
        out.append(text)
    return " ".join(out)


def table(catalogue):
    """The table's text, one line an operation."""
    lines = ["    %s: %s,\n" % (json.dumps(o["name"]), json.dumps(fields(o["operation"], o["name"]))) for o in catalogue["operations"]]
    return BEGIN + "OPERATION_FIELDS = {\n" + "".join(lines) + "}\n" + END


def parts(source):
    a, b = source.index(BEGIN), source.index(END) + len(END)
    return source[:a], source[a:b], source[b:]


def main(argv):
    core = ROOT / "ifc_model_ops.py"
    before, now, after = parts(core.read_text(encoding="utf-8"))
    want = table(json.loads((ROOT / "model-ops.json").read_text(encoding="utf-8")))
    if now == want:
        print("the core's fields are the catalogue's")
        return 0
    if "--write" in argv:
        core.write_text(before + want + after, encoding="utf-8", newline="\n")
        print("written")
        return 0
    print("the core's fields are not the catalogue's: run python -I tools/operation_fields.py --write", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
