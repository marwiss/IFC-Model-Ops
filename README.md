<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
    <img src="docs/images/banner-light.svg" width="100%" alt="IFC-Model-Ops. Build and change IFC models by listing the steps. From Python, the command line or an AI agent.">
  </picture>
</p>

<p align="center">
  More repositories about IFC:<br>
  <a href="https://github.com/marwiss/Dataregium"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/dataregium-dark.svg"><img src="docs/images/repos/dataregium-light.svg" height="36" alt="Dataregium"></picture></a>
  <a href="https://github.com/marwiss/Dataspatium"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/dataspatium-dark.svg"><img src="docs/images/repos/dataspatium-light.svg" height="36" alt="Dataspatium"></picture></a>
  <a href="https://github.com/marwiss/IFC-3Way-Merge"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/ifc-3way-merge-dark.svg"><img src="docs/images/repos/ifc-3way-merge-light.svg" height="36" alt="IFC-3Way-Merge"></picture></a>
  <a href="https://github.com/marwiss/IFC-DB"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/ifc-db-dark.svg"><img src="docs/images/repos/ifc-db-light.svg" height="36" alt="IFC-DB"></picture></a><br>
  <a href="https://github.com/marwiss/IFC-Examples"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/ifc-examples-dark.svg"><img src="docs/images/repos/ifc-examples-light.svg" height="36" alt="IFC-Examples"></picture></a>
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/ifc-model-ops-dark.svg"><img src="docs/images/repos/ifc-model-ops-light.svg" height="36" alt="IFC-Model-Ops"></picture>
  <a href="https://github.com/marwiss/IFC-Schema-Viewer"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/repos/ifc-schema-viewer-dark.svg"><img src="docs/images/repos/ifc-schema-viewer-light.svg" height="36" alt="IFC-Schema-Viewer"></picture></a>
</p>

Build and change IFC models (building information models in the open standard IFC) by listing the steps: a storey, a wall, a door,
the rooms. One catalogue names the operations, and one Python core carries them out with
[IfcOpenShell](https://ifcopenshell.org/). Use it from Python, from the command line, or let an AI agent use it through MCP.

Version 1.155.0 has 199 operations (catalogue 1.129.0). The core uses no network, and writes what the IFC standard prescribes.

## Install

You need Python 3.11 or later and [Git](https://git-scm.com/). In an empty folder, on Windows (Command Prompt):

```bat
python -m venv .venv
.venv\Scripts\activate
```

On Linux and Mac:

```sh
python3 -m venv .venv
source .venv/bin/activate
```

Then, on all three:

```sh
python -m pip install ifcopenshell
python -m pip install "ifc-model-ops @ git+https://github.com/marwiss/IFC-Model-Ops@v1.155.0"
```

In a project that uses uv: `uv add ifcopenshell "ifc-model-ops @ git+https://github.com/marwiss/IFC-Model-Ops@v1.155.0"`.

## A small house in Python

Save the steps as `steps.json`. Lengths are in metres, and `new-1` is the first element the steps make:

```json
[
  {"tool": "create_storeys_and_grid", "storeys": [{"name": "Ground floor", "elevation": 0}], "grid": null},
  {"tool": "create_wall", "storey": "Ground floor", "start": [0, 0], "end": [6, 0], "thickness": 0.3, "height": 2.7, "name": "South wall"},
  {"tool": "create_wall", "storey": "Ground floor", "start": [6, 0], "end": [6, 4], "thickness": 0.3, "height": 2.7, "name": "East wall"},
  {"tool": "create_wall", "storey": "Ground floor", "start": [6, 4], "end": [0, 4], "thickness": 0.3, "height": 2.7, "name": "North wall"},
  {"tool": "create_wall", "storey": "Ground floor", "start": [0, 4], "end": [0, 0], "thickness": 0.3, "height": 2.7, "name": "West wall"},
  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "Front door"},
  {"tool": "create_spaces", "storey": "Ground floor", "rooms": null, "height": null, "default_name": "Room {n}"}
]
```

Save this as `house.py`, and run `python house.py`:

```python
import json
import ifc_model_ops

model = ifc_model_ops.new_model(project="My first house")
model.write("start.ifc")

with open("steps.json", encoding="utf-8") as file:
    steps = json.load(file)
changes = ifc_model_ops.ChangeSet(model)
changes.apply(steps)

for item in changes.created:
    print(item["ifc_class"], item["name"])
faults, _ = changes.findings()
print("Schema faults:", faults)
model.write("house.ifc")
```

It lists four walls, a door and a room, finds no schema faults, and writes `start.ifc` (empty) and `house.ifc`, which any IFC viewer
opens.

## Command line

`ifc-model-ops` (or `python -m ifc_model_ops_cli`) does the same without Python code:

```sh
ifc-model-ops ops
ifc-model-ops describe create_wall
ifc-model-ops check steps.json
ifc-model-ops apply start.ifc steps.json -o house2.ifc
```

| Command | What it does |
|---|---|
| `ops [--json]` | Lists the operations with their effect and the version they came with. |
| `ops --reads [--json]` | Lists what only reads a model (`reads` in the catalogue). |
| `describe <operation>` | Gives an operation's description, schema, limits and examples as JSON. |
| `check <steps.json>` | Tries the steps against the schemas and limits, without a model. |
| `apply <in.ifc> <steps.json> -o <out.ifc>` | Applies the steps and reports as JSON what each created, changed and deleted, the notes and the schema faults. |
| `merge <base.ifc> <other.ifc>... -o <out.ifc>` | Merges models into one, the first as the base. `--help` shows the choices. |
| `find_elements <in.ifc> [--class C] [--name T] [--storey S] [--type T]` | Finds elements by class, a part of the name, storey and a part of the type's name. |
| `read_element <in.ifc> <id>` | What the file says of one element: attributes, properties, quantities, materials and relationships. |
| `list_rooms <in.ifc> [--storey S] [--contents]` | The rooms with area and height, and what lies in them. |
| `suspect_classes <in.ifc> [--rule R]... [--limit N]` | Lists what seems to have the wrong class, with why, and the steps that would change it. |
| `compare_versions <a.ifc> <b.ifc> [--by-guid] [--entries N]` | What differs between two versions of a file, element by element. |

`find`, `read`, `rooms` and `suspects` are shorter names of four of them.

A steps file is a JSON list of steps, or an object with that list as `steps` and optionally a `changeset_id`. `apply` also takes:

- `--dry-run`: apply in memory and write nothing.
- `--changeset-id ID`: derive the new GlobalIds from the id, so that a replay gives the same ones. A change set applied once is
  refused the second time.
- `--library [NAME=]types.ifc`: a file that steps take types and elements from. A step names it in `library`, by NAME or by the
  file's name without `.ifc`.

The exit code is 0 when all went well, 1 when a step or a model was refused, and 2 for a usage or file error.

## AI agents (MCP)

`ifc-model-ops-mcp` is an MCP server over standard input and output. An MCP client starts it as a command; with
[uv](https://docs.astral.sh/uv/) nothing has to be installed first:

```sh
uv run --with ifcopenshell --with "ifc-model-ops @ git+https://github.com/marwiss/IFC-Model-Ops@v1.155.0" ifc-model-ops-mcp
```

| Tool | What it does |
|---|---|
| `list_operations`, `describe_operation {name}` | The catalogue: the operations, and what only reads (`reads`). |
| `open_model {path}` | Opens an `.ifc` file and returns the session, the schema and the storeys. |
| `preview_changeset {session, steps, changeset_id, libraries}` | Applies the steps to a copy and reports; the model stays as it was. |
| `apply_changeset {session, steps, changeset_id, libraries}` | Applies them to the model: all steps or, when one is refused, none. |
| `model_facts {session}` | The model's classes, storeys, elements, types, materials, rooms and more. |
| `find_elements {session, ifc_class, name, storey, type_name, limit, offset}` | The elements by class, name, storey and type, 50 at a time. |
| `read_element {session, id}` | One element's attributes, properties, quantities, materials and relationships. |
| `list_rooms {session, storey, contents, limit, offset}` | The rooms with area and height, and what lies in them. |
| `suspect_classes {session, rules, limit}` | What seems to have the wrong class, with why, and the steps that would change it. |
| `compare_versions {a, b, by_guid, whole, entries}` | What differs between two versions, each a file or a session as it is now. |
| `save_model {session, path}`, `close_model {session}` | Writes the model to an `.ifc` file; closes it. |

`libraries` is `{name: path}` of the files that steps name in `library`. The server and the command line read and write only the
files they are told to, and never use the network.

An error, in both, is an object `{code, message, step, field, hint}`: `step` counts from 1, `field` is the JSON path of the argument
at fault when it is known (`steps[1].storey`, counted from 0), and `hint` says what to do. The codes are in the catalogue under
`errors`.

## What decides whether a step is carried out

- **The schema and limits of the operation.** `describe` shows them. An unknown field is refused.
- **The IFC version of the file.** The core works on IFC2X3, IFC4 and IFC4X3, and makes new models in IFC4X3 or IFC4. What an older
  version has no place for is refused, or left out with a note: alignments need IFC4X3, for example.
- **The geometry.** A shape that the core cannot change with certainty, such as one made by another program in an unusual form, is
  refused with the reason. It is never replaced by a guess without a note.
- **The property sets.** A set named `Pset_` or `Qto_` must exist in the file's IFC version, with values of the right type.
- **Your copy.** In Python, `ChangeSet` changes the model you give it, and a refused step raises `ModelOpsError` after the steps
  before it. Work on a copy if the model must stay whole. The command line and the MCP server do that for you.

Read `changes.notes` after `apply`: it says what the core did beside what you asked, or left undone. The core is tested with
IfcOpenShell 0.9.0.post1 and 0.9.1.

## More in Python

`ChangeSet(model, changeset_id=…, history=…, libraries=…)` also derives GlobalIds, writes owner histories and takes types from other
files. Beside the operations the module has these functions; `help()` on each says the rest:

| Function | What it does |
|---|---|
| `new_model` | A new model with units, a site and a building. |
| `facts` | What a model holds, independent of the file's order and GlobalIds. |
| `topology` | The rooms the walls enclose, the outer walls and the walls with an open end. |
| `catalogue` | The catalogue, for a program that makes its own tools from it: `operations` change a model, `reads` only read. |
| `merge_models` | Several models as one. |
| `migrate_schema` | A model in a later IFC version, with what did not follow. |
| `to_view` | An IFC4 model as one of buildingSMART's model views. |
| `convert_units` | A model in another's units. |
| `compare_versions` | What differs between two versions of a file, element by element. |
| `check_changes`, `broken_rules` | A quick check of what a change did to the model's validity. |
| `georeference_report` | How a model is placed on the map. |
| `find_elements`, `read_element`, `list_rooms` | The elements by class, name, storey and type; what one of them says; the rooms and what lies in them. |
| `suspect_classes` | What seems to have the wrong class, with why, how sure it is, and the steps that would change it. |
| `read_properties`, `entity_attributes`, `service_lives` | What an object says, in the form the operations take. |
| `header_facts`, `set_header` | The file's header. |

## Latest changes

Notes of earlier versions are in the [releases](https://github.com/marwiss/IFC-Model-Ops/releases); the full notes of every version
up to 1.137.0 are in [that version's README](https://github.com/marwiss/IFC-Model-Ops/blob/v1.137.0/README.md).

- **A library's types with their form and their parts** (1.139.0, catalogue 1.118.0): `append_type` and `lift_type` take a type made of parts with its parts and the types they are
  of; a type that is here already, by GlobalId, is used as it is, with a note of what is otherwise in the library. `update_type` gives a type the library's form, profile and parts
  too, and the types of its parts that came from the same library; an occurrence keeps what is its own, as with `update_type_from_element`. A door or window that stands in a wall
  cannot get another size so. `ChangeSet.library_update_facts` tells it before.
- **Where a type came from, and on what terms** (1.139.0): `lift_type` keeps the library references a type had, and the `terms` given with a library in `libraries` are written as its
  IfcLibraryInformation's Description (IFC4 and later).
- **A type before it has a form** (1.140.0, catalogue 1.119.0): `create_type` makes a type with a name alone, of a class or, when what it is has not been settled, an
  IfcBuildingElementProxyType. `change_class` takes types too, with all their occurrences, and `update_type_from_element` with `type` gives such a type the shape, the parts or the
  layers of a drawn element. `create_element` refuses to place a type without a form; before, it wrote an element that nothing shows.
- **The origin of a type or an element moved** (1.140.0, catalogue 1.119.0): `move_origin` takes a point and the directions of the x and z axes, in the coordinates the type has now.
  The shape and the placements of all occurrences, mirrored and scaled ones too, are counted anew, and nothing moves in the world. `ChangeSet.origin_facts` tells before how many
  follow, the box to propose an origin from, and why when it cannot be done, as for doors, windows and what is drawn by layers or a profile.
- **An opening in a wall of parts** (1.141.0): `create_opening` goes through all the parts of a wall that has no body of its own, measured on their shapes, where it guessed 0.2 m before.
  It is refused outside the parts, and when they do not lie along the wall's own x axis. A wall that `layers_to_parts` built up still has to be taken back first.
- **Classes that look wrong** (1.142.0): `suspect_classes(model)` lists what seems to have the wrong IFC class: what fills an opening and is neither a door nor a window, slabs that
  stand, walls that lie, beams and columns or doors and windows taken for each other, solid bodies the size of a room, places the walls enclose without an IfcSpace, spaces over each
  other, and names in Swedish, Danish, Norwegian, English and German that say another class. Each finding is a suspicion with its reason, its certainty and what was measured. `steps`
  and `room_steps` would make the changes, each to take or leave. Also `ifc-model-ops suspects` and the MCP server's `suspect_classes`.
- **Reading a model** (1.143.0): `find_elements` finds elements by class, name, storey and type, `read_element` gives what the file says of one of them, with its properties, quantities
  and relationships, and `list_rooms` the rooms with area and height and, with `contents`, what lies in them. A list gives at most 200, a relationship names at most 20 and counts the
  rest. Also `find`, `read` and `rooms` on the command line, and the MCP server's tools of the same names.
- **Doors and windows with several leaves or panes in parts** (1.144.0, catalogue 1.120.0): `fill_to_parts` and `parts_to_fill` take doors of two leaves, with a light over a transom and
  with casings, and windows of every partitioning. Panes that are alike share the types of their sash and glass. A sliding door is still refused. `edit_fill_type` says why a panel
  cannot be as deep as a lining that reaches in front of it. In a window of several panes with a lining over 50 mm thick the mullions and transoms are wider than before, so that
  the sashes no longer lie in each other.
- **A type drawn freely** (1.145.0, catalogue 1.121.0): `set_type_solids` makes a type's form of extruded outlines, with arcs and holes, each on a plane of its own, and changes, keeps or
  takes away those it has; its elements follow. A type without a form gets its first one so. `ChangeSet.type_solids` tells the solids a type has, for a form to draw on. Cuts, revolved
  forms and rounded edges are not drawn so.
- **Doors and windows of the wrong class** (1.145.1): `suspect_classes` finds double doors and doors up to 2.8 m high that were written as windows, and windows up to 1.9 m high
  that were written as doors. A window that reaches the floor is still taken for a door only between two rooms.
- **Reading in the catalogue** (1.146.0, catalogue 1.122.0): the catalogue's new `reads` hold what the core answers without changing a model: `find_elements`, `read_element`,
  `list_rooms`, `suspect_classes` and `compare_versions`, each with a schema of its arguments and of its answer, and examples. `operations` are still only what changes a model. All
  five have the same name and arguments in Python, on the command line and in the MCP server, where `compare_versions` is new; `find`, `read`, `rooms` and `suspects` still work.
  `read_element` names what an element is related to in the same order each time, and what `compare_versions` says of a property made of other properties, or that names an
  instance, is JSON too, without the STEP id that made it differ between two exports.
- **Versions compared in IfcOpenShell 0.9.1** (1.146.1, catalogue 1.122.1): there `compare_versions` left out every element's placement, shape, storey, type and properties without a word, since a
  function had got another name. A moved or reshaped element and a part exported anew under another GlobalId are now told there too.
- **Project templates on types in IfcOpenShell 0.9.1** (1.146.1): a template for the class of a type's occurrences, such as `IfcWall`, was refused on the type there.
- **What could not be read is told** (1.146.1): `compare_versions` reads each part of an element by itself and names in `unread` what a wrong row hid. A model whose unit cannot be
  read is refused by the functions that read measures, where metres were taken for granted before. `merge` says in `untried` when the schema or the rules could not be checked.
- **A unit of length that cannot be read** (1.147.0, catalogue 1.122.2): the model is not changed, where its numbers were taken for metres before, until `set_units` with `length`
  and `convert` false names the unit its numbers are in. A library whose unit cannot be read is refused too. A model that names no unit of length still counts in metres, as
  IfcOpenShell takes it since IFC has no unit that holds then, and the notes now say so.
- **A whole run in one step** (1.148.0, catalogue 1.123.0): `create_run` lays a run of pipe, duct or cable along points: a segment on each straight stretch, a round bend where it
  turns, and ports connected all the way, with the flow and the system given, and to the open ports it begins and ends at. A bend that has no room is refused, with the points it is between and the radius that would fit.
- **Many drawings in one step** (1.148.0): `create_elements` repeats `create_drawing` too, such as a plan of each storey.
- **Bends measured right beside a project library** (1.149.0): where a file has an `IfcProjectLibrary`, IfcOpenShell reads no unit of angle and turns what has one the wrong way. Volumes, quantities and
  boxes of bends, arcs and sloping flanges were wrong there, and in degrees an arc could keep it from ever finishing. `suspect_classes` now measures in metres in such a file too. The files themselves were right.
- **Parts that changed and got a new GlobalId** (1.149.0, catalogue 1.124.0): `compare_versions` names in `replaced_unsure` those that probably are one part though its shape or place is another. They are never
  among the certain ones in `replaced`. It draws the shapes of at most 1000 elements of each version for it, and says in `undrawn` how many it left.
- **The least turn that gets a bend** (1.149.0): `min_bend_angle` in the catalogue's limits, half a degree, so that a program can tell the refs of `create_run` before the model is changed.
- **Turned solids, and cuts of a depth, in a type's form** (1.150.0, catalogue 1.125.0): a solid of `set_type_solids` takes `axis` and `angle` instead of `depth`, and its outline is
  turned about a line in its plane, all the way round or a part of it. `cuts` are solids drawn the same way that are taken out of it, so a pocket is as deep as it is drawn. A cut that
  takes nothing, or everything, is refused. `type_solids` tells both, also of what another program has turned or cut so.
- **Leaning and curved walls built up in parts** (1.151.0, catalogue 1.126.0): `layers_to_parts` takes a wall that leans or curves, and its parts do so too, as thick at right angles
  to the faces as the layers of its type; its openings go through them, and `parts_to_layers` takes it back to the same body. A frame of studs in such a wall is refused so far. The
  quantities of a leaning wall leave a doorway out of its net footprint.
- **Two versions paired by one rule** (1.152.0, catalogue 1.127.0): `compare_versions` pairs parts with new GlobalIds as Dataspatium's own comparison does. The same surface in the same place is certain
  however the file writes it, the name tells apart what the Tag does not, and in a file whose GlobalIds are nearly all new the Tag pairs for certain and the name as unsure. `replaced` says `why`.
- **The same comparison with IfcOpenShell 0.9.1** (1.152.0): placements are read from their rows alone. 0.9.1 asks its geometry kernel, which could not place anything in a file whose units are unreadable.
- **Stairs that wind through several turns** (1.153.0, catalogue 1.128.0): `stair.more_turns` gives one or two further quarter turns with winding steps, so that a stair can wind through two or three
  corners in one flight; `edit_element` reads, changes and removes them. An `IfcStairFlight` that is a part of a stair can wind too, so a stair may have winding steps in one turn and a landing in the next.
- **Changes in houses of many storeys go faster** (1.154.0): the rooms of a storey are told without drawing the rooms and slabs of the others, and each storey is read once when
  the steps are done. `ChangeSet.topology_after` gives a program those topologies without computing them again. The files are the same.
- **Merging and deleting with IfcOpenShell 0.9.1** (1.154.0): with the browser's version, merging two models that share a party and deleting a wall with a projection no longer stop with an error (P-2944).
- **Frames in all kinds of walls** (1.155.0, catalogue 1.129.0): `layers_to_parts` lays studs in walls that lean and walls that curve, and builds up walls under a roof and walls whose ends slant, with every
  layer and stud cut along the same planes. A slab that falls toward drains, with its underside parallel, gets layers that follow its top. `parts_to_layers` takes all of them back to the same body. The frame
  of a curved wall under a roof is level all the way, where its top plate sloped at one end before.
- **Rounded and bevelled edges** (1.155.0): a solid of `set_type_solids` takes `edges`, which rounds or bevels the edges between its sides and its ends, along straight sides, arcs, inner corners and holes.
- **Quicker rules on a part of a model** (1.155.0): `broken_rules` takes `also`, what the written instances name, so that a direction shared by the whole model does not bring all of it.

## Contributing

Faults, suggestions, wishes and IFC files are welcome in [the form](https://github.com/marwiss/IFC-Model-Ops/issues/new/choose), also when
written by AI; pull requests are not accepted.

The repository holds the core (`ifc_model_ops.py`), the catalogue (`model-ops.json`), the command line, the MCP server, `tests/`,
`tools/` and `conformance/`. The catalogue only grows: operations and fields are added, never changed or removed. Run the checks from the
repository's root; the tests that apply operations need IfcOpenShell and are skipped without it:

```text
python -I tools/check_catalogue.py               the catalogue
python -I tools/operation_fields.py [--write]    the fields the core knows, from the catalogue
python -I tools/readme_facts.py [--write]        the numbers in this README
python -I tools/conformance.py [--write]         the conformance cases
python -I -m unittest discover -s tests          all tests
python tools/try_readme.py                       what this README says, from nothing (uses the network)
```

### Conformance cases

A case in `conformance/` is a base model, steps and the facts expected. Every copy of the core must give those facts, on any version
of IfcOpenShell. The four cases are a house (`provhuset`), its planning and costs (`planering`), a track and a road (`stretch`) and
a structure with its analysis model (`frame`). A case is a JSON file with these keys:

| Key | What it holds |
|---|---|
| `form`, `catalogue` | The catalogue's form, `dataspatium-tools/1`, and the version the case was written against. |
| `name`, `title`, `description` | The file's name without `.json`, its title and what it builds. |
| `base` | The arguments of `new_model()`. |
| `calls` | The steps as the AI tools take them, each `[tool, arguments]`. A client's validator must turn each into its step. |
| `steps` | The steps the core applies. |
| `made_with` | The versions of the core, IfcOpenShell and Python the facts were written with. |
| `facts` | What `facts()` gives after the steps. Lengths are metres and angles degrees; two numbers within 0.0015 are the same. |
| `changeset_id` | Optional. With it the facts also hold `global_ids`: each derived GlobalId as `[step, n, class, GlobalId]`. |

A derived GlobalId is the first 128 bits of the SHA-256 of `<changeset_id>:<step>:<n>` in UTF-8, with the version and variant bits of a
UUID version 8, compressed as IFC's GlobalId. Both numbers count from 1; step 0 is the work after the steps.

`--write` is for a change that is meant to change the facts. Use the oldest IfcOpenShell a copy of the core runs on, and say in the
commit what changed.

## Who uses it

- [Dataspatium](https://github.com/marwiss/Dataspatium), an app in the browser (try it at [client.opencdeserver.org](https://client.opencdeserver.org)), runs a copy of the core in Pyodide: its buttons,
  drawing tools and AI assistant all make steps of the catalogue.
- [Dataregium](https://github.com/marwiss/Dataregium), an OpenCDE server, installs this package and applies the same steps on the
  server.

## Licence

ifc-model-ops is licensed under the GNU Affero General Public License v3.0 or later ([LICENSE](LICENSE)), with the additional terms
below, given under section 7 of that licence. They are part of the licence of every copy and must be kept with it.

### Attribution (section 7 b)

Every work that contains ifc-model-ops or a part of it, modified or not, must show its users this attribution
([NOTICE](NOTICE)):

> Uses ifc-model-ops, https://github.com/marwiss/IFC-Model-Ops, licensed under AGPL-3.0-or-later.

- The link must be one that the user can follow or copy.
- The attribution must be shown where the users of the work read about it: in an About or credits view, on a licence page, in the
  Appropriate Legal Notices of an interactive user interface (section 0 of the licence), or, for a command-line program, in the
  output of its version or help option. A notice only in source code, in a repository or in files that the users do not see is not
  enough.
- A modified version also says that it is modified.

### Dataspatium

The copyright holder also lets [Dataspatium](https://github.com/marwiss/Dataspatium) use its copy of ifc-model-ops under
Dataspatium's own licence. The attribution above applies to Dataspatium as well.

IfcOpenShell, which the core uses, is a separate library under the LGPL-3.0 and is not part of this repository.
