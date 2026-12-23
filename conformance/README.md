# Conformance cases

A conformance case is a base model, steps and the facts expected. Every copy of the core must give those facts for those steps:
this repository's own tests, the browser client's wheel in Pyodide, the server's copy under pytest. The cases compare facts, not
the file's bytes, so they hold across versions of IfcOpenShell and across the order a version keeps the instances in.

The first case is **Provhuset**, the reference house (`provhuset.json`). It is a two-storey house of 10 by 8 metres on a made-up lot
near Lund, and it grows with the phases of the modelling: each phase is done when its part of the house can be built.

The second is **Planering** (`planering.json`): a small wall and floor with the time they are built in, what they cost, who answers for
them, a boiler without a shape, and the project's units, contexts and true north. Since 1.59.0 it also has two columns made in one step, a
glass wall whose grid is changed in place, and the calendar the schedule works by. Since 1.60.0 it
has a door moved to another wall and turned, a drawn room whose flooring and ceiling are fitted to it, the boiler's constituents and a
named part of a shape, and a stair of boards with a second flight, a row of columns changed in a group, the plan symbol of the door
and the finish of the walls of the room as well. Since 1.61.0 it has a spiral stair with its railing, a stair that winds through its turn, walls
on a presentation layer and a square tube with round corners. Since 1.62.0 it has a water pipe with a round bend, cut by a tee, a drawn
space, the frame of one of its walls, and a beam with a bent bar and stirrups.

The third is **Sträckan** (`stretch.json`, since 1.62.0): a track of line, transitions and arc with a profile and cant, its stations with a
jump, a ballast bed and a rail swept along it and two masts placed along it, a road whose line is changed in place, and beside them a
building of two rooms with their second-level space boundaries and two walls that are kept apart at their corner.

The fourth is **Stommen** (`frame.json`, since 1.63.0): a frame of two columns and a beam with a slab, and the same frame as it is analysed,
with its supports, a hinge, its load cases, a combination and loads of every kind, one node of it moved, the crew, the carpenters and the
timber its tasks take, and a requirement on the slab with its metrics.

## The form of a case

A case is a JSON file in this folder with these keys:

| Key | What it holds |
|---|---|
| `form` | The catalogue's form, `dataspatium-tools/1`. |
| `catalogue` | The version of `model-ops.json` the case was written against. |
| `name`, `title`, `description` | The case's file name without `.json`, its title and what it builds. |
| `base` | The arguments of the core's `new_model()`: a new model in metres with the Model context, its Body and Axis sub-contexts, a site and a building, without a storey. |
| `calls` | The steps as the AI tools take them, each `[tool, arguments]`. A client's validator must turn each call into its step. |
| `steps` | The operations as a change set holds them, in order, each a JSON object with the operation's name as `tool`. The core applies these. |
| `made_with` | The versions of the core, IfcOpenShell and Python the facts were written with. |
| `facts` | What the core's `facts()` gives for the model after the steps. |
| `changeset_id` | Optional: the change set's id, from which the core derives the GlobalIds the steps make (below). With it the facts also hold `global_ids`. |

The facts are the classes and how many of each, the storeys and the grid, the elements with their storey, type, material, quantities
and properties, the types, the materials with their category, properties and library references, the rooms with what bounds them,
the openings and what fills them, the classification, the documents referred to, the schedule with its tasks, the
costs and the parties (when there are any), the alignments with their parts, stations and what is placed along them, the analysis
models, the resources and the objectives (when there are any) and the place on earth. Lengths are metres, areas square metres, volumes cubic
metres and angles degrees, rounded to thousandths, and every list is sorted. Two numbers are the same when they lie within 0.0015 of
each other.

The GlobalIds of the base are random, and so are those of a change set without an id, so `facts()` leaves them out. A case with a
`changeset_id` is applied with `ChangeSet(model, changeset_id=…)`, and its facts add `global_ids`: each GlobalId the change set
derived, in the order it was made, as `[step, n, class, GlobalId]`. It is the n-th GlobalId of the step, both counted from 1, and
step 0 is the work after the steps (the walls' joins, the quantities and the space boundaries). The GlobalId is the first 128 bits
of the SHA-256 of `<changeset_id>:<step>:<n>` in UTF-8, with the version and variant bits of a UUID version 8 (RFC 9562),
compressed as IFC's GlobalId (`derived_global_id`). The same steps on the same base must give the same GlobalIds wherever they run.

## Running the cases

From the repository's root:

    python -I tools/conformance.py            check every case; apply it too when IfcOpenShell is installed
    python -I tools/conformance.py --write    apply every case and write its facts anew

`--write` is for a change to the core that is meant to change the facts. Write them with the oldest version of IfcOpenShell a copy
of the core runs on, and say in the commit what changed.

A client checks the same three things in its own tests:

1. **Its validator.** Each call, given to the client's check of the AI tools in order, gives the case's step, with the refs
   `new-1`, `new-2` … in the same order.
2. **Its core.** The steps, applied to the base by the client's copy of the core, give the case's facts.
3. **Its other entrances.** A script or a click that means the same steps gives the same calls.
