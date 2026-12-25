# ifc-model-ops

One catalogue of operations for building and changing IFC models, and one Python core that carries them out with IfcOpenShell,
for every program that models through them: buttons and the mouse, code and AI, in the browser and on a server.

- **The catalogue** (`model-ops.json`, form `dataspatium-tools/1`) names each operation with its version, its effect (reads,
  creates, changes, deletes or touches the project), the JSON schema of its arguments, its result, its errors and examples. It only
  grows: new operations and fields are added, nothing is changed.
- **The core** is a Python module without files or network: it takes a model and steps and gives back results and findings. It
  writes IFC the way the standard prescribes (IfcClassificationReference for classification, IfcRelDefinesByType for types,
  IfcMaterialLayerSetUsage for layers, Pset_*Common.Status for status, IfcMapConversion for georeferencing) and never in a
  property set of its own when IFC has a place for the thing.
- **New GlobalIds are derived**, not drawn at random: the same step of the same change set gives the same GlobalId wherever it
  runs, so a preview, a replayed recipe and a server agree.
- **Conformance cases** (a base model, steps and the facts expected) keep every copy of the core in step, across IfcOpenShell
  versions.

## Status

- **The catalogue** is `model-ops.json`, version 1.11.0, with the 16 operations of `dataspatium-tools/1` as
  [Dataspatium](https://github.com/marwiss/Dataspatium), the browser client, and [Dataregium](https://github.com/marwiss/Dataregium),
  the OpenCDE server, applied them when it began, `set_material` since 1.1.0, `remove_classification` since 1.2.0 `set_classification`'s `parents` since 1.3.0, its `materials` since 1.4.0 and its `profiles` since 1.18.0, `set_document` since 1.5.0, `append_type`, `update_type`, `change_type` and `purge_unused` since 1.6.0, `rotate_elements`, `mirror_elements`, `copy_elements` and `lift_type` since 1.7.0, `edit_fill_type` since 1.8.0, `create_element`'s IfcRamp and `ramp` since 1.9.0, `set_group` since 1.15.0, `set_approval` since 1.17.0, `create_dormer` since 1.19.0, `split_wall` and `merge_walls` since 1.22.0, `align_walls`, `extend_walls` and `create_footings` since 1.23.0, and `create_footings`'s `type` and footing types' `profile` since 1.24.0, and `extend_walls` to a roof and `create_wall`'s `base` since 1.25.0, and `change_class`, `define_pset_template` and `set_attributes` since 1.26.0, and `create_assembly`, `remove_assembly`, `array_elements` and `create_opening`'s `depth` since 1.27.0, and `create_coverings` since 1.28.0, and `create_slab_opening`, `define_type_from_element` and `create_separation_line` since 1.29.0, and `create_terrain`, `cut_terrain`, `create_building`, `create_existing_building`, `create_property_line` and `create_storeys_and_grid`'s `building` since 1.30.0, and `copy_building`, `cut_terrain`'s `slope`, `margin`, `within` and `keep` and `create_existing_building`'s `roof`, `mesh` and a named `building` since 1.31.0, and `remove_psets`, `tidy_owner_history`, `tidy_relations`, `purge_unused`'s ports and empty relationships and `set_material`'s `rename` and `description` since 1.32.0, and `create_drawing`, `update_drawing`, `remove_drawing` and `set_material_style` since 1.33.0, and `create_element`'s stair `rise`, `max_riser` and `end` and railing `sides` and `inset` along a stair, `create_slab`'s `slope` and `create_roof`'s `direction` and outlines followed since 1.34.0, and `set_status`, `create_phase`, `assign_phase` and `remove_phase` since 1.35.0, and `edit_type` since 1.36.0, and `compute_quantities` and `remove_properties` since 1.37.0, and `set_quantities` since 1.38.0, and `create_site`, `create_grid`, `edit_grid` and `create_building`'s `site` since 1.39.0, and `create_dimension` since 1.40.0, and `set_properties`' kinds of value, `materials` and `profiles` since 1.41.0, and `create_spatial` since 1.42.0, and `create_grid`'s `radial` and circular axes, `edit_grid`'s circular axes and `remove_psets`' and `remove_properties`' `materials` and `profiles` since 1.43.0, and `set_entity_attributes` since 1.44.0, and `add_to_assembly`, `create_group`, `create_port`, `connect_ports`, `create_slab`'s `part_of` and `create_element`'s IfcPlate, IfcBuildingElementPart and IfcMechanicalFastener since 1.45.0, and `normalize_georeference` since 1.46.0. Each operation has the schema of the operation in a change set, the schema of the AI tool's
  arguments beside it, the limits and value lists it is checked against, and examples made by running the client's own code.
- **The core** is `ifc_model_ops.py`: the change set (`ChangeSet`), the topology of the walls (`topology`) and the guard of the
  STEP ids, moved here from Dataspatium's `python/dataspatium.py`. It checks the catalogue's limits itself, so a client that skips
  the validator is held to them too. Dataspatium runs it in the browser (IfcOpenShell 0.9.1 in Pyodide), and Dataregium has a copy
  taken earlier (IfcOpenShell 0.9.0.post1).
- **The conformance cases** are in `conformance/`: a base model, steps and the facts expected, which every copy of the core must
  give on any version of IfcOpenShell. The first is Provhuset, the reference house: two storeys, typed walls, slabs, a gable roof,
  doors, windows, rooms, classification in two systems and a map conversion. The core makes the base (`new_model`) and the facts (`facts`).
- **Derived GlobalIds:** a change set with an id (`ChangeSet(model, changeset_id=…)`) gives each new GlobalId from the id, the
  step and the GlobalId's number in the step, so that the preview, a replay and the server give an element the same GlobalId; one
  the model holds already is refused. The formula is in `conformance/README.md` and is proposed to Dataregium as its ADR 0036.
- **What each step did in IFC** (1.3.0): `ChangeSet.step_log` holds one record per step, and one for the work after the steps
  (step 0): the rooted classes it made (objects, types, relationships, property sets) and the resources (geometry, placements,
  values), with counts, and the STEP ids of the elements it created, changed and deleted. A client shows it beside each step, so
  that a person can see the model being written the standard's way.
- **An owner history per change set** (1.4.0): with `ChangeSet(model, history={"application": {...}, "time": …})` what the change
  set made shares one IfcOwnerHistory ADDED, and each element it changed gets a MODIFIED copy of the history it had, with the
  creation date kept. The owning user names no person (the person "user" of the application's developer), so no personal data
  comes into the model. Without `history` nothing changes. Since 1.4.1 a file that has the application in another version keeps
  it, and the new one is identified with its version too, since IFC makes the application's identifier unique.
- **A material's facts** (1.5.0, catalogue 1.1.0): `set_material` gives the model's material of a name its category
  (IfcMaterial.Category), its density (Pset_MaterialCommon.MassDensity) and the entry of a library it stands for, such as a
  building product of a climate database: an IfcLibraryReference related to the material through an
  IfcExternalReferenceRelationship, which replaces the material's earlier reference of the same library. IFC 4.3 discourages
  IfcLibraryInformation for an address that names the version, so it is written there only when the address does not; IFC4 always
  writes it. The facts of the conformance cases name the materials with their category, properties and references.
- **Taking a class off** (1.6.0, catalogue 1.2.0): `remove_classification` takes a class of a named system off elements or
  types: the class with the code, else the class of the name, else every class of the system. Only what the element itself is
  associated with goes; a class its type gives stays with the type, which a note names. A relationship left without objects is
  removed, and so is a class nothing else has; the system stays, as the project's.
- **The spatial structure kept whole** (1.6.1): a class goes on elements, types and the spatial structure (the site, the building,
  the storeys and the spaces, as Praxi wants), never on a resource such as a material, and `assign` gives the spatial structure
  neither a storey nor a material and a type no storey, so no step can contain a storey in a storey.
- **A class in its hierarchy** (1.7.0, catalogue 1.3.0): `set_classification` takes `parents`, the classes above the class from the
  top of the system down, and hangs the class under them (IfcClassificationReference.ReferencedSource), each parent found by its code
  or made; taking a class off takes the classes above it that nothing else uses. IFC2X3 hangs references only under the system.
  The facts name each class that hangs under another (`class_parents`).
- **Installable** (1.7.1): `pyproject.toml` makes the repository a package, `ifc-model-ops`, with the module and the catalogue
  (installed as `ifc_model_ops.json` beside the module), which `ifc_model_ops.catalogue()` reads. It has no dependencies: install
  IfcOpenShell yourself (the core is tested with 0.9.0.post1 and 0.9.1). Lock a tag, for example with uv:

      uv add "ifc-model-ops @ git+https://github.com/marwiss/ifc-model-ops@v1.142.0"

  or with pip: `pip install "ifc-model-ops @ git+https://github.com/marwiss/ifc-model-ops@v1.142.0"`. The licence's attribution
  (below) applies to every program that installs it.
- **A material's class** (1.8.0, catalogue 1.4.0): `set_classification` and `remove_classification` take `materials`, the names
  of the model's materials, beside `ids` or instead of them. IfcRelAssociatesClassification relates no resource, and
  IfcMaterialClassificationRelationship is deprecated since IFC4, so the class goes on every material of each name through an
  IfcExternalReferenceRelationship from the same IfcClassificationReference; taking it off removes a relationship left without
  materials and a class nothing else has. IFC2X3 has no place for a material's class, which a note says. The facts name a
  material's class among the classification's objects as `IfcMaterial <name>`.
- **A document outside the model** (1.9.0, catalogue 1.5.0): `set_document` refers elements, types or the spatial structure to a
  document that stays outside the model, such as the detailed plan an IfcSite lies in: an IfcDocumentReference with its address
  (Location), its identity in its register (Identification; ItemReference in IFC2X3), its name and description, related by an
  IfcRelAssociatesDocument. The model's reference of the same identification, else location, else name, is changed in place, and
  `remove` takes it off the elements given; a reference on nothing goes. The STEP id guard is never touched. The facts list the
  documents referred to, with what refers to them, when there are any.
- **Types from libraries** (1.10.0, catalogue 1.6.0): a library is an IFC file of types (an IfcProjectLibrary, or any model)
  that the program applying the change set opens and gives it (`ChangeSet(model, libraries={name: {file, uri, name, version,
  date}})`, or a function from a name to that); the core reads no file and no network. `append_type` copies a library's type into
  the model with its property sets, material, layers and representation maps (IfcOpenShell's `append_asset`), keeping its
  GlobalId, and writes its origin as an IfcLibraryReference (Location the library's address, Identification the type's GlobalId)
  related by an IfcRelAssociatesLibrary; owner histories, people and organisations of the library are not copied. `update_type`
  makes the model's type as the library's of the same GlobalId is now, in place: attributes, property sets and material, the
  occurrences' layer set usages moved to the new layers with their offset kept in proportion, and walls and slabs made anew to the
  new thickness; representation maps are kept, which a note says. `change_type` gives occurrences another type of their class
  (walls and slabs through `edit_element`; doors and windows, whose shape is their type's, take another with `swap_fill`). `purge_unused`, with
  `confirm`, removes types without occurrences that no library declares, then material sets, materials and profiles nothing uses.
- **Turning, mirroring and copying, and lifting a type** (1.11.0, catalogue 1.7.0): `rotate_elements` turns elements about a
  vertical line, as `transform_elements` moves them, with what goes along, the joins made anew and the spaces fitted.
  `mirror_elements` mirrors them in place across a line: a wall then runs from the mirror image of its end to that of its start,
  so that its layers lie on the mirrored side, with its openings where their mirror images lie; slabs and spaces get their
  outlines mirrored, and any other element is turned to lie as its mirror image would, with a note, since its shape is not
  mirrored (doors and windows keep their types). `copy_elements` copies elements with new GlobalIds (IfcOpenShell's
  `copy_class` with a copy of the shape): a wall with its openings, doors and windows, a whole with its parts, a door with its
  opening in the same wall; each element given gets a ref to its copy, and the connections are made anew. `lift_type` copies a
  type of another model into a library of types, keeping its GlobalId, declared to the library's IfcProjectLibrary and without
  an origin, so that the model it came from can take later versions of it with `update_type`.
- **A door's and a window's lining and panels** (1.12.0, catalogue 1.8.0): `edit_fill_type` changes a door type's operation or a
  window type's partitioning, the lining's depth and thickness and the panels' or frames' depth in place, keeping its GlobalId. The
  type's geometry is made anew in its Body representation map, so the doors and windows that map it change with it, its lining and
  panel properties are written anew (the standard sets in IFC 4.3), and the doors and windows stay flush with their wall's face.
  `ChangeSet.fill_type_facts` reads what a client shows of them.
- **Libraries in IFC2X3** (1.12.1): `append_type` and `update_type` write a type's origin in IFC2X3's own form, an
  IfcLibraryReference with Location, ItemReference and Name listed by its IfcLibraryInformation (LibraryReference, the date an
  IfcCalendarDate), and `purge_unused` skips the material sets IFC2X3 does not have.
- **Ramps** (1.13.0, catalogue 1.9.0): `create_element` makes an IfcRamp, a straight ramp of one sloped IfcRampFlight with
  `ramp` {length, rise, width, thickness, landing}, its slope and clear width in Pset_RampFlightCommon, its volumes in
  Qto_RampFlightBaseQuantities and a landing at the top as a stair's. The core states the slope; whether it is allowed is for the
  checks.
- **Sections** (1.14.0, catalogue 1.10.0): `create_element`'s shape can be IFC's own parameterized profile, an I, L, U or T
  shape or a rectangular or round tube (`profile` i, l, u, t, rectangle_hollow or circle_hollow, with `wall`, `flange`,
  `fillet` and `section`, the designation as ProfileName). The sizes are given; the core looks up no tables. Columns, beams and
  members get their base quantities from the profile's own area and outline.
- **The profile on the type** (1.15.0, catalogue 1.11.0): `define_type` gives a column or beam type its profile as an
  IfcMaterialProfileSet (IFC4 and later), and `create_element` with `shape.profile` `type` extrudes the element from that same
  profile, with an IfcMaterialProfileSetUsage and its 'Axis'.
- **Railings along an edge** (1.16.0, catalogue 1.12.0): `create_element` makes an IfcRailing along a path of points in the
  storey's plane (`railing`: path, height, rail, spacing, panel), such as a balcony's edge, closed when the path ends on its first
  point: a top rail, posts at every point and between them, and a panel if asked for, in one body, with the path as its 'Axis',
  Pset_RailingCommon.Height and Qto_RailingBaseQuantities.Length.
- **Stairs that turn** (1.17.0, catalogue 1.13.0): `create_element`'s `stair` takes `turn` (left or right) and `first`, the risers
  before the turn, for a quarter-turn stair (QUARTER_TURN_STAIR) of two flights with a square landing between them.
- **Roofs of two pitches** (1.18.0, catalogue 1.14.0): `create_roof`'s shape can be gambrel (two sides, gable ends) or mansard
  (four sides, hipped), with a steep lower face at `lower_pitch` up to the break, `break` metres in from the eaves, and a gentler
  upper face at `pitch` above it. `edit_element` changes the pitches, the break, the overhang and the outline too (below).
- **Zones and systems** (1.19.0, catalogue 1.15.0): `set_group` groups spaces into a zone (IfcZone), such as a flat or a fire
  compartment, or elements into a system: an IfcDistributionSystem or IfcBuildingSystem by `predefined_type`, else an IfcSystem,
  serving the buildings its members stand in. A second call with the same name adds members; `remove` takes them out again.
- **A type's rectangle or circle named** (1.19.1): `define_type`'s profile names an IfcRectangleProfileDef or IfcCircleProfileDef
  by its `section`, such as L40 90x225, when one is given, as it does a section's, and by the type's name otherwise.
- **Stairs that turn back** (1.20.0, catalogue 1.16.0): `stair.angle` 180 with `turn` makes a half-turn stair (HALF_TURN_STAIR): the
  landing spans both flights, and the second flight rises from it back beside the first on its left or right.
- **Approvals** (1.21.0, catalogue 1.17.0): `set_approval` relates objects, such as the zone of a control area, to an IfcApproval
  with its status, level (such as a maturity level) and date, by an IfcRelAssociatesApproval; the approval of the identifier, or
  else of the name, is changed in place, and `remove` takes objects out of it again. No person is written. A refused `set_group`
  no longer leaves its new group behind.
- **Profiles classified** (1.22.0, catalogue 1.18.0): `set_classification` and `remove_classification` take `profiles`, the names
  (ProfileName) of the model's profiles, whose class goes through the same IfcExternalReferenceRelationship as a material's.
- **Dormers** (1.23.0, catalogue 1.19.0): `create_dormer` puts a gable or shed dormer on a face of a gable, hip or shed roof, as an
  IfcRoof aggregated into the roof (IFC 4.3's "other included roofs, such as dormers") with its own roof slabs and its front and
  cheek walls as its parts, all placed in the dormer and the dormer in the roof; an IfcOpeningElement voids the face's slab, and a
  window can fill the front wall. The parts are not contained in the storey, so its walls stay those the plan reads.
- **Transoms of their own** (1.24.0, catalogue 1.20.0): `define_type` for a curtain wall takes `transom_width` and
  `transom_depth`. When they differ from the mullions', the type gets a second IfcMemberType MULLION of its name with ElementType
  TRANSOM and its own profile, which types the transoms; the rows are spaced by the transoms' width, and a later change set finds
  the transom type in the file by its ElementType.
- **Reference designations** (1.25.0, catalogue 1.21.0): `set_reference_designation` writes an IEC 81346 reference designation
  (such as `=A1-UAA001`) in the Tag of elements and types, where Praxi places it; a designation of another form is refused, null
  clears the Tag, and a designation given to more than one object is noted.
- **Licensed systems unnamed** (1.25.1, catalogue 1.21.1): the tool text and the refusal of `set_reference_designation` name no
  classification system that needs a licence; the form of a designation is checked as before.
- **Split and merge walls** (1.26.0, catalogue 1.22.0): `split_wall` splits a wall at a distance from its start into the wall,
  which keeps its GlobalId, and a new one with its type, material, properties and classes; `merge_walls` merges two walls that
  meet end to end on one line into the first. Openings move to the wall they lie in, with their doors and windows, keeping their
  place and GlobalIds; an opening across the split, and walls that differ or run opposite ways, are refused.
- **Align, extend and footings** (1.27.0, catalogue 1.23.0): `align_walls` moves walls across their axes so that their face on
  the left or right of a parallel wall, or their centre, lines up with that wall's; `extend_walls` takes walls up to the underside
  of a slab above them and connects each to it with an IfcRelConnectsElements; `create_footings` puts an IfcFooting STRIP_FOOTING
  under each wall given, centred under it with its top at the wall's base.
- **Typed and joined footings** (1.28.0, catalogue 1.24.0): `define_type` gives a footing type a rectangular profile, and
  `create_footings` takes such a type: the footings are typed, their width and depth are the profile's, and their bodies are the
  profile swept along the walls with an IfcMaterialProfileSetUsage and an Axis. Footings of one step whose walls meet are joined
  as walls are, square at the corners and at the side of a wall across, each joint with an IfcRelConnectsPathElements.
- **Walls up to a roof** (1.29.0, catalogue 1.25.0): `extend_walls` takes a roof of `create_roof`, or one of its roof slabs: each
  wall reaches the highest point of the roof's underside over it and is clipped along the faces below that, as IFC clips a body
  (IfcBooleanClippingResult with an IfcHalfSpaceSolid per face), and is connected to the IfcRoof. Moved, mirrored, split or
  merged, it is fitted under the roof again; given another height or drawn longer or shorter, it keeps the roof's cut (1.118.0); `edit_element` with `uncut` takes the cut and the roof's connection off.
  `create_wall` takes `base`, the wall's underside above or below its storey, as a basement wall that stands on the underside
  of the slab whose top is the storey.
- **Class, templates and attributes** (1.30.0, catalogue 1.26.0): `change_class` gives building elements another class of
  IfcElement in place, such as a proxy made a door (USERDEFINED with `object_type`), keeping their STEP ids, GlobalIds and every
  relationship. An occurrence takes only a type of its own class (IFC 4.3's CorrectTypeAssigned), so a type whose every element
  the step names changes its class with them, keeping its ids; with others the step is refused. `detach` takes the elements
  off it instead, and the type stays as it is, also when it is left without elements (since 1.100.0). The standard sets IFC does not apply to the new class (by their templates' ApplicableEntity) are taken off: a property
  goes to the new class's set of the same property, such as Reference and Status from Pset_BuildingElementProxyCommon to
  Pset_DoorCommon, and the rest and the old quantity sets are left out with a note naming their values; sets of the model's own
  stay. `define_pset_template` defines a property set of the project's own, an IfcPropertySetTemplate with
  IfcSimplePropertyTemplates (measure, and an enumeration for a list of values), declared in the IfcProjectLibrary by an
  IfcRelDeclares; `set_properties` checks a set of its name against it, on the classes it applies to, and relates the set to it by
  an IfcRelDefinesByTemplate. Pset_ and Qto_ stay buildingSMART's. `set_attributes` sets Name, Description, LongName, ObjectType
  and Tag, each object its own, as a table brought back by GlobalId gives them.
- **Assemblies, rows and recesses** (1.31.0, catalogue 1.27.0): `create_assembly` groups elements of one storey into an
  IfcElementAssembly, such as a floor's joists and sheathing: it aggregates them by an IfcRelAggregates and is contained in their
  storey while they no longer are, as IFC prescribes, and their placements become relative to its, so nothing moves; `type_name`
  gives alike assemblies one IfcElementAssemblyType. `remove_assembly` dissolves one again. `array_elements` repeats elements along
  a line as ordinary copies of copy_elements, with their own GlobalIds, type and material usage, optionally as parts of an
  assembly; nothing records the row, since IFC has no place for it and the core writes no property set of its own.
  `create_opening` with `depth` cuts a recess, an IfcOpeningElement RECESS from one face of the wall and not through it, which
  takes its volume and not its side area from the wall's net quantities. A copy's body is swept from the same profile as the
  original's where a material profile set holds it.
- **Rooms and coverings** (1.32.0, catalogue 1.28.0): `create_coverings` makes an IfcCovering for each space or wall given:
  FLOORING on a room's floor and CEILING under its ceiling (at `height` above the floor, else under the lowest slab above), from
  the space's own outline less the footprints of its storey's walls, so that they reach the walls' faces; CLADDING on a wall's
  outer face, the side away from its storey's rooms or the `side` given, with holes where its openings go through and round the
  corners once. A covering type (`type`) gives the thickness and its layers as an IfcMaterialLayerSetUsage from the exposed face;
  `thickness` serves without one. The covering covers its host as IFC prescribes: in IFC4 and later contained in the space or a
  part of the wall it clads, since IfcRelCoversSpaces and IfcRelCoversBldgElements are deprecated there (rule IFC102), and in
  IFC2X3 contained in the storey with those relationships; each gets Qto_CoveringBaseQuantities, and `delete_elements` takes a
  space's or a wall's coverings with it. A room's own properties (Pset_SpaceCoveringRequirements,
  Pset_SpaceOccupancyRequirements, Pset_SpaceCommon) are set with `set_properties`. Walls that are parts of an assembly in a
  storey count as the storey's walls again, for the topology, the joins, IsExternal and the spaces.
- **Openings in slabs and roofs** (1.33.0, catalogue 1.29.0): `create_slab_opening` cuts an opening through a slab or a roof's
  slab, such as a stairwell, or a recess into it from its top or underside (`depth`, `side`), as an IfcOpeningElement OPENING or
  RECESS that voids the slab by an IfcRelVoidsElement and is placed in it: an `outline` in the storey's plane, or a rectangle from
  `at`, projected straight down onto the slab and extruded at right angles to its faces, so that it goes square through a roof's
  slope. The slab's net area loses an opening through it and its net volume recesses too; the opening keeps its place in the plan
  when `edit_element` changes the slab or the roof, is mirrored and copied with the slab, and goes with it.
  `define_type_from_element` makes a type of an element without one, of the type class IFC gives its class and with its
  PredefinedType: its representations become the type's representation maps in its own coordinates, which it then maps by an
  IfcMappedItem, keeping its GlobalId and STEP id, its material becomes the type's (a layer or profile set usage stays the
  element's, with its shape, and the type gets the set), an IfcRelDefinesByType relates them and an IfcRelDeclares declares the
  type to the project (IFC4 and later). Copies of the element are then occurrences of the type.
  `create_separation_line` draws a room separation line, an IfcVirtualElement (BOUNDARY in IFC 4.3) with the line as its 'Axis',
  which the topology and `create_spaces` read as a wall of no thickness: it closes or divides rooms, and the spaces get a virtual
  first-level boundary to it. `copy_elements` takes `angle` and `about` too, turning the copies about a point before they are
  moved, as `rotate_elements` turns. `create_coverings` clads between two levels (`base`, `top`), such as a sheet metal band at a
  basement wall's top, joins the change set's walls before it reads them, and stops a cladding where another wall stands in front.
  `create_spaces` draws a space to the walls' inner faces, not their axes, and measures its quantities there (its GrossFloorArea
  is now its NetFloorArea), as IFC defines a space.
  `create_coverings` also lays INSULATION or a MEMBRANE on a slab's top or underside, a roof's slab too.
- **The site and its terrain** (1.34.0, catalogue 1.30.0): `create_terrain` makes the ground of the site, an IfcGeographicElement
  TERRAIN contained in the IfcSite, from a grid of heights such as a 1 m height model (`grid`: origin, step, rows, null where there
  is no height) or from points with triangles, in the project's coordinates: an IfcTriangulatedIrregularNetwork in IFC 4.3 and an
  IfcTriangulatedFaceSet in IFC4, within the catalogue's limits (`max_terrain_points`, `max_terrain_triangles`); IFC2X3 has neither
  and is refused. `cut_terrain` cuts it under a building's footprint in place: the triangles the outline crosses are split along
  it and the surface stays closed, and the ground inside is taken away (flagged -2, a void, in IFC 4.3; left out in IFC4) or laid
  flat at a `level`.
  `create_building` adds a building of its own on the site, such as a second house or a garage: an IfcBuilding aggregated in the
  IfcSite, placed and turned in the project's coordinates, which `create_storeys_and_grid`'s `building` gives storeys; what is drawn
  in their planes stands and turns with the building. Storeys of two buildings may share a name, and an operation then names one as
  building/storey (`House B/Plan 1`) or by its GlobalId; the name alone is refused.
  `create_existing_building` adds a building that stands already, such as a neighbour's house or a shed to be demolished, as a
  simple volume from a footprint and a height or a top, standing on the terrain unless a base is given: an IfcBuildingElementProxy
  with its status (EXISTING unless given) in Pset_BuildingElementProxyCommon.Status, in an IfcBuilding of its own name, or in the
  site itself.
  `create_property_line` draws the plot's boundary (closed) or a setback line (open) as an IfcAnnotation in the IfcSite, SURVEY in
  IFC 4.3 with ObjectType PROPERTYLINE or SETBACK, a Curve2D in the Plan context's Annotation sub-context, and writes the property's
  designation in the site's Pset_LandRegistration.LandID; the IfcSite itself keeps no shape, which buildingSMART's rule SPS008
  asks of it although IFC's text of IfcSite names a FootPrint.
- **More of the site** (1.35.0, catalogue 1.31.0): `cut_terrain`'s `slope` (rise over run, at most 10) or `margin` (metres) shape
  the ground round a `level`: the outline offset outward is cut into the surface as a line of it, and each point in the band gets its
  height by its distance from the outline, rising or falling from the level at the slope until it meets the ground, or in a straight
  line from the level to the ground at the band's edge. `within` (a closed outline, such as the plot's boundary) ends the band at
  that line and leaves the ground beyond it as it is, and `keep` (closed outlines, such as pads that earlier cuts laid flat) leaves
  the ground inside them as it is. The surface stays closed and keeps its GlobalId, and no cut leaves a triangle thinner than
  `create_terrain` takes.
  `create_existing_building`'s `roof` (`shape` flat, gable or hip, `eaves`, `ridge_along` long or short) draws the walls to the
  eaves and the roof up to the top, the ridge along the longer or the shorter side of the footprint's smallest enclosing rectangle,
  as an extrusion clipped by the roof's faces; only for (nearly) rectangular footprints. Its `mesh` (points in metres and triangles)
  gives any other volume as a closed IfcTriangulatedFaceSet (an IfcFacetedBrep in IFC2X3), turned outward, and an open mesh is
  refused. Its `building` may name a building the model has, to add another volume to it.
  `copy_building` copies a building to another place on the site, placed and turned as `create_building` places one, optionally
  mirrored in its own y axis: a new IfcBuilding with copies of its storeys (the same names) and of everything in them, walls with
  their openings, doors and windows, slabs, roofs, coverings, spaces and assemblies with their parts; types and materials are shared.
  Mirrored, every copy is its original's exact mirror image: placed in the mirror image of its frame, its shape mirrored item by
  item (or mapped through a mirroring IfcCartesianTransformationOperator3D where an item has another form), so a wall keeps
  `create_wall`'s form with its layers on the mirrored side, doors and windows with or without a type open the other way, and the
  parts of assemblies, coverings and spaces lie where their mirror images lie.
- **Tidying what another program wrote** (1.36.0, catalogue 1.32.0): the fixes a check of a model's faults can propose, such as
  those of files written by a modelling program that keeps its own records. `remove_psets` takes property sets of given names off
  the objects and types named, or off every object and type that has one, such as a program's own set once what it held is written
  the standard's way; a set nothing else has goes with its properties, and a standard set (Pset_, Qto_) is taken only off objects
  named. `tidy_owner_history` merges owner histories, applications, people, organisations, roles and addresses that are alike in
  every attribute, makes the applications keep IfcApplication's rules UR1 and UR2 (one of the same identifier and version; another
  version of an identifier identified with its version, as the change set's own is), and with `anonymise` makes every person the
  neutral user the core writes itself (Identification `user`, FamilyName `User`, which IfcPerson's rule IdentifiablePerson takes)
  without addresses; organisations stay. Every change keeps its owner history, since it records who changed what and when: only
  alike ones merge, and none is dropped although IFC4 makes it optional. `tidy_relations` takes a part of an element out of a
  spatial container of its own, since IFC keeps a part in its storey through its whole alone. `purge_unused` also removes
  distribution ports that nothing nests or connects and relationships that relate no object, and `set_material`'s `rename` and
  `description` move a specification out of a material's name into IfcMaterial.Description. A door or window whose type states its
  hand (SINGLE_SWING_LEFT, DOUBLE_SWING_LEFT, SLIDING_TO_LEFT and the like), mirrored by `mirror_elements` or by `copy_building`'s
  `mirror`, now takes a type of the other hand: a copy of its type, named with Left and Right swapped where its name says one and
  with " (mirrored)" after it otherwise (a type mirrored back is found again), stating the other hand, with its panels' positions
  swapped and its shape mirrored item by item, made once; the door maps that shape as it mapped its type's and is its original's
  exact mirror image. A type whose shape holds an item the core does not mirror stays, with a note, as before.
- **Drawings stored IFC's way** (1.37.0, catalogue 1.33.0): a plan, section or elevation that a program draws from the model lives
  in the model as IFC provides for it, as Bonsai stores one but without its EPset_Drawing. `create_drawing` makes an IfcAnnotation
  of ObjectType DRAWING (USERDEFINED in IFC 4.3) whose placement is the camera (its x the drawing's right, its z toward the viewer)
  and whose 'Box' representation is the view volume, an IfcBoundingBox from the cut plane (near) to the depth seen (far), in the
  Annotation sub-context of the model context whose TargetView is the view (PLAN_VIEW, SECTION_VIEW, ELEVATION_VIEW or
  REFLECTED_PLAN_VIEW) and whose TargetScale is the scale, one for each view and scale. An IfcGroup of ObjectType DRAWING groups
  it with its labels (IfcAnnotation TEXT with an IfcTextLiteralWithExtent in the same sub-context, assigned to the element each
  names by an IfcRelAssignsToProduct) and with the elements it shows, only where that selection differs from what lies in the
  volume. The drawing as a document is an IfcDocumentInformation (Scope DRAWING) with an IfcDocumentReference associated with
  the annotation, and a sheet is an IfcDocumentInformation (Scope SHEET, with revision and status) relating the drawings' documents
  on it by an IfcDocumentInformationRelationship. `update_drawing` changes it in place, keeping its GlobalIds, and
  `remove_drawing` removes it with what is its own; `ChangeSet.drawing_facts` reads a drawing of this form back as
  `create_drawing` takes it. `set_material_style` gives a material how a drawing draws its cut: an
  IfcMaterialDefinitionRepresentation with an IfcCurveStyle and an IfcFillAreaStyle of hatching and colour, of draughting
  (millimetres on the sheet), in every view or in one view's and scale's sub-context. IFC2X3 is refused for all four.
  `delete_elements` refuses a drawing, a copied element joins none of its original's drawings, and `copy_building` copies no
  drawing, a view of the original. And `set_properties` now keeps a Status or LoadBearing it writes on an element whose create
  step gave another, which the end of the change set wrote over before; it writes Status as IFC's enumeration
  (PEnum_ElementStatus) as it did.
- **More shapes and building parts** (1.38.0, catalogue 1.34.0), from a study of what a modelling program offers. A stair is
  found from its rise: `create_element`'s `stair` takes `rise` (null: up to the storey above), `max_riser` (the fewest risers no
  higher, default 0.18 m) and `end` (a straight stair from `at` to there, its treads sharing the run), with `risers`,
  `riser_height` and `tread_length` now null when found; a tread without `end` takes Blondel's 2R + G = 0.63 m. The stair gets
  IFC's Pset_StairCommon (risers, treads, riser height, tread length and, in IFC4 and later, the waist), its flights their
  waist too, and a note states the risers, treads, rise, run, 2R + G and pitch for the checks, which `ChangeSet.stair_facts`
  reads back. A railing `part_of` a stair with `path` null follows the stair on its left, right or both `sides`, `inset` in from
  the flights' sides: a round rail swept along each run (IfcSweptDiskSolidPolygonal; IfcSweptDiskSolid in IFC2X3), its top at the
  height above the nosings' line on the flights and above the landings round their outer edges, straight across the inner corner
  of a turn, with posts standing on the treads and landings and panels if asked for; Pset_RailingCommon has its Height and
  Diameter, and Qto_RailingBaseQuantities its length along the slope. `create_slab`'s `slope` (`direction`, `angle` or `rise`,
  `at`) makes a slab whose top slopes, such as a ramp or a terrace with a fall: drawn in the sloping plane and extruded straight
  down, so that its edges stay plumb and its layers lie down from its top; `mirror_elements` mirrors it exactly with its openings,
  and `edit_element` changed only its name until 1.57.0. `create_roof` follows an outline that is not a rectangle along x and y, which it
  replaced by its bounding box before: flat and shed roofs over any outline that does not cross itself, gable and hip roofs over a
  convex one (a hip roof's faces where each side is the nearest, the straight skeleton of a convex outline), the overhang widening
  the whole outline; `direction` turns a gable's ridge or a shed's fall any way. A gable or hip roof over an outline that is not
  convex, and gambrel and mansard roofs, still cover the bounding box, with a note; `edit_element` only lifted a roof over an
  outline until 1.57.0, and `extend_walls` takes walls up under it. IFC4X3, IFC4 and IFC2X3 all take the four, and the examples' handrail of
  Stair 1 is now its part, as meant (it named the beam). Curtain walls were there already (`create_element`'s IfcCurtainWall);
  curved walls are left for later, since every tool that reads a wall reads a straight axis.
- **Renovation: status and phases** (1.39.0, catalogue 1.35.0), what stands, what is built and what is taken down, and when.
  `set_status` marks elements NEW, EXISTING, DEMOLISH, TEMPORARY, OTHER, NOTKNOWN or UNSET (PEnum_ElementStatus) in each one's own
  common set, whichever its class has: from its class up through its superclasses, the first Pset_<Class>Common, else
  Pset_<Class>TypeCommon (where IFC keeps it for distribution elements and furniture), whose template has Status, as Dataspatium's
  report looks for it. Walls, doors, slabs, columns and proxies are marked in one step, which `set_properties` needed a step per set
  for; a type, a class without such a set (a space, a storey) and IFC2X3, whose common sets have no Status, are refused. A phase is
  an IfcTask as IFC4 and later hold one: `create_phase` makes it with its name, identification, PredefinedType (IfcTaskTypeEnum:
  DEMOLITION, CONSTRUCTION, RENOVATION ...) and its days as an IfcTaskTime, a root task of an IfcWorkSchedule PLANNED by an
  IfcRelAssignsToControl (the schedule made and declared to the IfcProject by an IfcRelDeclares when the model has none of the
  name, its start and finish spanning its phases), and following another phase by an IfcRelSequence FINISH_START. `assign_phase`
  gives it the elements it builds or takes down by one IfcRelAssignsToProcess, the relationship of the objects a process operates
  on; an element may be in two phases. `remove_phase` removes a phase with its time, sequences, assignments and the tasks another
  program nested in it, and a schedule left without phases. `ChangeSet.phase_facts` reads the schedules, the phases (with the
  elements Bonsai assigns as a task's outputs too) and each element's status and phases, so that a program can draw a phase.
  `delete_elements` refuses a phase and leaves no empty assignment, and a copied element is in its original's phases, as it has
  its status. No IfcWorkPlan is written: the schedule declared to the project is enough, and a plan of schedules is for later.
  IFC2X3 is refused for the phases, whose tasks have neither PredefinedType nor IfcTaskTime there.
- **A command line and an MCP server** (1.40.0): `ifc-model-ops` lists, describes, checks and applies operations on a file,
  and `ifc-model-ops-mcp` gives local AI agents the same over stdio, with errors as `{code, message, step, field, hint}`; see
  "Command line and MCP server" below. The core is unchanged.
- **Space boundaries kept where they stay** (1.40.1): when a change set bounds a space anew (a wall made in it or moved beside it),
  a boundary whose face is as it was keeps its IfcConnectionSurfaceGeometry, so that two versions made on the same base that
  both change the room merge without a conflict on every face of the space.
- **Walls drawn by Bonsai** (1.41.0): `edit_element`, `split_wall`, `merge_walls`, `align_walls`, `extend_walls` and
  `mirror_elements` take a wall whose body is one upright extrusion of a closed outline of four corners with its two faces along
  its axis and square or mitred ends, as Bonsai draws one. Until 1.57.0 the wall they changed got create_wall's
  rectangle first, so that its mitred ends became square; since then a mitre stays (below);
  `get_parameters` reads such a wall's measures without changing it, and a wall it aligns others with stays as drawn. A body of
  another form is refused as before.
- **Openings drawn by Bonsai** (1.42.0): those tools also take such a wall with openings of Bonsai's form (a body of another form
  than create_opening's box, such as an IfcMappedItem of an extrusion or a face set, placed in the wall) and their doors and
  windows: moved with the wall or its ends as create_opening's are, by the bounds of their corners, with their bodies as drawn;
  `split_wall` gives each the part it lies on. A new thickness is taken only when each such opening reaches through it already,
  a mirror only when each is its own mirror image along the wall, and an opening that would reach beyond the wall is refused.
- **A type's layers edited** (1.43.0, catalogue 1.36.0): `edit_type` changes a wall, slab, roof or covering type (any type whose
  material is an IfcMaterialLayerSet) in place, as Bonsai edits one: its `name`, its `predefined_type` and its `layers`, the full new
  list in `define_type`'s form and order, written into the type's own IfcMaterialLayerSet (its first layers keep their entities,
  materials are found or made by name). The GlobalId and the set stay. When the thickness changes, every element whose
  IfcMaterialLayerSetUsage uses the set is fitted to it, and its usage keeps the layers' place about the reference line or plane
  (OffsetFromReferenceLine in proportion, DirectionSense as it is: a centred wall stays centred, a wall Bonsai drew from one face
  keeps that face), a covering the face of its last layer, the one against what it covers. Walls go through `edit_element`'s
  thickness (Bonsai's squared first, their openings by 1.42.0's rule, `create_opening`'s following), slabs of `create_slab`'s form
  through its own, and roof slabs, coverings and slabs of other programs by their extrusions, whose openings must reach through the
  new body already. Every element is checked before anything changes: one that cannot take the thickness refuses the step, named
  with the reason, and the model stays as it was. An element of the type without a usage of its layers keeps its body, with a note;
  a layer set shared with another type, a door or window type (`edit_fill_type`) and a slab type made a roof type are refused.
  The wall tools also take a wall whose Axis ends up to 10 micrometres off its x (1e-6 m before), as Bonsai leaves some.
- **Outlines closed cleanly** (1.43.1): every closed outline the core writes (rooms, coverings, slabs, their space boundaries) makes
  corners closer than 0.1 mm one corner and leaves out a spike, a corner the outline goes out to and comes back from. Rooms found
  between walls of other programs that meet a few micrometres apart repeated a corner and reached out to a wall's corner (bSI rules
  GEM111 and SWE001).
- **Quantities on the geometry, and properties taken out** (1.44.0, catalogue 1.37.0): `compute_quantities` measures the base
  quantities (Qto_…BaseQuantities) of the elements and spaces of `ids`, or of the whole model, on their geometry with ifc5d,
  IfcOpenShell's quantity take-off (LGPL-3.0-or-later, installed by the host beside IfcOpenShell: `pip install ifc5d`), as
  Bonsai's Calculate quantities does, and writes them in each element's own set. `remove_properties` takes properties or
  quantities of the names out of the set an object or type has of its own, a shared set first made its own and a set left empty
  removed. A template's Q_NUMBER is written as an IfcQuantityNumber (IFC4X3), no longer as a length.
- **Quantities of one's own method** (1.45.0, catalogue 1.38.0): the base quantities (Qto_…, MethodOfMeasurement BaseQuantities)
  are the geometry's and are measured; `set_quantities` writes quantities of a method of measurement of the person's own (an area
  after SS 21054:2020, say) in a quantity set of its own, with that MethodOfMeasurement, and neither `compute_quantities` nor the
  core's own base quantities measure over a set of another method.
- **Sites and grids of their own** (1.46.0, catalogue 1.39.0), made where IFC allows them: `create_site` adds an IfcSite to the
  IfcProject, placed and turned in the project's coordinates as `create_building` places a building, and `create_building`'s `site`
  names the site a building goes into (null: the first, as before). `create_grid` adds an IfcGrid contained in a site, a building or
  a storey, never directly in the project (buildingSMART's rule SPS007), and referenced in the other storeys it applies to
  (IfcRelReferencedInSpatialStructure); its axes are a rectangular system as `create_storeys_and_grid` draws one, or U and V axes
  given one by one (`u_axes`, `v_axes`, at most `max_grid_axes` each), in the grid's own plane, placed and turned in the
  container's. `edit_grid` moves, renames, adds and removes a grid's axes in place, keeping the IfcGridAxis of every axis that stays,
  so that elements placed on it by an IfcGridPlacement stay on it and move with it; an axis they stand on is not removed. Every grid
  the core writes, `create_storeys_and_grid`'s too, now has a FootPrint (an IfcGeometricCurveSet of its axes' own curves) that
  viewers draw, and PredefinedType RECTANGULAR where it is one (IFC4 and later). `copy_building` places a copy in its original's
  site.
- **Measurements kept as dimensions** (1.47.0, catalogue 1.40.0): `create_dimension` writes a measurement, such as one taken in a
  plan or in 3D, into the model as a dimension other programs draw, as Bonsai writes one: an IfcAnnotation with ObjectType
  DIMENSION (and PredefinedType DIMENSION in IFC 4.3) contained in a site, a building or a storey, never the project, placed at its
  first point. Its points (2 to `max_dimension_points`, in the project's coordinates, each at least 1 mm from the one before) make
  a polyline in an IfcGeometricCurveSet, an IfcIndexedPolyCurve (IfcPolyline in IFC2X3): 2D in the Plan context's Annotation
  sub-context (Annotation2D) when they lie at one height, else 3D in the Model context's (GeometricSet). `delete_elements` removes it.
- **Every kind of property, on materials and profiles too** (1.48.0, catalogue 1.41.0): `set_properties` writes a property as the
  kind its template names (IfcSimplePropertyTemplate.TemplateType), and a set of one's own takes each kind as well: a single value
  as before (an IfcComplexNumber as `[real, imaginary]`), an enumeration's value or a list of them, a bounded value
  `{"lower", "upper", "set_point"}` (IfcPropertyBoundedValue, at least one of them; no set point in IFC2X3), a list `{"list": [...]}`
  (IfcPropertyListValue, one measure), a table `{"defining": [...], "defined": [...]}` (IfcPropertyTableValue, the template's
  PrimaryMeasureType the defining values', its SecondaryMeasureType the defined values'), a reference `{"material": name or id}`
  or `{"reference": id}` (IfcPropertyReferenceValue) to what the model has and IFC lets a property name, of the template's class,
  and a complex property `{"properties": {...}}` (IfcComplexProperty, with its template's UsageName, one level deep). A value of
  another kind than the template's is refused with the template's name and the form to give, and a kind written over another
  replaces the property. `materials` (names or STEP ids) and `profiles` (ProfileNames or STEP ids) put a set on materials
  (IfcMaterialProperties; IfcExtendedMaterialProperties in IFC2X3) and profiles (IfcProfileProperties, IFC4 and later), beside or
  instead of `ids`, a Pset_ set only where its template applies; `max_property_values` bounds a list and a table. The new
  `read_properties(model, obj)` gives an object's, a type's, a material's or a profile's own sets in the same forms, in metres,
  square metres, cubic metres and degrees, so that a set read can be written back (IfcOpenShell's `get_psets` leaves reference
  values out), and `facts` gives the new kinds in those forms and the profiles' sets. A test writes every property of every
  Pset_ template of IfcOpenShell's library in IFC2X3, IFC4 and IFC 4.3 on an object, a material or a profile it applies to, reads
  it back and checks the schema's rules, and every Qto_ template's quantities as base quantities.
- **Every spatial element IFC allows** (1.49.0, catalogue 1.42.0): `create_spatial` makes an IfcSite, IfcBuilding,
  IfcBuildingStorey, IfcSpace, IfcSpatialZone or IfcExternalSpatialElement, and in IFC 4.3 a facility (IfcFacility, IfcBridge,
  IfcRoad, IfcRailway, IfcMarineFacility) or its part (IfcFacilityPartCommon, IfcBridgePart, IfcRoadPart, IfcRailwayPart,
  IfcMarinePart), aggregated in the IfcProject or a spatial element named by its name, GlobalId, id or ref, and only where the
  standards allow it in the model's schema (the table is in the catalogue's description; in IFC2X3 one site under the project).
  A site in a site, a part storey in a storey, a space in a space and a part in a part are PARTIAL. It is placed in the project's
  coordinates as `create_building` places a building, at its parent's own place when none is given; a storey gets Elevation above
  its building (IFC4 and IFC2X3), predefined types are checked against the schema, and a facility's part gets the UsageType IFC
  requires. A space made so has no shape; `create_spaces` makes rooms from the walls.
- **Radial grids, and sets taken off materials and profiles** (1.50.0, catalogue 1.43.0): `create_grid`'s `radial` {`center`,
  `radii`, `angles`, `start_angle`, `end_angle`, `inner`, `outer`} draws a radial grid as Revit exports one: the U axes circles of
  the radii about the center, tagged A, B, ... from the inside out, full circles or arcs counter-clockwise from `start_angle` to
  `end_angle`, and the V axes radial lines at the angles, tagged 1, 2, ..., from `inner` to `outer` metres from the center,
  PredefinedType RADIAL (IFC4 and later). A full circle is an IfcCircle, which IfcGridAxis takes as any 2D curve, and an arc an
  IfcTrimmedCurve of one trimmed by parameter in the file's plane angle unit; the FootPrint holds them, so viewers draw them. An
  axis of `u_axes` or `v_axes`, and one `edit_grid` adds, may be `{tag, arc: {center, radius, start_angle, end_angle}}`; `edit_grid`
  moves a circular axis by its center, and a RECTANGULAR grid that gets one becomes IRREGULAR; a slab that follows the grids
  takes in their circles. `remove_psets` and `remove_properties` take `materials` and `profiles` as `set_properties` does, so a
  set or a property goes off the materials and profiles named, each set its own material's or profile's, and `remove_properties`
  takes out a property of every kind (a list, a bounded value, a table, a reference, a complex property).
- **Any attribute of any instance** (1.51.0, catalogue 1.44.0): `set_entity_attributes` {`id`, `attributes`} sets explicit
  attributes of one instance of any class, rooted or not (a placement, a point, a profile, a property ...), in place, as an editor
  of the file's records does; it is how Dataspatium's STEP-kod is edited. A value is given in a JSON form of a STEP value: a number,
  a text, true or false (`"UNKNOWN"` too for a LOGICAL), `{"enum": "VALUE"}`, `{"ref": id}` (a STEP id, GlobalId or ref), a list
  (nested for a list of lists), `{"type": "IfcLabel", "value": ...}` in a select, and null for `$`. Each is checked against the
  attribute's type in the model's schema with IfcOpenShell's schema: the simple type, an enumeration's items, a reference only to a
  class the type allows, an aggregate's bounds, a typed value only in a select that holds its type, null only where the attribute
  is optional; the GlobalId, inverse and derived attributes, the class and the STEP id guard are never changed, and no instance is
  made or removed, so the STEP ids stay. The schema is the file's own (`FILE_SCHEMA`), and once written the step must break none
  of its rules that held before: the WHERE rules of the instance and of the instances that refer to it or that it refers to
  (IfcOpenShell's compiled EXPRESS, where it has them), the global rules, the UNIQUE rules, `LIST OF UNIQUE` and the INVERSE
  counts; a refusal names the rule, and a rule the file broke already does not count. `entity_attributes(model, id)` reads an
  instance's attributes with their types (optional, bounds, enumeration items, the classes a reference takes) and values in the
  same form, so that a value read can be written back as it was.
- **Groups, ports and wholes** (1.52.0, catalogue 1.45.0): what Dataspatium's Struktur, Ny … makes, as the IFC structure rules
  of IFC2X3, IFC4 and IFC 4.3 allow it. `create_group` {`ifc_class`, `name`, `description`, `object_type`, `long_name`,
  `predefined_type`, `ids`, `parent`, `spatial`, `origin_port`} makes an IfcGroup, IfcSystem, IfcZone, IfcDistributionSystem,
  IfcDistributionCircuit, IfcBuildingSystem (IFC4), IfcBuiltSystem (IFC 4.3, which deprecates IfcBuildingSystem) or
  IfcStructuralAnalysisModel with a ref, with members or none (IFC2X3 requires members): one IfcRelAssignsToGroup of what the class
  groups (a zone spaces, spatial zones and zones; a distribution system distribution elements and ports, each port in one system
  and each element in one system of a type; a built system built elements, furnishing, assemblies and transport elements; an
  analysis model structural members and connections; a system elements; a group any object or type). `parent` puts it in a group
  as IFC does: a zone in a zone and any group in an IfcGroup as a member (zones are not hierarchical), a distribution system or
  circuit in one and a built system in one as a part (IfcRelAggregates); anything else is refused with what goes where. `spatial`
  names a spatial element it serves: IfcRelReferencedInSpatialStructure for any group in IFC 4.3, which deprecates
  IfcRelServicesBuildings, and IfcRelServicesBuildings for a system in IFC4 (a zone is one there) and IFC2X3; never IfcRelDeclares,
  which declares types and libraries. `origin_port` is the port a distribution system comes from (IfcRelAssignsToProduct).
  `create_port` {`element`, `name`, `flow_direction`, `predefined_type`, `system_type`, `object_type`, `at`} puts an
  IfcDistributionPort with a ref on a distribution element, placed relative to it, nested by the element's IfcRelNests of ports
  (IFC4 and later) or related by an IfcRelConnectsPortToElement (IFC2X3, whose port has no PredefinedType or SystemType).
  `connect_ports` {`port`, `other`, `realizing_element`, `remove`} connects the ports of two elements by an IfcRelConnectsPorts from
  the SOURCE to the SINK, one connection a port, refusing a SOURCE with a SOURCE, a SINK with a SINK, a port that flows both ways
  with one that does not, and ports of two kinds or system types; `remove` takes the connection away. `add_to_assembly` {`whole`,
  `ids`} makes existing elements of a storey parts of an assembly, a roof, a stair or another whole there, taken out of the storey
  and placed relative to the whole without moving. `create_slab`'s `part_of` makes a slab a part of a whole: a ROOF slab of a roof,
  a LANDING of a stair or a ramp. `create_element` makes IfcPlate, IfcBuildingElementPart and IfcMechanicalFastener as well, mostly
  as parts. In IFC 4.3 `set_group` now makes an IfcBuiltSystem and serves the buildings by IfcRelReferencedInSpatialStructure, and a
  distribution system takes ports; `delete_elements` deletes the ports on what it deletes. A stair's flights as parts of their own,
  nested components other than ports, and the copying of ports are not made yet.
- **Merging models** (1.53.0, catalogue 1.45.0; since 1.53.1 also under IfcOpenShell 0.9.1, which refuses a removed instance; not an operation of the catalogue, so a server that applies change sets is not concerned):
  `merge_models(base, others, guid_conflict="new", placement="map")` makes one IFC file of a model and its linked models, such as architecture,
  structure and building services, each its own file, and returns it with a report; the inputs are not changed. The result keeps
  the base's STEP ids, IfcProject, units and representation contexts. Each other model's project is the base's, so its sites (or the
  buildings and facilities right under its project) come under the base's project with what they contain; its shapes use the base's
  contexts of the same type, identifier and view (one the base lacks comes along), and its owner histories stay as they are.
  Since 1.55.0 its placements follow the map: when both models have a map conversion (IfcMapConversion, IfcMapConversionScaled with
  the same factor along x and y, or IFC2X3's ePSet_MapConversion), its outermost placements (its IfcSite's, normally) are recomputed
  so that everything keeps its map coordinates, with the eastings, northings, height, turn, Scale and units reckoned in and
  TrueNorth never; no geometry changes, and the base's georeferencing stays the only one. Without a conversion in any of them the
  models lie origin to origin, as models of a federation that share their coordinates. The merge is refused, with a `code` on the
  error, when the map cannot tell: only one of the two has a conversion (`georef_missing`), other coordinate systems
  (`georef_crs`; EPSG:5845 is EPSG:3006 with RH 2000) or height systems (`georef_vertical`), scales that differ or do not fit the
  units (`georef_scale`), another coordinate operation (`georef_operation`), different WorldCoordinateSystems (`georef_wcs`) and a
  placement along an alignment (`georef_placement`). `placement="origin"` lays them origin to origin all the same, for a person who
  knows that they share their coordinates. A site, building or storey both have stays at the base's place, and what the other placed
  in it keeps its own place on the map. Identity is by GlobalId: an object both have with the same
  content is kept once, and so is a site, building or storey of the same class whatever its content, so that a federation that
  shares its spatial structure gets one building with both models' contents. A GlobalId both have with other content is decided
  by `guid_conflict`: `new` gives the other's a new GlobalId, `base` keeps the base's (the other's relationships relate it instead)
  and `other` puts the other's in its place. A relationship relates nothing twice that IFC relates once (an element stays in one
  storey, of one type), and a type both have takes both models' occurrences. The schemas and the units of length, area, volume and
  plane angle must be the same; a model that differs is refused. The result is checked with IfcOpenShell (the schema, and the
  EXPRESS WHERE, global and UNIQUE rules on what the merge made or changed) and refused when it has anything the inputs do not. The
  report gives per model how it was laid (`placement`: by map or origin, why, its turn and its offset in metres), the products and objects added, the objects merged by GlobalId, the GlobalIds renewed, the base's kept or
  replaced and the relationships re-pointed, joined and dropped, and lists the GlobalId conflicts with how each was decided. The
  approach follows IFC-DB's merge. Materials, types and classification systems with GlobalIds of their own, or none, are not merged
  unless `named` asks for it: a model brings its own.
  Since 1.56.0 `named=True`, or some of `materials`, `material_sets` (IfcMaterialLayerSet, IfcMaterialProfileSet and
  IfcMaterialConstituentSet), `types` and `classifications` (IfcClassification and IfcClassificationReference, the latter by its
  identification in its system), also merges what is the same by name and content: the base's stands for both, the other's
  occurrences are of the base's type, and nothing is said twice. The content is everything the file says of the thing: a material's
  category, properties, appearance and references, a set's layers with their materials, a type's property sets, material, classes,
  documents and shapes with their styles, measures with their units; a type with aggregated or nested types of its own is always kept.
  What has the same name and other content is never merged but kept twice and listed in the report's `named_conflicts`: `{input,
  kind, ifc_class, name, system, global_id, differs, resolution}`, where `differs` names the attributes and what is said about it that
  differ, such as MaterialLayers or IfcMaterialProperties. The report counts what was merged per model and kind (`materials_merged`,
  `material_sets_merged`, `types_merged`, `classifications_merged`).
  Since 1.56.0 structural loads and reactions in global axes (GLOBAL_COORDS) turn with a model laid anew by the map. In IFC4 and
  later those axes are the analysis model's `SharedPlacement`, which is turned, so the values stay; an analysis model without one is
  given its members' common placement, or the turned place of its file's origin. In IFC2X3 they are the project's axes, so the
  forces, moments and displacements themselves are turned, and so is `OrientationOf2DPlane`; a load that activities in local axes
  share is copied first. A load that cannot be turned rightly keeps its values and is listed in the report's `loads` per model:
  `{global, turned, with_placement, not_turned: [{global_id, ifc_class, name, load_class, why, message}]}`, with `why` one of
  `projected` (a horizontal load per projected length, turned by anything but a multiple of 90 degrees), `partial_displacement` (a
  displacement prescribed along one axis only), `unknown_load` and `no_shared_placement` (an IFC4 analysis model whose members have
  different placements); it must be given anew in the merged model.
- **Georeferencing the native way** (1.54.0, catalogue 1.46.0): georeferencing and federation go wrong in many exports, and
  apps read them differently, so the core helps write them as IFC has them. buildingSMART advises modelling the building square to
  the project's axes and putting its true turn and its place on the map in the map conversion (IfcMapConversion to an
  IfcProjectedCRS in IFC4 and IFC 4.3: scale, turn counter-clockwise by atan2(XAxisOrdinate, XAxisAbscissa), move by eastings,
  northings and height), one with the same values for every representation context (bSI rule GRF001), TrueNorth only information
  that agrees with it. Real exports differ: Archicad writes a conversion without a turn and turns the IfcSite's placement, MagiCAD
  turns the site without a conversion and repeats the turn in TrueNorth, Tekla turns the geometry. `normalize_georeference`
  {`crs`, `eastings`, `northings`, `height`, `rotation`} moves the top IfcSite's turn about the vertical and its offset into the
  conversion (the new conversion is the old one after the site's placement, in the file's unit times Scale), makes the site's
  placement the identity and keeps what is placed relative to it as it is, so the building lies square in the project and every
  element keeps its place on the map; a placement relative to nothing else (another top site, an exporter's absolute placement)
  and a shape without a placement are turned back with it. Every parent context gets the conversion and a TrueNorth that agrees
  with it. IFC2X3 has no IfcMapConversion and writes ePSet_MapConversion and ePSet_ProjectedCRS where the model has them, on the
  IfcProject or the top site, else on the IfcProject, as bSI's guide and IfcOpenShell read them. A model without a conversion needs
  `crs`, `eastings` and `northings`, the project origin's map coordinates (`rotation`: the project's turn before the site's, else
  TrueNorth's, else 0); without them the step is refused rather than given a made-up local CRS. A tilted site, a site relative to
  another placement, a placement along an alignment and another or scaled coordinate operation are refused; the notes give the turn
  in degrees and the offset in metres. `set_site` now writes TrueNorth to agree with the turn of the conversion it writes, where it
  wrote none before. `georeference_report(model)` (not an operation: it reads only, for a host such as Dataspatium's Python bridge)
  returns {`schema`, `level` and `levels` (LoGeoRef 10 an address, 20 latitude and longitude, 30 a site placement that is not the
  identity, 40 TrueNorth or a WorldCoordinateSystem, 50 a map conversion), `unit`, `crs`, `conversion` (eastings, northings,
  height, rotation, scale and the scale the units call for), `site` (latitude, longitude, elevation, rotation in degrees, offset
  in metres, tilted), `true_north` (its turn, the difference from the conversion's, whether they agree, since 1.82.0 with true north within 0.1°),
  `building_distance` (metres from the project's origin), `issues`}, each issue a `code`, a `severity` and a message: a
  double rotation (TrueNorth and the conversion turning the model apart), TrueNorth repeating the site's turn, a turned or moved
  site beside a conversion, a Scale that does not fit the units (GRF005), contexts with different conversions, a building far
  from the origin, a WorldCoordinateSystem that is not the identity, a CRS not named EPSG:n, no conversion at all.
- **The map conversion in IFC2X3** (1.56.0, catalogue 1.47.0): `set_site` with a `crs` writes ePSet_MapConversion (Eastings, Northings,
  OrthogonalHeight, XAxisAbscissa, XAxisOrdinate, Scale) and ePSet_ProjectedCRS (Name, Description, GeodeticDatum, VerticalDatum,
  MapProjection, MapZone, MapUnit METRE) in IFC2X3, where it left the conversion out with a note before. They are the sets of bSI's guide
  for georeferencing in IFC2X3, which `normalize_georeference` writes and `georeference_report`, `merge_models` and IfcOpenShell read,
  on the IfcProject or where the model has them; a second call replaces them. `facts` gives them as `georeferencing`.
- **The contents of what is deleted** (1.56.0, catalogue 1.47.0): `delete_elements` takes `contents`, what becomes of what a site, a
  building, a storey, a space or another spatial element holds, and of the parts of a whole. `delete`: everything goes with it, all the
  way down, a drawing as `remove_drawing` takes it. `move`: it is put in `container` (a spatial element by its name, a storey also as
  building/storey, GlobalId, id or ref) and stays where it stands in the world; without `container` in the nearest that may hold it:
  for a space its storey, for a storey the storey of its building nearest in height (the lower of two as near), then the building, for
  a whole the whole or the container it is in. Elements are contained there and spatial elements aggregated, where IFC allows it (as
  `create_spatial` has it); a target it does not allow, or a storey name the building has already, is refused before anything moves.
  Without `contents` a spatial element that holds something is refused, where its contents were left without a container before; a
  wall's or a stair's parts and a space's coverings go along as before, and so do components nested in an element, and a call that
  names the contents too needs no choice. A relationship left without what IFC requires it to relate goes with what was deleted.
- **Repair of imported files** (catalogue 1.48.0): ten operations for what other programs' exports get wrong. None of them guesses:
  each says in the notes, and as a record in the change set's `repairs`, what it found, changed and left and why, and what stays keeps
  its GlobalId and its place in the world. `attach_fill` puts loose doors, windows and openings in the wall, slab or roof they stand in,
  with an IfcOpeningElement, IfcRelVoidsElement and IfcRelFillsElement; `rebase_coordinates` moves a building far from the project's
  origin to it, the offset kept in the IfcMapConversion; `merge_storeys` merges storeys that are one, and `edit_storey` changes a
  storey's name and elevation, its contents going along or staying; `adopt_guids` gives elements the GlobalIds of an earlier version
  back, by Tag or Name and place, or by given pairs, and `renew_guids` new ones where several objects share one;
  `remove_representation` takes the shape off a whole whose parts have theirs; `rebuild_as_extrusion` makes BREPs and triangle meshes
  that are prisms IfcExtrudedAreaSolids, on request with the holes of a wall as openings; `merge_stacked` makes walls and columns
  split by storey one; `repair_geometry` takes away repeated points, faces without area and representations without items.
- **Courtyards** (catalogue 1.48.0): the topology no longer takes a courtyard for a room. A closed area inside the building is one when
  nothing lies above it while every other room of the storey is covered, or when an external space stands in it; it is listed under
  `courtyards` with why, `create_spaces` makes no room of it, and the walls, doors and windows along it are external (IsExternal and the
  space boundaries). `create_spaces` makes an outdoor space of a listed room with `external` true. Without slabs or a roof the model
  does not tell, and the area stays a room as before; an IsExternal that the model had already stays, with a note.
- **The catalogue's fields and lengths in the core** (catalogue 1.48.0): the core refuses a step with a field its operation does not have,
  also inside an object of the step, and names the fields it has; before, such a field was passed over. A name or a description longer
  than the catalogue's 200 characters, and a room number or a vertical datum longer than 60, is shortened to them with a note, where
  the core used 255. The table the core reads is written from the catalogue by `tools/operation_fields.py --write`.
- **Copies with their ports** (catalogue 1.48.0): `copy_elements`, `array_elements` and `copy_building` copy an element's ports where they
  are on the original, in IFC2X3 too (where the copies' ports came loose before), and connect two elements copied together as the
  originals are (IfcRelConnectsPorts); a port whose other end was not copied stands open, which a note counts.
- **Groups in groups, and groups by id** (catalogue 1.48.0): `set_group_parent` puts an existing group in another as IFC has it, a zone in a
  zone and any group in an IfcGroup as a member, a distribution system or a built system in one of its class as a part, or takes it out;
  never in itself or in one that is in it. `set_group` takes `id`, the group of any class, also an empty one, and the kind `group`, an
  IfcGroup by its name; its members are checked by the class's rule as `create_group` checks them.
- **Contained in a building or any other spatial element** (catalogue 1.48.0): `assign` takes `container`, an IfcBuilding, IfcSite, IfcSpace
  or other spatial element, beside `storey`, for what belongs to no one storey; the elements stay where they stand.
- **Colour and surface of materials** (catalogue 1.48.0): `set_material_style` takes `surface`, the material's colour, transparency,
  reflectance and roughness in 3D, an IfcSurfaceStyle in the material's IfcStyledRepresentation, in IFC2X3 too. It stands beside the
  hatching of drawings, each kept when only the other is given, and `remove_surface` takes it off alone.
- **Assets and inventories** (catalogue 1.48.0): `create_group` makes an IfcAsset of elements and an IfcInventory of assets, spaces or
  furniture, and `set_asset` gives them identification, owner and user (organisations, never persons), date and values in the project's
  currency. IFC2X3, which requires values and persons of them, is refused.
- **Deleting more than elements** (catalogue 1.48.0): `delete_elements` takes materials, documents, classes, classifications and library
  references too, with the references under them and the relationships that gave them to something, where it stopped with an error
  before; a material still used in a layer, a profile or a constituent set is refused. A cost item goes with those nested in it, and the
  values and organisations that only a deleted cost item, group or actor had go too.
- **Coordinate systems by what their names stand for**: the merge's placement by the map reads EPSG codes in every form (also URN, URL and
  the compound codes with RH 2000, NN2000 and DVR90), WKT and the Nordic systems' names, as Dataspatium does; the Finnish N2000 is no
  longer taken for the Norwegian NN2000, and two names it cannot tell to be the same are refused with that reason.
- **Nested components and moves in the spatial tree** (catalogue 1.48.0): `nest_elements` attaches elements to a host (IfcRelNests, IFC4
  and later) or takes them out, and `copy_elements` copies them with the host; `move_spatial` puts a site, building, storey, space or
  other spatial element under another parent that IFC allows, where it stands or (`keep_place` false) where it lay relative to its parent.
- **Walls joined as the person says** (1.57.0, catalogue 1.48.0): `join_walls` joins walls with a `mitre` (both ends cut along the
  corner's diagonal, at any angle), a `butt` (the first runs through, the second stops at its inner face) or a `tee` (the first stops at
  the second's face), or takes their joint apart (`none`). Two walls are first extended or trimmed along their lines to where they
  cross, at their nearest ends or those `ends` names; more than two are joined at every corner where two of them meet. A mitred end is
  the wall's own profile, an IfcArbitraryClosedProfileDef of its four corners, and the joint an IfcRelConnectsPathElements whose
  Description is MITRE or BUTT, so that a wall edited later is joined the same way again. Walls whose lines meet are still joined as
  before without it: a corner at right angles butt, one at another angle mitred (1.123.0; as drawn before).
- **A mitred end that does not move stays mitred** (1.57.0): `edit_element`, `split_wall`, `merge_walls`, `extend_walls`, `edit_type` and
  `mirror_elements` keep how a wall's end is cut, Bonsai's too, where the end's point and the wall's direction stay, along the new faces
  when the thickness changes; an end that moves is cut square, with a note. The base quantities take such a wall by its middle plane.
- **Leaning walls** (1.57.0, catalogue 1.48.0): `slant` on `create_wall` and `edit_element` leans a straight wall up to 45 degrees toward
  its left (negative toward its right). The body is an `IfcExtrudedAreaSolid` whose direction leans, the axis stays at the foot, the
  thickness is measured at right angles to the faces and the height straight up; the layer set's usage and the quantities follow.
  Openings, doors and windows lean with the wall, joints are cut in the plane where the faces meet, and the wall is taken up to slabs and
  roofs as an upright one. A footing lies centred under its foot. Refused on it: a recess and a cladding.
- **Curved walls** (1.57.0, catalogue 1.48.0): `through` on `create_wall` and `edit_element` is a third point of a circular arc between
  the wall's start and end. The profile is two arcs and two lines in an `IfcIndexedPolyCurve` (IFC2X3: an `IfcCompositeCurve`), the Axis
  an `IfcTrimmedCurve` of an `IfcCircle`, the layer set's usage as a straight wall's, and the quantities are exact. It is joined with
  straight and curved walls it meets, holds openings, doors and windows across the arc, bounds rooms (whose edges follow it in chords)
  and is moved, turned, mirrored and copied. Refused on it: a slant, a recess, a cladding, a footing, and splitting, merging, aligning
  and extending.
- **A roof with a slope per edge** (1.57.0, catalogue 1.48.0): `pitches` on `create_roof` gives each side of a hip roof's outline a slope,
  or none (`null`, a gable), over an outline with inner corners too: the faces are those of the weighted straight skeleton, one `IfcSlab`
  `ROOF` per side, their undersides meeting exactly in hips, ridges and valleys. The `IfcRoof` is `HIP_ROOF`, or `FREEFORM` where a side is
  a gable. `extend_walls` fits a wall under the faces above it, and refuses one that crosses a valley.
- **Falls toward drains** (1.57.0, catalogue 1.48.0): `falls` on `create_slab` makes a roof deck or a wet room's floor whose top falls to its
  drains: level at the edges and along the ridges midway between drains, by the least `fall` in percent or a `depth`, with a level underside
  or one parallel to the top. The body is an `IfcFacetedBrep` (all three schemas); area, perimeter and volume are exact, also net of openings
  through it, and it bounds the rooms over and under it.
- **A beam along a polyline** (1.57.0, catalogue 1.48.0): `shape.path` on `create_element` runs an `IfcBeam` or `IfcMember` along two points
  or more, level or up and down, open or closed. Each stretch is the profile extruded and clipped by the plane halfway to the next
  (`IfcBooleanClippingResult`), so that they meet in mitres; the path is its Axis, a type's profile gets its
  `IfcMaterialProfileSetUsage`, and mirroring gives the exact mirror image. A bend both sideways and in height is refused.
- **Clipping between elements** (1.57.0, catalogue 1.48.0): `clip_elements` takes away what lies inside another element's body
  (`IfcBooleanResult`), or keeps what lies `below` a slab's or a roof's underside or `above` a slab's top (`IfcBooleanClippingResult` with an
  `IfcHalfSpaceSolid`), with an `IfcRelConnectsElements` named `Clipping`; `remove` gives the bodies back. The gross quantities stay the
  unclipped body's and `NetVolume` is the clipped one's.
- **A roof's outline and pitches edited** (1.57.0, catalogue 1.48.0): `edit_element` takes `outline` and `pitches` for a roof, and `pitch`
  and `overhang` for one over any outline too. The `IfcRoof` keeps its GlobalId and so does every slab that still has a face, the openings
  move to the slab that is there now, and dormers stay where they stand or stop the change. `parameters` gives the outline and pitches.
- **Sloping slabs, slab openings and recesses edited** (1.57.0, catalogue 1.48.0): `edit_element` takes `outline`, `thickness`, `slope` and
  `type` for a slab whose top slopes, and `slope` makes a level one slope; `outline` for an opening in a slab, and `depth` for a recess in a
  slab or a wall. `parameters` reads them back.
- **Stairs and terrains edited** (1.57.0, catalogue 1.48.0): `edit_element` takes `start`, `end`, `width`, `base` and `stair` (risers, riser
  height, tread, waist, landing, turn) for a stair, whose flights and landings keep their GlobalIds, and `heights` for a terrain, points
  that take a new height or are put into the surface. `parameters` reads a stair's measures back.
- **A slab at a height of its own** (1.57.0, catalogue 1.48.0): `create_slab` and `edit_element` take `top`, the metres its top lies above
  the storey, for a landing inside a stair, a split level or a roof deck; with `slope` or `falls` the height they start from.
- **Types edited further** (1.57.0, catalogue 1.48.0): `edit_type` takes `profile`, `material` and `material_category` for a column, beam or
  footing type, whose elements follow; a layer's `role` may be a text of its own, is kept when left out of `edit_type`, and a membrane may
  be 0 m thick (IFC4 and later). A footing swept along a wall gets its Length, Width and Height the right way round.
- **The work's schedule** (1.58.0, catalogue 1.49.0): `create_work_schedule`, `create_task` (a task in a schedule or in another task, or a
  milestone), `set_task_time` (planned and actual days, duration and completion) and `link_tasks` (order, with a lag in days) write
  `IfcWorkSchedule`, `IfcTask`, `IfcTaskTime` and `IfcRelSequence`, and IFC2X3's `IfcScheduleTimeControl`. A date that contradicts the start
  and duration given is refused. `schedule_facts` reads it all back.
- **Costs** (1.58.0, catalogue 1.49.0): `create_cost_schedule`, `create_cost_item` (values with a category and a unit basis, quantities of its
  own) and `assign_cost`, which gives an item the elements it covers and lets it follow their own base quantities. No price is looked up
  and no sum is written. `cost_facts` reads them back, and `delete_elements` deletes items and schedules.
- **Units, contexts and true north** (1.58.0, catalogue 1.49.0): `set_units` changes the project's units with every length, area, volume and
  angle recalculated (`convert` true), or the units alone, and refuses a file that holds one it cannot convert with certainty;
  `create_context` makes a representation context or sub-context, and `set_true_north` turns or removes true north. `project_facts` reads them.
- **An element of any class** (1.58.0, catalogue 1.49.0): `create_element` takes every concrete `IfcElement` class of the file's schema, also
  without a shape: it then has its type's, or a place alone. An opening or another feature of an element is refused with the reason.
- **Who answers for what** (1.58.0, catalogue 1.49.0): `assign_actor` gives elements an organisation in a role (`IfcRelAssignsToActor`), and
  `merge_models(..., parties=True)` gives each file's elements the party its project had. `party_facts` reads the parties back.
- **Another schema** (1.58.0): `migrate_schema(model, schema)` gives an IFC2X3 model as IFC4 or IFC4X3_ADD2 and an IFC4 model as IFC4X3_ADD2, with
  every GlobalId and STEP id kept, and a report of what became another class, was left out or is missing. An earlier schema is refused.
- **The file's header** (1.58.0): `set_header` writes FILE_DESCRIPTION and FILE_NAME as buildingSMART's guide has them, `header_facts` reads
  them, and `tidy_owner_history` with `anonymise` empties the author, organisation and authorisation there too.
- **Many elements in one step** (1.59.0, catalogue 1.50.0): `create_elements` repeats one create operation (walls, openings, columns, slabs
  and the like) for up to 500 `items`, over the fields `common` gives them all, with a ref each in the items' order. An item that cannot
  be made refuses the whole step. A room of `create_spaces` may be drawn by its own `outline`, also where the walls close none.
- **Roads, water and trees** (1.59.0, catalogue 1.50.0): `create_geographic_element` makes an `IfcGeographicElement` on the site from points and
  triangles, an outline, a path with a width, or a tree's height and crown, with `object_type` or IFC 4.3's `VEGETATION`. IFC2X3 is refused.
- **The measures of columns, beams, plates and footings** (1.59.0, catalogue 1.50.0): `edit_element` takes `shape` for any element whose body
  is one profile extruded at right angles to it, standing or lying level: the sizes that change, another profile, or `depth`, with `base`,
  a standing polygon's `outline` and a lying element's `start` and `end`. A wall takes `base`: its foot moves and its top stays.
  `copy_elements` copies dimensions.
- **A curtain wall's grid** (1.59.0, catalogue 1.50.0): `edit_curtain_wall` reads the grid from the members and panels, and moves, adds and
  removes lines and gives panels another plate type or makes them doors and windows, in one step. The parts that stay keep their GlobalIds.
- **Falls, level slabs and straight walls in place** (1.59.0, catalogue 1.50.0): `edit_element` gives a slab that stands already `falls`,
  keeps them when its outline or thickness changes, and makes it `level` again; `straight` makes a curved wall straight with its openings.
- **What the change set took from the base** (1.59.0): `ChangeSet.guid_changes` names every rooted object of the model as it was before the
  first step (elements, spatial structure, types, property sets, relationships) that is gone or has another GlobalId now: `[{id, guid_was,
  ifc_class, guid}]`, its STEP id, its GlobalId and class then, and its GlobalId now, or null when it is gone. It is read over the whole
  change set, not step by step, so `renew_guids` or `adopt_guids` followed by `delete_elements`, or `merge_walls`, `merge_stacked` and
  `merge_storeys` after them, name the object the base had, which `deleted` (as before, with the GlobalId an object had when it was
  deleted) does not. The STEP id tells objects apart that shared one GlobalId, and an object whose GlobalId another one took over is
  listed too. A server that asks for approval of what is changed or removed goes by this list. `ifc-model-ops` reports it as `guid_changes`.
- **Cost items changed and removed** (1.59.0, catalogue 1.50.0): `edit_cost_item` changes a cost item's name, texts, unit prices and own
  quantities in place; `remove_cost_item` takes it away, with the items nested in it or leaving them where it was.
- **Work calendars** (1.59.0, catalogue 1.50.0): `create_work_calendar` makes an `IfcWorkCalendar` with its working times and days off,
  `edit_work_calendar` changes it and `assign_work_calendar` gives it to work schedules, tasks and resources; `schedule_facts()` reads
  them back as `calendars`. IFC2X3 has none. `set_header` no longer writes an IfcOpenShell version that the installed wheel does not give.
- **Openings moved between walls, and doors flipped** (1.60.0, catalogue 1.51.0): `move_opening` puts an opening with its door or window in
  another wall, straight, leaning or curved, on any storey: the opening goes through the new wall whatever its thickness, what stood flush
  with a face stands flush with the new wall's, and quantities, room boundaries, storey and IsExternal follow. `flip_fill` turns doors and
  windows toward the wall's other face (`side`), moves the hinges to the other jamb (`hand`) or both: a mirror image takes the type of the
  other hand, as `mirror_elements` does it, which now holds for IFC2X3's door and window styles too. Every GlobalId is kept.
- **A door made a window, and back** (1.67.0, catalogue 1.58.0): `swap_fill` makes a door a window or a window a door in the opening it
  stands in, or gives either another type, with or without a type. It and the opening keep their GlobalIds, and it keeps its storey, classes
  and rooms; another width goes around the same middle, a window keeps its top, a door reaches the wall's base, and the properties both
  classes have move to the new class's standard set.
- **Floorings and ceilings that follow their room** (1.60.0, catalogue 1.51.0): `update_coverings` fits a room's IfcCovering FLOORING and
  CEILING to it again: outline, height, layers and `Qto_CoveringBaseQuantities`, the GlobalIds, types and colours kept, and after the rooms
  have followed their walls when both are in one change set.
- **What the parts are made of** (1.60.0, catalogue 1.51.0): `set_constituents` makes or changes an `IfcMaterialConstituentSet` and gives it
  to elements and types (IFC4 and later), and `set_shape_aspect` names parts of a shape with an `IfcShapeAspect`, by the same name as the
  constituent's. `ChangeSet.shape_parts` reads the parts, aspects and constituents for a form, and `facts` gives `constituents` and `shape_aspects`.
- **Flights, boards and stringers** (1.60.0, catalogue 1.51.0): `create_element` makes one more `IfcStairFlight` or `IfcRampFlight` of the
  stair or ramp in `part_of`, with its Common set and quantities, and `Pset_StairCommon` counts them all. A stair with
  `tread_thickness` is drawn as boards, with `riser_thickness` closed ones, and `stringers` are IfcMember STRINGER parts of it.
  `nested_in` nests a new element in another (IfcRelNests, IFC4 and later).
- **A room's walls, and the hole above a stair** (1.60.0, catalogue 1.51.0): `create_coverings` with CLADDING on a room finishes all its
  walls in one IfcCovering, which `update_coverings` fits. `create_slab_opening` with `stair` and `clear_height` opens the slab where the
  stair would otherwise have less headroom. The caller gives the height, as rules differ.
- **Cut and fill** (1.60.0, catalogue 1.51.0): `cut_terrain` tells the volumes cut and filled, and with `earthworks` writes them as
  IfcEarthworksCut and IfcEarthworksFill (IFC 4.3), without a shape of their own.
- **Drawings and looks** (1.60.0, catalogue 1.51.0): a label's `leader` is a line to what it names. `set_surface_texture` puts a picture on a
  surface, over an extent in plan or by the points' coordinates; the file holds the picture's relative name, so the picture has to go with
  it. `create_plan_symbols` draws the plan symbols of doors and windows, with the swing of every leaf, in their types' Plan/Annotation
  shape, and later changes keep them in step. Copies keep shape aspects, the styles of their parts and pictures.
- **Rows and grids changed afterwards** (1.60.0, catalogue 1.51.0): `edit_array` reads the row or grid an assembly or a group holds from the
  placements, as IFC has no entity for it, and changes its count and distances. `ChangeSet.array_facts` gives them to a form.
- **What a classification says** (1.60.0, catalogue 1.51.0): `set_classification` takes `system_description` and `description`.
- **Spiral stairs and winding steps** (1.61.0, catalogue 1.52.0): `stair.spiral` makes a stair that turns about `at`, by an angle or by its
  treads on the walking line in the middle of the width, solid or of boards, with a round column if wanted. `stair.winders` lets a quarter or
  half turn wind instead of having a landing. The type is SPIRAL_STAIR, CURVED_RUN_STAIR, QUARTER_WINDING_STAIR or HALF_WINDING_STAIR, the
  steps are one flight, `edit_element` changes one form of stair into another, and railings and `create_slab_opening` follow them. The
  winding steps meet in the inner corner, their underside is stepped, and stringers are for straight flights.
- **Presentation layers** (1.61.0, catalogue 1.52.0): `assign_layer` puts elements on the layer of a name, or off their layers, `edit_layer`
  renames or merges, and `remove_layer` takes a layer away. `ChangeSet.layer_facts` lists them, and copies lie on the layers of what they
  were copied from.
- **Single faces coloured** (1.61.0, catalogue 1.52.0): `set_face_style` colours faces of a tessellated body (IfcIndexedColourMap, IFC4 and
  later) or a faceted brep (IfcStyledItem on the IfcFace), of an element or a type. A body made from measures has no faces of its own and is
  refused, not redrawn. `ChangeSet.face_facts` tells a form how many faces there are and which are coloured.
- **Round corners of tubes and angles** (1.61.0, catalogue 1.52.0): `outer_fillet` (OuterFilletRadius) and `edge_radius` (EdgeRadius) beside
  `fillet`, in shapes and types, and in their areas, volumes and surfaces.
- **Pipes and ducts** (1.62.0, catalogue 1.53.0): `shape.path` also for pipe, duct, cable carrier and cable segments and fittings
  (IfcFlowSegment and IfcFlowFitting in IFC2X3), with `shape.bend`, true round bends (IfcRevolvedAreaSolid) for beams and members too, and
  `ports` at the ends. `split_segment` cuts a segment, with or without a gap, and `create_fitting` makes a bend, a transition (also round to
  rectangular and beside each other) or a tee between segments, moves their ends to it and connects the ports. `define_type` takes the
  segments', the fittings' and the members' types, with a profile in IFC4 and later. Fittings are drawn for round and rectangular
  sections. Segments and fittings get their base quantities.
- **An element of another file** (1.62.0, catalogue 1.53.0): `append_element` copies an occurrence with its own body, openings, ports and
  parts, under new GlobalIds.
- **Drawn spaces** (1.62.0, catalogue 1.53.0): `outline` and `height` of `create_spatial` for an IfcSpace or an IfcSpatialZone.
- **Wall framing** (1.62.0, catalogue 1.53.0): `create_wall_framing` makes studs, plates, headers, trimmers and sills as an
  IfcElementAssembly in a wall or one of its layers. It does not follow a later change of the wall.
- **Reinforcing bars** (1.62.0, catalogue 1.53.0): `create_reinforcing_bar` bends a bar along a path, one or several at a spacing, and
  `create_stirrups` puts closed stirrups with hooks along a rectangular beam or column. The bar mark is the Tag and the name of the
  IfcReinforcingBarType, which keeps the shape code and its measures as given; the core knows no standard's codes.
- **Skirtings, kerbs and rails along a line** (1.62.0, catalogue 1.53.0): `shape.path` also takes `IfcCovering`, `IfcKerb` and `IfcRail`, and a
  kerb and a rail get their length and volume.
- **Elements in a road or a bridge** (1.62.0, catalogue 1.53.0): `create_element`'s `storey` may be an IFC 4.3 facility or a part of one, by
  name, GlobalId or ref, so that a model without storeys takes elements.
- **The errors in the catalogue** (1.62.0): `errors` gives the form of an error (`code`, `message`, `step`, `field`, `hint`) and every code with
  the hint it gets and where it is raised: by the check of the steps, by the core applying them, by a merge, or by the command line and
  the MCP server. Both read their hints there, and a client chooses its own words by the code.
- **One place for the limits** (1.62.0): the core's constants read their values from a table that `tools/operation_fields.py --write` writes from
  the catalogue's `limits`, as it writes the fields', so the two cannot differ. An approval's status, level and description, and the
  category of a cost value or a constituent, are now shortened at the catalogue's 200 characters too, with a note.
- **Alignments** (1.62.0, catalogue 1.53.0): `create_alignment` makes an IfcAlignment (IFC 4.3) of a line in plan, a profile and cant, each with
  its business segments and the curve they give (IfcCompositeCurve, IfcGradientCurve, IfcSegmentedReferenceCurve). In plan there are line,
  arc, clothoid, Bloss, cosine, sine, Helmert and Viennese transitions, in the profile gradient, parabola and arc. A radius is positive to the left,
  and a part begins where the one before ends. `edit_alignment` changes the line in place, and what is placed or swept along it follows.
  `set_stationing` writes its stations (IfcReferent), with jumps. The curves are written entity by entity, not through IfcOpenShell's own API,
  and agree with buildingSMART's published test set within 0.01 mm. Cubic transitions and clothoids in the profile are refused, as programs
  read them differently.
- **Along an alignment** (1.62.0, catalogue 1.53.0): `place_along` puts elements at a distance or station (IfcLinearPlacement), one or a row,
  and `shape.alignment` in `create_element` sweeps a profile along a stretch of it (IfcSectionedSolidHorizontal). `follow` tells whether they
  keep level (plan), rise with the profile or lean with the cant.
- **Second-level space boundaries** (1.62.0, catalogue 1.53.0): `compute_space_boundaries` with level 2 divides the rooms' faces where what
  lies behind them changes, for energy calculation: 2a where a room or the outside is behind, 2b where a building element is, each pair
  tied together (CorrespondingBoundary) and openings to their wall (ParentBoundary). They are computed when asked for; a later change to
  the building is noted, not followed.
- **Walls kept apart** (1.62.0, catalogue 1.53.0): `join_walls` with none lasts. The file keeps it as an IfcRelConnectsElements named Apart, and
  a later join of the two takes it away.
- **The structure as it is analysed** (1.63.0, catalogue 1.54.0): `create_structural_model`, `create_structural_connection`,
  `create_structural_member`, `create_load_group`, `create_structural_load` and `edit_structural_item` write an IfcStructuralAnalysisModel in
  all three schemas: nodes with supports and springs, line and surface members with releases, load groups, cases and combinations with
  factors, and point, line and surface loads. The members share the nodes' vertices, so a node that moves takes them and their loads along.
  Forces are given in kN and written in the file's units, which are declared when it has none. A member can stand for a building element.
  The core analyses nothing. `ChangeSet.structural_facts` reads it back for a form.
- **What the work takes** (1.63.0, catalogue 1.54.0): `create_resource`, `edit_resource` and `assign_resource` make labour, equipment, material,
  products, crews and subcontractors with hours, usage, quantity and unit costs, assigned to tasks. IFC2X3 holds no hours or costs of them.
  `ChangeSet.resource_facts` reads them.
- **Objectives and metrics** (1.63.0, catalogue 1.54.0): `create_objective`, `edit_objective`, `assign_objective` and `remove_objective` write an
  IfcObjective, such as a requirement, with the IfcMetric values it is measured by, for the objects it holds for or the whole project. Nothing
  is checked by them. `ChangeSet.objective_facts` reads them.
- **An older analysis model in a later schema** (1.63.0): `migrate_schema` takes IFC2X3's supports (-1 held, 0 free), the element a member stands
  for, a load case, a resource's quantity and an objective's metric to IFC4's own form, sets the `Axis` IFC4 requires and tells it in the report's
  `filled`; a file with a derived unit is no longer given up on.
- **What a property names outlives it** (1.63.0): the material, time series or classification reference a reference property names stays
  in the model when the set goes, as it does when the property alone goes; and an enumeration's values are read without space around them,
  which 15 of IfcOpenShell's enumerations for IFC2X3 have.
- **Nothing left behind** (1.64.0): what only the removed had goes with it, however deep, wherever an operation removes an object, a type, a
  set, a property or a relationship: the properties in a complex property and the quantities in a complex quantity, their units and
  enumerations, a connection's geometry, a support's conditions and coordinate system, a sequence's lag, a wall's projections, an unused
  profile's curves. What others have, and what a reference only names, stays.
- **A profile of one's own along a line, a joint for each corner, and a wall with its doors** (1.64.0, catalogue 1.55.0): `shape.path` takes a
  `polygon`, whose `outline` lies across the path, with its volume and surface in the base quantities, and is for any class with a body
  of its own, such as a strip footing, a railing, a hedge or a guard rail, but not those with a form or a tool of their own (walls, slabs,
  stairs ...); `corners` of `join_walls` says for single corners which wall runs through, or another joint; and `append_element` takes the
  doors and windows in the element's openings along, with their types.
- **The ground along a road** (1.65.0, catalogue 1.56.0): `grade_terrain` forms the terrain under a road along an alignment (IFC 4.3) or a
  `path` in space: its `section` across the line, such as the underside of the lowest layer, and from its edges and past both ends a
  `slope` up or down to the ground there is. The surface stays closed, is as it was outside, and keeps its GlobalId; notes, and `earthworks`
  in IFC 4.3, give the cut and the fill. The road's own layers are swept with `create_element`.
- **The analysis model in its building's coordinates** (1.66.0, catalogue 1.57.0): nodes, members, axes, supports and global loads are read
  and written in the coordinates of the building the model serves, also where the file places the model apart from it or turned.
- **What copies are to each other** (1.66.0): elements copied together keep the joints, the walls kept apart, the coverings and the controls
  their originals have to each other. Openings, fillings, parts and ports that a file places in the storey go along with their element.
- **Quantities in sets of any name** (1.65.0): `remove_properties` takes quantities out of a set whatever its name, such as `BaseQuantities`.
- **The catalogue's lengths and counts everywhere** (1.67.0): a reinforcing bar's mark and shape code, a load group's purpose, a layer's
  role, a quantity's method, a cost's category in a resource and a material's version are shortened to 200 characters with a note, as
  names are; a field a step gives and the operation does without, such as a width for a wall's type or `at` for a standing polygon, is named
  in a note instead of passed over; a surface along a path or an outline has at most 500 points, and a calendar's weekdays at most seven.
- **Copies to other storeys** (1.67.0, catalogue 1.58.0): `storeys` on `copy_elements` copies the elements to each storey named, in the
  same place in its plane and contained there, a wall with its openings, doors and windows, a room and a whole with its parts.
- **A door type without a known operation** (1.67.0, catalogue 1.58.0): `define_type` and `edit_fill_type` take `operation` NOTDEFINED,
  and the type and its panel say so; it is drawn closed and gets no swing in plan.
- **The revisions of a sheet or a drawing** (1.67.0, catalogue 1.58.0): `set_revisions` writes the issues of its document, the oldest
  first: the last on the document itself, each earlier one as an `IfcDocumentInformation` of its own that an
  `IfcDocumentInformationRelationship` "Replacement" ("SupersededBy" before 1.68.0) relates to the document. They follow the document and
  go with it. Since 1.68.0 (catalogue 1.59.0) the status, the owner and all else a document says follow the revision it was said of, `status`
  gives an issue's, and `adopt` makes several sheets of one identification, as other programs write new issues, the issues of one.
- **A grid's axes on a drawing** (1.68.0, catalogue 1.59.0): `create_drawing` and `update_drawing` take `axes`, the lines of an IfcGrid's
  axes on the drawing, each an `IfcAnnotation` of ObjectType GRID that an `IfcRelAssignsToProduct` named by the axis's tag assigns to the
  grid, as Bonsai stores them. They are the drawing's own and no members. `edit_grid` renames and removes them with the axis.
- **Letters written straight into a file** (1.67.0): the command line and the MCP server read the characters a program has written into an
  IFC file as raw UTF-8 or Windows-1252, which IfcOpenShell leaves out without a word, and write them back as ISO 10303-21 does.
  A character outside the first plane (an emoji) that a file has as a surrogate pair in `\X2\` is read too and written in `\X4\` (1.68.0).
- **A room that a wall divides** (1.69.0, catalogue 1.60.0): `split_space` gives each room its own space when walls divide one. The largest
  part keeps the space with its GlobalId, number, name and data; the others become new spaces with the next free number, or the one given.
  Furniture follows the part it stands in, floorings, ceilings and wall finishes are divided, and boundaries and quantities are made for each.
  `join_spaces` makes the spaces one again when the wall between them is gone. Neither happens by itself: a note of the change set says when a
  new wall divides a space, or when deleting one leaves two spaces in one room.
- **A classification system by itself** (1.70.0, catalogue 1.61.0): `add_classification` puts a system into the model with nothing
  classified yet: its `IfcClassification` with name, edition, publisher and the dictionary's address, related to the project. A system the
  model has is never made again: the ref is the one there, with the facts it lacked, and a note says so.
- **Wholes in several levels** (1.71.0, catalogue 1.62.0): `remove_from_assembly` takes parts out of an assembly, a roof or another whole, to
  the storey or to the whole above it, and `add_to_assembly` with `move` takes them straight from one whole to another. `create_assembly` of
  parts of one whole makes an assembly inside it, and `remove_assembly` dissolves an inner one in its place. An assembly may go over several
  storeys: it is contained in the lowest, or in `storey`, and each part on another is referenced there, so that it still counts as that
  storey's. An assembly left without parts goes, which a note says. Nothing moves, and every part keeps its GlobalId.
- **Alike assemblies updated together** (1.71.0, catalogue 1.62.0): `update_alike_assemblies` makes the other assemblies of one's
  IfcElementAssemblyType like it: parts added, removed, moved and changed, with their openings, doors and windows. Each stays where it
  stands, and a part with a counterpart keeps its GlobalId and its own data. No property set records the parts: they are paired by where
  they lie, their class, type and name. `release_assemblies` lets one go of its type, with what the type said of it kept.
- **A slab split along a line** (1.72.0, catalogue 1.63.0): `split_slab` parts a slab in two. The larger part keeps the slab with its GlobalId;
  the other becomes a new slab of the same type, with the same data, at the same height or on the same slope. Openings go with the part they
  lie in, with their GlobalIds, and one across the line is refused; a covering across it is divided, falls are drained anew in each part, and
  what was connected to the slab is connected to the part it stands by.
- **Doors with a light above, a threshold and casings** (1.72.0, catalogue 1.63.0): `define_type` and `edit_fill_type` take a door type's
  `transom_offset`, `transom_thickness`, `threshold_depth`, `threshold_thickness`, `casing_depth` and `casing_thickness`, draw them and write
  them as IFC's lining properties of the same names. `get_parameters` gives a roof's `thickness` and `direction` too.
- **What goes with a moved element is named** (1.73.0): a step that moves or turns an element, or makes assemblies alike, names the
  openings, doors, windows and parts that go with it among what changed. No operation or field is new.
- **An element in several storeys** (1.74.0, catalogue 1.64.0): `reference_elements` lets a column, a shaft or a space belong to further
  storeys or other spatial elements beside the one that contains it (IfcRelReferencedInSpatialStructure), or takes it out of them.
  `references_of` reads them, with the storeys left to choose. An element that is put in a storey it was referenced in leaves that reference.
  `move_spatial` names what a storey or building took along among what changed, and `rebase_coordinates` what it wrote a new place or shape.
- **How long elements last** (1.75.0, catalogue 1.65.0): `set_service_life` writes the expected service life of elements and types in years,
  as Pset_ServiceLife from IFC4 and as an IfcServiceLife that controls the elements in IFC2X3. `migrate_schema` takes the one over to the other.
- **Cladding that follows its wall** (1.76.0, catalogue 1.66.0): `update_coverings` also fits a wall's IfcCovering CLADDING, named itself
  or by its wall: its length along the wall and past the outer corners, its height, its holes for the openings and its place on the wall's
  face, keeping its GlobalId, type, layers and colours. `under_slab` takes it up to the wall's whole height.
- **Walls that keep their corners** (1.77.0, catalogue 1.67.0): `follow` in `transform_elements` and `edit_element` takes the walls joined to
  a moved one along, each along its own line. Walls drawn in a change set are joined before `extend_walls` and `create_spaces` read them,
  and a corner under a roof's valley is mitred. `change_type` gives columns, beams, footings, coverings and roof slabs the new type's shape.
- **Beams and footings by their edges** (1.77.0, catalogue 1.67.0): `shape.line` lays a lying profile by its top, middle or bottom, written as
  the CardinalPoint where the profile is a type's, and `below` puts a strip footing's top under the wall's base.
- **Schedules in working time** (1.77.0, catalogue 1.67.0): `worktime` counts a task's duration or a sequence's lag in the days its work
  calendar works, and a task keeps it when it moves. `copy_work_schedule` copies a whole schedule in one step, such as a baseline.
  `edit_cost_item` moves an item to another item, another schedule or before an item.
- **The plot's lines** (1.77.0, catalogue 1.67.0): `create_property_line` draws an easement too, and works a setback line out of distances to
  the boundary's sides. `edit_property_line` draws a line anew in place, and the setback lines of a boundary with it.
- **Merging and upgrading** (1.77.0): `merge_models(..., units="convert")` converts a model with other units to the base's in a copy; the refusal
  without it has the code `units`. `migrate_schema` turns IFC2X3's ePSet_MapConversion and ePSet_ProjectedCRS into IfcMapConversion.
- **Signs on drawings** (1.78.0, catalogue 1.68.0): `annotations` of `create_drawing` and `update_drawing` writes breaklines, revision
  clouds, stair and fall arrows, level marks, angles, radii, diameters and lines as an IfcAnnotation each, with a text where it has one;
  `drawing_facts` reads them. A drawing's label that names only elements being deleted goes with them.
- **Coverings that fit more** (1.78.0, catalogue 1.68.0): `create_coverings` clads walls that curve or lean, and `update_coverings` fits those
  claddings, and insulation and membranes to their slabs. `compute_quantities` takes their thickness out from the wall.
- **Frames under a roof** (1.78.0, catalogue 1.68.0): `create_wall_framing` cuts the studs to the roof's slopes, lays the top plates along
  them, and frames a leaning wall. `create_stirrups` also takes a beam or a column that its type draws.
- **What follows a change** (1.78.0, catalogue 1.68.0): the second-level space boundaries of `compute_space_boundaries` follow the walls, slabs,
  openings and rooms. A copied assembly's parts keep each their storey, `update_alike_assemblies` keeps a mirrored assembly mirrored, and a
  storey without Elevation has its height over its building.
- **Libraries from the command line** (1.78.0): `--library` of `apply` and `libraries` of the MCP server's change sets open the files that
  `append_type`, `update_type`, `lift_type` and `append_element` take from.
- **Splitting what is clipped, built up or drained** (1.79.0, catalogue 1.69.0): `split_slab` splits a slab that `clip_elements` clipped and
  clips its parts again, divides flat plates and parts across the line, keeps beams and bars whole with `across`, and takes `drains` for
  a part of a slab with falls that would have none.
- **Sliding doors with a light above and casings** (1.79.0, catalogue 1.69.0): `define_type` and `edit_fill_type` take a transom and casings
  for them too, and a casing on the other side of a lining shallower than the wall stands on the wall's face.
- **Frames that meet at a corner** (1.80.0, catalogue 1.70.0): `create_wall_framing` frames a wall as far as its joined body goes, so that
  the frames of two walls at a corner do not lie in each other. It follows the slanting ends of a leaning wall, and frames a curved wall.
- **Mirrored assemblies** (1.80.0, catalogue 1.70.0): `mirror_elements` mirrors an assembly part by part, with the assemblies in it, and
  `update_alike_assemblies` keeps such a mirror image mirrored.
- **Tasks moved in the plan** (1.81.0, catalogue 1.71.0): `move_task` moves a task with what is nested in it into another task, to a
  schedule's root or before a task. It keeps its days, sequences and elements.
- **Setback lines round several areas** (1.81.0, catalogue 1.71.0): one line with a curve for each area the distances leave, which stays
  with its boundary. `edit_property_line` draws a setback line anew, also from distances, and names or drops its boundary.
- **Sloping and bent beams by their edges** (1.81.0, catalogue 1.71.0): `shape.line` goes with `shape.path`, and such a beam is drawn anew
  when its type's profile changes, with the edge where it was.
- **Replayed change sets name the same elements** (1.82.0, catalogue 1.72.0): a change set replayed with another version of the core finds
  the elements its steps named. `ChangeSet.named` says what each step named, and given back as `written` (`core`, `named`, `kept`), or as
  `written` in the command line's steps file, a step whose GlobalId or STEP id has gone to another element finds its own again or is
  refused, with a note. `named_in(model, steps)` makes the record from a model made by the older core.
- **Pipes, ducts and cables that follow** (1.82.0, catalogue 1.72.0): with `follow`, `transform_elements` makes the segments connected to what
  moves longer or shorter, so that the rest of the run stays; one that cannot be stretched in its own direction is refused.
- **Roofs over other outlines** (1.82.0, catalogue 1.72.0): `create_roof` makes gable and hip roofs over L, T and U shapes, and gambrel and
  mansard roofs over other outlines than rectangles; an outline it cannot cover with plane faces that meet is refused.
- **True north, not the map's** (1.82.0, catalogue 1.72.0): files placed on the map now get true north in TrueNorth, not the map's north: the
  conversion's turn less the meridian convergence at its origin (`meridian_convergence(crs, eastings, northings)`, for the Nordic systems and
  UTM). `georeference_report` gives the `expected` turn and tells of a TrueNorth that is the map's north; 0.1 degrees agree.
- **What is nested in a ceiling or a roof** (1.82.0, catalogue 1.72.0): lamps and detectors keep their place in the plan and follow the
  underside when `update_coverings` or `edit_element` draws their host anew; none is deleted with a roof slab that goes.
- **Nested elements stay in their storey** (1.82.0, catalogue 1.72.0): `nest_elements` and `nested_in` leave a lamp, a detector or a tap contained
  in its storey, as buildingSMART's rule SPS007 asks. Earlier versions took it out; `nest_elements` with the same host again puts it back.
  buildingSMART's validation cannot be satisfied in full here: SPS005 remarks on an element that is both nested and contained, SPS007 on one
  that is nested and not contained, and their issue 497 is open. The storey is kept, as the standard exempts only aggregated parts.
- **No model view claimed** (1.82.0): `set_header` writes `ViewDefinition [notYetAssigned]` in IFC4 files too, where it wrote ReferenceView_V1.2,
  which takes no openings that are not cut out of the bodies. A file that says so only because the core wrote it is put right; another
  program's own view stays. buildingSMART's validation service remarks in its header check that the entry names none of the views it knows.
- **A task moved as a whole keeps its duration** (1.82.0, catalogue 1.72.0): `set_task_time` leaves `PT4H` or `P5D` as it is written when start and
  finish move by as many days and no duration is given.
- **Where a service life comes from** (1.82.0, catalogue 1.72.0): `set_service_life` takes `source`, and `service_lives` reads both back.
- **A wall's Axis in Plan/Axis** (1.82.0, catalogue 1.72.0): a new wall's axis is written in the context Plan/Axis/GRAPH_VIEW; a wall that has it
  in Model/Axis is read and changed as before.
- **Ports go with the ends of a pipe** (1.82.1, catalogue 1.72.1): when `edit_element` changes the length, start, end or base of a pipe, a duct,
  a cable or another extruded element, the ports at its ends go along; they stayed behind before. `follow` makes the connected segments longer
  or shorter and takes the fittings along, or is refused; without it a note tells what no longer meets.
- **Copies and cuts leave the flow directions alone** (1.82.1): `copy_elements`, `split_segment` and a tee emptied `FlowDirection` on the originals'
  ports and on their neighbours', and could change the order of the originals' ports (IfcOpenShell's `copy_class`). They keep both now, and the
  copies have the originals' directions.
- **The note on second-level boundaries** (1.82.1) says how many boundaries of how many spaces were worked out anew.
- **Port axes** (1.83.0, catalogue 1.73.0): a new port's Axis points the way IFC4 and IFC 4.3 say, in the direction of flow: out of the element
  for SOURCE, SOURCEANDSINK and NOTDEFINED, into it for SINK, and it turns when its flow direction is changed. Ports that a file already has are
  read whichever way they point and are not rewritten until a step touches them.
- **A handrail along a wall** (1.83.0): `create_element` with `railing.wall` ({side, distance, start, end, rise}) draws one IfcRailing HANDRAIL
  along its path with its brackets and its ends (wall, floor or open), read back by `get_parameters` and changed by `edit_element` (`railing`).
- **True arcs in outlines** (1.83.0): a corner [x, y, tx, ty] goes on to the next one along the circular arc by [tx, ty], in slabs, flat roofs and
  openings in level slabs: IfcIndexedPolyCurve with IfcArcIndex, in IFC2X3 an IfcCompositeCurve, with exact areas and lengths, and
  `get_parameters` gives the arcs back. Where a shape cannot have them (a slope, falls, a split slab) they become straight pieces, and a note says so.
- **A wall like another** (1.83.0): `create_wall` with `like` takes over a wall's type or own layers and where they lie, its PredefinedType,
  property sets, classes, groups and measures, straight or with `through` along an arc; `through` in `edit_element` bends a straight wall in place
  with its openings.
- **Copies after a model view** (1.84.0): `to_view(model, view)` gives `(copy, report)` for an IFC4 model and leaves the model as it is.
  ReferenceView is buildingSMART's Reference View 1.2: the holes are in the bodies and an opening's own shape is its Reference, which the view says is
  not subtracted; bodies are triangles or swept solids of IfcIndexedPolyCurve; layers and profiles are IfcMaterialConstituentSet; a material's colour
  is on the bodies; and what the view has no class for is left out. Base quantities, gross and net, are written first. DesignTransferView is the model as
  it is, since version 1.1 of that view is a draft without a published text, and its header says notYetAssigned. The report says what was
  turned, left out and could not be turned, and what nobody has checked; it never says that the copy conforms.
- **Ports, systems and what meets** (1.85.0, catalogue 1.74.0): `edit_port` changes a port that is there (name, `FlowDirection`, `PredefinedType`,
  `SystemType`, `ObjectType` and place), and with `connected` gives the port it is connected to the counterpart. `change_group_class` makes an
  IfcSystem an IfcDistributionSystem, or another class of system or group, with its GlobalId, members, parts and wholes kept.
  `relate_interference` relates two elements that meet or cross by an IfcRelInterferesElements (IFC4 and IFC 4.3), which goes when either is
  deleted. `set_approval` takes `requested_by` and `given_by`, two organisations by name (in IFC2X3 an IfcApprovalActorRelationship with the role).
- **An entry of a library** (1.85.0): `set_library` refers objects and types to an entry of a library, such as a product database, by an
  IfcLibraryReference of an IfcLibraryInformation with its name. In it, and since 1.85.0 in `set_document`, a field left out or null keeps what a
  reused reference has, and an empty text takes it off; before, null took it off, so a change set replayed with 1.85.0 keeps more than it did.
- **The spacing of a handrail's brackets** (1.85.0): given back as `get_parameters` reads it, it adds no bracket.
- **A move goes on through the network** (1.86.0, catalogue 1.75.0): with `follow`, what is connected to a pipe, duct or cable that moves or is
  changed goes along through its ports. Fittings, valves and segments that do not lie along the move go along whole, and the first segment that
  does becomes longer or shorter, and there it stops; before, a segment across the move refused it. The step is refused, with nothing changed,
  when the move reaches equipment, a terminal, something nested in what stays or something another organisation answers for, when a segment would
  be too short, and when a loop would have to go two ways. A note names each pipe whose fall changed.
- **A wall adds no context to the project** (1.86.1, catalogue 1.75.0): in a file without a Plan context a wall's axis is written in Model/Axis, as
  before 1.82.0, and in Plan/Axis when the file has one. A Plan context made for the wall changed `IfcProject.RepresentationContexts`, so two
  people who each drew a wall in the same version got a conflict when their versions were merged. A client gives a new model its Plan
  context, with Axis and Annotation, from the start with `ChangeSet.new_plan_contexts()`. `create_context`, `create_property_line`, `create_plan_symbols`, `create_dimension` for a level
  dimension outside a drawing, and `append_type`, `append_element` and `lift_type` of what has a plan representation still make it when it is missing.
- **Round openings** (1.87.0, catalogue 1.76.0): `create_opening` and `create_slab_opening` take `diameter`, for a round opening or recess
  with an IfcCircleProfileDef. In a wall `offset` and `sill` are where the square around the circle starts, in a slab `at` is its centre;
  in a sloping slab it is drawn in straight pieces. `edit_element` takes `diameter` too, the net quantities lose the circle, and a wall
  that moves, bends, leans or changes its thickness keeps it as it keeps a box. A circle through a wall that another program drew is read so too.
- **Pipes, ducts and cables that turn** (1.87.0, catalogue 1.76.0): `rotate_elements` takes `follow`, and `edit_element`'s follows a pipe that
  turns too. A connected segment keeps its line where the turned one can meet it with at most a quarter of its length gained or lost, else
  it goes along through the network. A round bend between them keeps its GlobalId and radius and gets the new angle, and where two ran on in
  one line a bend is put in. A tee, a transition, a valve or equipment that would no longer lie in the line refuses the step, unless it is
  named too. Without `follow` a note tells what no longer meets.
- **A set point alone** (1.87.0): `set_properties` writes a bounded value with only `set_point`, in IFC4 and later.
- **Wrong quantities in a copy after a model view** (1.88.0): `to_view` reckons the base quantities from the elements' forms, or the volumes of
  those with openings on their geometry, and compares them with the file's. One that differs by more than 0.1 per cent (0.5 on the geometry)
  gets the reckoned value in the copy, and the report's `quantities` tells of each: element, set, quantity, what it was and what it is now.
  A set of another method of measurement is told of and left, and the model itself is not touched.
- **Networks of pipes and ducts** (1.89.0, catalogue 1.77.0), each keeping GlobalIds, connections and systems, and refused with nothing changed and
  what is in the way named when it cannot be done:
  - `insert_in_segment` puts a valve, a damper, a pump or the like in a segment, which is cut for it and connected to it on both sides.
  - `resize_run` gives segments another section, those named, the run they are in or the whole system, makes the bends, tees, crosses and caps anew,
    and puts in or takes away transitions where the size changes.
  - `set_run_fall` gives pipes a fall toward an outlet, which stays. A pipe keeps its place in the plan, and one that stands takes up the difference.
  - `create_fitting` makes a `cross`, with two branches opposite each other, and a `cap` on an open `end`. A tee of full segments is one Boolean
    result, since an extruded solid beside one breaks the rule of IfcShapeRepresentation for CSG.
  - Insulation drawn along a segment, and what is nested in it, goes along when the segment is cut, lengthened, turned or resized. Before, a cut
    doubled the nested elements.
  - `create_elements` takes `create_port` and `connect_ports`, for a file whose installations have no ports. A port on the side of a body that is no
    segment or fitting faces out of that side, also when the body is extruded. `connect_ports` notes when it joins two systems.
- **Roofs, claddings and stairs' rails** (1.90.0, catalogue 1.78.0), with no new operation:
  - **A roof with its measures and its mirror image**: `edit_element` changes the `pitch`, `lower_pitch`, `break`, `overhang` and `outline` of a gambrel
    or mansard roof, which `get_parameters` reads, and the pitch and overhang of a roof with dormers, which keep their measures and follow the
    new face. `mirror_elements` makes an IfcRoof its exact mirror image where it belongs, with its openings, dormers and windows.
  - **A cladding down to the wall's foot**: `update_coverings` lets a cladding that began at the foot of its wall go down when the same change set
    lowers the foot, and `from_foot` takes each cladding down to its wall's foot now.
  - **The ends of a stair's rails**: a railing along a stair takes `start` and `end`: `floor`, `wall` or `open`.
- **Corners in an alignment** (1.91.0, catalogue 1.79.0): a segment in `horizontal` of `create_alignment` and `edit_alignment` takes `turn`, the
  degrees it goes to the left of the way the segment before ended, so that a path of straight lines is an IfcAlignment without curves put in.
  IFC joins the two segments with the transition CONTINUOUS, and a note says where the corners are. `alignment_facts` gives `turn` where a
  line has a corner, whoever drew it. A new `start` or `direction` moves and turns the line as it is; before, it made such a line smooth
  without a word, up to tens of metres from where it lay. A new `horizontal` without `turn` in its place says which corners went.
  `grade_terrain` mitres the ground at a corner as at a path's, up to 120 degrees.
- **Insulation and free space** (1.92.0, catalogue 1.80.0):
  - `create_coverings` with `INSULATION` goes round pipe, duct and cable segments, bends, transitions, tees, crosses and caps, one IfcCovering each, a
    part of what it goes round (IFC2X3: IfcRelCoversBldgElements). `update_coverings` takes a `thickness` for it, and it is drawn anew with a fitting
    that is. A transition that `resize_run` puts in at an insulated segment gets some too.
  - `set_clearance` writes the free space an element needs for its use and care as its shape's `Clearance`, a box in the element's own axes (IFC4 and
    later).
- **A copy after Reference View by the view's own schema** (1.92.0): values are written in the project's units, since the view's properties and
  quantities have no unit of their own, and a measure the view lacks becomes a number whose description says what it was. The attributes the view
  empties are emptied (a stair flight's steps are written in Pset_StairFlightCommon first), several property sets in one relationship get one each,
  lines in a footprint become indexed curves, and the free space round equipment stays. The report counts each.
- **A mitre where a line turns** (1.92.0): what `create_element` sweeps along an alignment (`shape.alignment`) is mitred at the line's corners. IFC 4.3 says that
  one IfcSectionedSolidHorizontal is, but programs draw it with the corner cut off, so the core writes the corner out: the solid stops square to the
  line short of the corner and goes on past it, and two IfcFacetedBreps between them meet in the mitre (SolidModel). They are made anew when the
  line or the type's profile changes. A turn over 120 degrees, or a corner too close to an end or another for the profile's width, is named in a
  note and left to the solid. Length, areas and volume are reckoned exactly from the profile and the line (beams, members, footings, railings,
  kerbs, rails, and now courses, pavements, fills and reinforced soil), also round curves and at the mitres.
- **Studs in a mitred corner** (1.93.0, catalogue 1.81.0): the first of two walls framed (`create_wall_framing`) takes a corner they are mitred in at a
  right angle, out to its outside, with a stud where the other's frame ends against it. At another angle, and where a curved wall is mitred, a note says
  that the corner has none. A curved wall under a roof is framed level below the roof's lowest point over it.
- **What is nested in a slab** (1.93.0): lamps, detectors and boxes in an ordinary slab follow the face they sit on when it gets another thickness, height,
  slope or falls, and go with their part when it is split. What lies along a slope, in a roof too, turns with it; what hangs plumb stays plumb.
- **A railing along a stair, read and changed** (1.93.0, catalogue 1.81.0): `get_parameters` gives its measures and how its rails end, `edit_element` takes
  them as `railing`, and a stair that changes takes its railings along.
- **Symbols on a drawing** (1.94.0, catalogue 1.82.0): `annotations` of `create_drawing` and `update_drawing` takes the type `SYMBOL`, `lines` (several in
  one annotation, instead of `points`) and `element`, the product it stands for: IfcRelAssignsToProduct, as a label's, and the symbol goes when the
  element is deleted. Bonsai's own symbols, a name in EPset_Annotation, are left as they are.
- **The person of an approval** (1.95.0, catalogue 1.83.0): `requested_by_person` and `given_by_person` of `set_approval`, `{given_name, family_name}`, name
  the person at the organisation that asks for the approval or gives it (IfcPersonAndOrganization), or the person alone (IfcPerson), in IFC2X3 through
  IfcApprovalActorRelationship. They are optional, personal data that the user types, and never an AI's to fill in.
- **Coverings in IFC2X3** (1.95.0), which cannot be parts of what they cover, go with it when it moves, turns or is copied: insulation round pipes and
  ducts, also those that follow a turn, and the coverings of slabs and walls.
- **Sub-contexts** (1.95.0): every step takes the model's own sub-context of a kind and an identifier and makes none beside its equal; a `Body` of the plan
  is no longer taken for the model's.
- **An offset where a run is held** (1.96.0, catalogue 1.84.0): with `follow`, a move that reaches equipment, a terminal or what is nested in what stays
  gives the last straight segment before it an offset with two bends, as large as there is room for, instead of being refused.
- **Arcs in an element's own profile** (1.96.0): `shape.outline` of `create_element` and `outline` of `edit_element` take corners `[x, y, tx, ty]`, as slabs do.
- **A stair's nosing** (1.96.0): `nosing` in `stair`, for treads of boards; NosingLength is in the stair's and its flights' property sets.
- **The flow along a whole run** (1.96.0): `along` of `edit_port` carries it on through segments, fittings and valves to the next branch or equipment.
- **A document with its days** (1.97.0, catalogue 1.85.0): `revision`, `created` and `revised` of `set_document` write the document itself, an
  IfcDocumentInformation with Revision, CreationTime and LastRevisionTime (IfcDateAndTime in IFC2X3), each revision one of its own.
- **A person who has a role** (1.97.0): `person` of `assign_actor`, `{given_name, family_name}`, is the person at the organisation, or alone with
  `organization` null; personal data that the user types, never an AI's to fill in, and never the actor's own name.
- **A turn along an alignment** (1.97.0): `place_along` writes `rotation` as an IfcLocalPlacement beneath the IfcLinearPlacement, instead of a RefDirection
  that programs read in the line's directions or the world's. Files written before keep theirs until the element is placed anew.
- **The time on a large model** (1.98.0): a step takes as long as what it does, not as what the change set has made before it: 34 steps with some
  thousand ports and connections in a file of 96 MB take 33 s instead of 179 s, with the same model and report. `findings(ids=…)` checks the
  schema of the instances named alone, GlobalIds against the whole model.
- **Volumes along an alignment** (1.99.0): IfcOpenShell 0.9.0.post1 leaves two faces inside every IfcSectionedSolidHorizontal, so its volume of
  a road's layer was a few per cent wrong and, at map coordinates, by a hundred thousand cubic metres (IfcOpenShell's #9820, mended in
  #9821). `compute_quantities` and everything else here that measures on the kernel's triangles takes them away first. `volumes_along(model)`,
  also in the report of `apply`, names the volumes that a file states from before: measure those elements again.
- **Arcs in rooms, plots and zones** (1.100.0, catalogue 1.86.0): the outlines of `create_spaces`, `create_spatial`, `create_property_line` and
  `edit_property_line` take corners `[x, y, tx, ty]`, as slabs do; a setback line worked out from a boundary has the arcs parallel to its own.
- **A nosing on every stair** (1.100.0): on a solid flight the risers lean out from their feet, and on a spiral or winding stair the front edges
  lie in front of the risers and parallel to them.
- **A junction box in IFC2X3** (1.100.0): `define_type` takes the kind `junction_box`, an IfcJunctionBoxType, which tells a box from other fittings
  in a schema that has no class for it.
- **What an alignment places** (1.101.0): `place_along`, `set_stationing` and a `start_station` relate the elements and the stations to their
  alignment by one IfcRelPositions, as buildingSMART's rule ALB005 asks of the stations; an element leaves it when it is placed along another
  line, moved off it or deleted. The elements stay contained in their storey, site or part of a facility, which the rules SPS005 and SPS007 ask for;
  SPS006, which is turned off, would have them referenced there instead. A file without the relationship works as before and gets it for what is
  placed next. The relationship says which line places an element; where it stands is still its placement's to say.
- **The parts of a dormer in the person's words** (1.102.0, catalogue 1.87.0): `create_dormer` takes `part_names` for its front and cheek walls, its
  opening and its window, and the refusal of a dormer that does not fit says how high or how wide it may be there. A slab that `edit_element` adds to a
  roof gets the next number that no other part of the roof has.
- **Names of the nodes** (1.102.0): `create_structural_member` takes `node_names`, for the nodes it makes at the ends of a line.
- **Axes that still cross** (1.102.0): `edit_grid` takes `extend`: the axes that cross a moved one are made longer where they no longer reach it.
- **Swept along an alignment** (1.102.0): an element that `create_element` sweeps along a line is in the alignment's IfcRelPositions too.
- **Volumes from an older kernel** (1.102.0): `volumes_along` knows the volumes that IfcOpenShell 0.9.0 gave for a solid along an alignment also when it
  runs with a later one, by reckoning the two faces too many from the shape.
- **More of a road, a railway or a bridge without storeys** (1.102.0): `append_element`, `create_reinforcing_bar` and `create_stirrups` take a facility or
  its part as `storey` too, as `create_element` does since 1.62.0.
- **Cylinders and cones of CSG** (1.102.0): `compute_quantities` measures IfcRightCircularCylinder and IfcRightCircularCone, of which IfcOpenShell makes no
  shape, in a copy where they are solids it makes; the cone is given 48 sides.
- **Quantities taken off stay off** (1.102.0): the base quantities that `remove_psets` and `remove_properties` take off an element are not written again
  after the steps of the same change set, unless `compute_quantities` asks for them.
- **Sides that face the wrong way** (1.102.0): `rebuild_as_extrusion` turns the sides of a shape alike before it reads it as a prism.
- **How a door opens** (1.103.0, catalogue 1.88.0): `create_opening` and `swap_fill` take `operation`, the door's OperationType as the schema's version
  has it, for a door whose type does not say it; `swap_fill` with `operation` alone changes that of a door as it stands, and `create_opening` takes
  `side` without a type too. In IFC2X3 only a door style has it, so there the step is refused with that word.
- **A setback line round every side** (1.103.0): it keeps a side's distance also where the plot comes back across a notch, and leaves no thin spike
  along a side without a distance.
- **Sizes on the ports** (1.104.0, catalogue 1.89.0): the ports that `create_element`, `create_fitting`, `split_segment`, `insert_in_segment`, `resize_run`
  and `create_port` make at the ends of pipes and ducts carry the section's size in Pset_DistributionPortTypePipe or Pset_DistributionPortTypeDuct (IFC4
  and later), so that connected ports can be compared. The steps that change the section keep them up to date; what another has written is left and told.
- **Walls, slabs and roofs in a road, a railway or a bridge** (1.105.0, catalogue 1.90.0): `create_wall`, `create_slab` and `create_roof` take a facility or
  its part as `storey` too, as `create_element` does since 1.62.0.
- **Sizes for the ports that are there** (1.105.0): `set_port_sizes` gives ports made without them the sizes that their segment or fitting is drawn with.
  A port that says another size than the drawing is left as it is and named.
- **For a building's logbook** (1.106.0, catalogue 1.91.0), in new fields: `set_task_time` takes `recurrence`, a task that comes back every so many
  months or years (IfcTaskTimeRecurring); `set_document` takes `valid_from`, `valid_until` and `purpose` of the document itself; `assign_phase` takes
  groups, such as a system; `delete_elements` names the tasks done that lose a part; and a logbook (an ACTUAL IfcWorkSchedule whose Identification
  is LOGBOOK) is never the schedule chosen for a step that names none.
- **What a building uses each year** (1.107.0, catalogue 1.92.0): `set_performance_history` writes the electricity, heat, water, fuel and steam that a
  building or a meter used, with the document they come from, as an IfcPerformanceHistory with the standard's Pset_UtilityConsumptionPHistory and an
  IfcIrregularTimeSeries for each. IFC4 and later.
- **Lines in space and zones** (1.108.0, catalogue 1.93.0): `create_line` draws a line through points with heights, such as the way the water
  runs, as an IfcAnnotation contained in or assigned to what it belongs to. `create_spatial` puts an IfcSpatialZone under the project in IFC 4.3
  too, and one whose parent is a site or a road lies under the project and is referenced there. `delete_elements` also names the done tasks of a
  plan whose Identification is WASTE or MAINTENANCE that lose a part.
- **Crossfall, width and edges along a line** (1.109.0, catalogue 1.94.0): `set_line_events` writes where a road's crossfall and width change along an
  alignment (IfcReferent SUPERELEVATIONEVENT and WIDTHEVENT with the standard's sets), and draws its edges as alignments of their own
  (IfcOffsetCurveByDistances), which follow the events and the line. `ChangeSet.alignment_facts` gives them as `events` and `edges`.
  `delete_elements` writes each relationship once, however many of its objects go.
- **Markings on a road** (1.110.0, catalogue 1.95.0): `create_surface_feature` puts a line, a symbol or another marking on an element
  (IfcSurfaceFeature that adheres to it with IfcRelAdheresToElement, IFC 4.3), with its area; it moves, is copied and goes with the element.
- **A pavement of its courses** (1.111.0, catalogue 1.96.0): `create_pavement` makes a road's courses parts of one IfcPavement (IFC 4.3),
  with their volumes, length and depth together; a course swept as a polygon says its thickness.
- **Long objects cut by stretch** (1.112.0, catalogue 1.97.0): `split_along` cuts what is swept along an alignment at one or several distances,
  so that every stretch is an element of its own on the same line, with its openings, markings and quantities; a pavement is cut with its courses.
- **A road that changes along its line** (1.113.0, catalogue 1.98.0): `create_element`'s `shape.alignment.sections` sweeps a polygon that
  widens, narrows or leans from one section to the next, one IfcSectionedSolidHorizontal with its exact volume.
- **Parts deleted from a large model** (1.114.0): IfcOpenShell moves every later instance of a class for each one it removes, so that the time to
  delete a dense shape grew with the model. `delete_elements` takes the faces out of a body first and removes them together, and with
  `ChangeSet(model, defer=True)` they and the loose properties stay until `ChangeSet.write(path)` leaves them out of the file, which is the same
  file. A host that defers writes with that method and not with the model's own.
  Measured in Dataspatium on a dense model of 350 MB, the core's own step took 79 s for 1500 parts and 41 s for 150, which took 217 s before.
- **Rows along a line** (1.115.0, catalogue 1.99.0): `array_along` makes a row of an element and up to 1999 copies along an alignment, such as
  sleepers 0.6 m apart that lean with the track; the copies share the shape of their type.
  A whole with a part along a line, such as a turnout with its sleepers, is not moved, turned, mirrored or copied: that part would stay.
- **Walls without a storey** (1.115.0): walls that stand right in a bridge, a road, a building or a part of one get `IsExternal` from their
  topology as a storey's walls do; one that stands elsewhere is named in a note.
- **Upkeep by the week and use by the month** (1.116.0, catalogue 1.100.0): `recurrence` of `set_task_time` takes `WEEKLY` with `weekdays`, `MONTHLY_BY_POSITION`
  with a weekday and its `position`, such as the first Monday, and `DAILY`. The values of `set_performance_history` may be of months,
  `{"month": "2025-03", "value": 310}`; a kind has years or months, never both.
- **Junctions** (1.117.0, catalogue 1.101.0): `create_surface_layer` makes an element as thick everywhere under a surface of triangles, such as a course in a junction or a kerb round
  its corner, with exact quantities, and `mark_junction` marks the junction on the lines that meet in it (IfcReferent INTERSECTION).
  With `underside` (1.122.0, catalogue 1.106.0), the points below the surface's, its sides slope as the courses of the road beside it do.
  `edit_surface_layer` (1.123.0, catalogue 1.107.0) gives such an element another surface in place, with its GlobalId, properties and pavement kept.
- **A cut wall longer and higher** (1.118.0, catalogue 1.102.0): a wall that a roof cuts keeps the cut when it is drawn longer, shorter, lower or
  higher, with its openings, doors and windows in place. One connected to its roof is fitted under it anew; one that another program cut along
  the roof's planes, without a connection, keeps the planes where they lie. A height or a length the cut leaves no room for is refused in words,
  and `uncut` takes the cut off. A body cut by a bounded half space or another body is still not changed.
- **Boreholes on the site, and pressures** (1.118.0, catalogue 1.102.0): `create_element` takes an `IfcSite` as `storey`, so that a borehole with its
  strata needs no storey, and `set_units` takes `pressure` (Pa, kPa, MPa), the unit of a stratum's `CohesionBehaviour`
  (IfcPressureMeasure in Pset_SolidStratumCapacity).
- **A marking drawn anew** (1.119.0, catalogue 1.103.0): `edit_surface_feature` gives an IfcSurfaceFeature another shape in place, as when the
  line it follows was changed; its GlobalId, its element, materials, properties and styles stay.
- **A road that follows its line anew** (1.119.0, catalogue 1.103.0): `edit_sections` gives what is swept along an alignment other sections in
  place, so that a road whose line was changed widens and leans where it should; its GlobalId, relations, materials and properties stay, and its
  quantities are counted anew. `grade_terrain` takes `sections` too, for the ground under a road whose width and fall change.
- **Culverts and tunnels that change along their line** (1.120.0, catalogue 1.104.0): the `sections` of `create_element` and `edit_sections` take `holes`,
  and arcs, which are drawn as straight pieces since IfcOpenShell draws no profile with arcs along an alignment; every section has the same
  corners, arcs and holes, and each goes evenly to the next.
- **Sleepers spaced over the outer rail** (1.120.0, catalogue 1.104.0): `outer_offset` of `array_along` measures the spacing on the outer side of
  the bends, to the left or the right as the line turns.
- **Round profiles along a line** (1.121.0, catalogue 1.105.0): a circle, a tube, a polygon with arcs or a section with rounded corners that
  `create_element` sweeps along an alignment is drawn as straight pieces of at most 7.5 degrees each, with a note, since IfcOpenShell draws neither a
  profile with arcs nor an IfcSweptDiskSolid along such a line. Files made before keep the profile they have.
- **One material, type and class after a merge** (1.121.0): an object both files have gets one material, one type and one reference in each
  classification system from `merge_models`, the chosen side's; the report's `lost` and `lost_base` name what the other side said.
- **One set of a name after a merge** (1.122.0): an object or a type both files have gets one property or quantity set of each name from
  `merge_models`, with the chosen side's value for each property and those only the other side has. What is left out is in the report's `lost` or
  `lost_base` with its `property`, `value` and `kept_value`, and the merge's own check refuses two sets of a name.
- **Curved walls under a roof** (1.123.0, catalogue 1.107.0): `extend_walls` takes a curved wall up to a slab or under a roof, whose faces cut
  it as they cut a straight one, with the highest and the lowest point of the underside over it, and its quantities, exact. It is fitted
  again when it moves, gets another arc or thickness, is bent or made straight. One across a valley is refused. A cladding on such a wall is cut along the same faces (1.124.0).
- **Volumes along a line beside a cylinder** (1.123.0): `volumes_along` draws cylinders and cones of CSG as `compute_quantities` measures them, so
  that a right volume is no longer told as wrong.
- **Holes in what is swept along a line** (1.123.0): what an IfcBooleanResult cuts out of an IfcSectionedSolidHorizontal gets its right volume and
  shape, which IfcOpenShell 0.9.0 gives wrong; where the faces do not close, the volume is not written and a note says so.
- **Corners at any angle** (1.123.0): two upright straight walls that meet at another angle than a right one are mitred by themselves, and one that
  ends against another's side is cut along its face, so that they neither overlap nor leave a gap. Files are changed only where walls are joined anew.
- **Sharp corners without long points** (1.124.0, catalogue 1.108.0): where a mitred corner of upright straight walls would reach further than
  the thicker wall's thickness from where the centre lines cross, as at angles under 60 degrees, its point is cut off square there, by
  an IfcHalfSpaceSolid in each wall, which stays with the end as the mitre does. The quantities are exact.
- **Rooms as extruded solids in the views** (1.124.0): `to_view` draws a room's body as an IfcExtrudedAreaSolid where its form is one, whatever it was
  made from, as the Reference View describes rooms; one of another form becomes triangles, which the report's `changed` says.
- **Two versions compared from what changed** (1.125.0): `compare_versions(a, b)` says which elements a version of a file has that the one before
  has not, which are gone and which differ, with each attribute, property, place and shape before and after, and the STEP ids of the
  instances. The files' rows are compared first, and IfcOpenShell reads only the elements that the changed rows can say something of; the
  answer is the one that reading both files whole gives, which it does when a change reaches much of the model or the ids are new.
- **A quick check of a change** (1.125.0): `check_changes(a, b)` tries the changed instances and what refers to them against the schema, the
  EXPRESS WHERE rules and the UNIQUE rules, and names what it leaves untried. It is a first word, not the whole check. `broken_rules(model, ids,
  base)` tries the WHERE rules alone, in a host that has the models open.
- **Angles and missing units in a merge** (1.125.0): a degree written with few decimals is a degree, and a model that names no unit of a kind
  takes the other's when it counts nothing in it or when that is SI's own (`units_taken`). `convert_units(model, like)` gives a copy of
  a model in another's units, for a host that merges by itself.
- **Bounds tried on the core** (1.126.0): a test tries every number, count and value list of the catalogue just outside its bound, without a
  validator. `create_objective` refuses more ids than the catalogue allows, and a door type's `threshold_depth` or `casing_depth` of 0.
- **Two versions compared faster** (1.126.0): `compare_versions` compares the rows to the byte, and answers as before in less than half the time.
- **Rows with too few arguments** (1.126.0): `compare_versions` reads the files whole when a part of them cannot be read (`why` is `unread`), and
  `check_changes` and `broken_rules` name the instances they could not check whole (`unread`); a row with a wrong number of arguments is a finding.
- **Sets keep their order** (1.126.0): what a relationship, a layer or the units held stays in its order when IfcOpenShell's API writes it anew,
  and new instances come last by STEP id; an order that a step gives, such as a schedule's tasks, stands. The first `compute_quantities` in a process derives the same GlobalIds as the later ones. The same steps on the same file give the same rows.
- **Outlines round their holes** (1.127.0, catalogue 1.109.0): `edit_element` with `outline` keeps the holes of a profile where they are, in a slab
  and in a standing element, and refuses an outline that a hole would come outside of or touch. The quantities of such a profile are exact.
- **Sharp corners of leaning and curved walls** (1.127.0, catalogue 1.109.0): a corner under 60 degrees is mitred there too, and its point is cut off
  along the corner's own edge. A plane that would cut a curved wall elsewhere too leaves the point, and a note says so.
- **An underside tried where edges cross** (1.127.0): `create_surface_layer` and `edit_surface_layer` try the underside against the surface where
  their triangles' edges cross as well, so that nothing can come up through a folded surface.
- **Mirrored assemblies** (1.127.0): a mirrored whole is updated the right way, and a mirrored door without a type has its hinges on the right side.
- **Doors go with their openings** (1.127.1): a door or window that only a copy has goes with its opening in `update_alike_assemblies`, which counts it
  as removed and so asks for `confirm`. `delete_elements` takes what fills an opening that is deleted itself, and the doors and windows in the
  walls of an assembly; before, they were left loose in the storey.
- **Slabs with holes that slope, fall and are mirrored** (1.128.0, catalogue 1.110.0): `edit_element`'s `slope`, `falls` and `level`, `mirror_elements`,
  `extend_walls` and `change_type` take a slab whose profile has holes. They keep their places and stay plumb; a round one is drawn in straight
  pieces where the top is not level. `split_slab` refuses such a slab.
- **Surveyed points and swept areas** (1.128.0, catalogue 1.110.0): `create_annotation` writes points or an area that say something and are no building
  part as an `IfcAnnotation`, SURVEY for what was surveyed; a swept area can be assigned to its vehicle. A line of sight is `create_line`'s, with its
  distances and angles in Pset_AnnotationLineOfSight by `set_properties`.
- **Bodies cut with a cylinder or a cone** (1.128.0) are also measured cut in courtyards, wall lines and the copies after a view.
- **Elements without a placement** (1.128.0): `append_element` and `mirror_elements` refuse an element that has none in words, and `split_slab` takes a slab without one.
- **A person alone as an actor** (1.129.0): `assign_actor` with an organisation no longer stops in a model that has an actor who is a person
  without one.
- **Openings closed and sawn out** (1.129.0, catalogue 1.111.0): `fill_wall_opening` puts a piece of wall in an opening of a wall, NEW where it closes
  the opening and DEMOLISH where it is sawn out for a new one: an `IfcWall` that fills the opening (`IfcRelFillsElement`), with its shape, round too,
  through the wall's thickness, and with the wall's layers or a type of its own. It joins no wall, leaves the wall's quantities as they are, follows the
  wall and the opening, goes with a copy of the wall, and bounds the room in place of a door or window whose status is DEMOLISH.
  An opening without a status gets the one that goes with the piece.
- **Points with a name each** (1.129.0, catalogue 1.111.0): `create_elements` repeats `create_annotation`, such as for a surveyor's points.
- **The area of surfaces** (1.129.0): a road or a layer whose section changes along the way gets the area of its surfaces in its base quantities, and a
  pavement that of its upper side.
- **The room a door or window bounds** (1.130.0) is found from the middle of its opening, wherever in it the file places the door or window.
- **Openings along a curved wall** (1.130.0): `transform_elements`, `rotate_elements` and `copy_elements` turn a door, a window or an opening with the wall, and
  refuse a move that takes it out of the wall, with the offset that lies nearest.
- **Markings go with the whole** (1.130.0): `delete_elements` takes the markings on the parts of what is deleted too, such as the lane line on a pavement's
  course, which was left without what it lay on, and names them in `deleted`.
- **Markings divided with the road** (1.131.0, catalogue 1.112.0): `split_along` divides a marking that reaches across a cut, so that a lane line stays on the parts of the road
  that remain when a junction takes one away. A symbol, or a shape that is not flat faces, goes whole with the part its middle lies on. Notes tell of dashes
  that became shorter, and of a Length that is taken away because it cannot be shared out.
- **Several doors or windows in one opening** (1.131.0) each bound the room their own body stands in, and one that moves while its wall is bent keeps to
  the room it then stands in, also when the room keeps its outline.
- **What is asked for and what is ordered** (1.131.0, catalogue 1.112.0): `create_action_request` writes something asked for, such as a fault reported
  in a room (IfcActionRequest), and `create_project_order` the order that answers it (IfcProjectOrder), with what each is about and the tasks that
  carry it out (IfcRelAssignsToControl). `create_task` takes `procedures`, the points of the task (IfcProcedure), which go with it. Neither has a
  field for who asked, since that is personal data. A copy of an element is not reported with its original, but each piece of one that is divided is.
- **A frame counted once** (1.132.0): `create_wall_framing` says with an IfcRelInterferesElements (ImpliedOrder true) that the frame lies within the wall,
  and the wall's NetVolume is counted without it. The facts leave out the parts of a type, which have no shape of their own in the building.
- **What is divided keeps what it was under** (1.132.0, catalogue 1.112.1): both parts of a divided room come under the zones, groups, systems, tasks, cost items, requests,
  orders, permits, classes, documents and objectives of the room, and a cost item that follows a quantity follows that of every piece of a divided element.
- **A window's room** (1.132.0) stays when the window moves in a later change than its wall.
- **Closer to the Reference View** (1.132.0): the copy writes the arcs of a grid as arcs of three points, leaves out properties that refer to values over
  time and says so, and keeps the map conversion when a plan that nothing is drawn in is left out.
- **A type made of parts** (1.133.0, catalogue 1.112.2): `define_type_from_element` makes a type of a whole that is drawn as parts, such as a road sign, a steel node or a door
  of a frame, a leaf and a handle. Alike parts get the same type, and the type holds a part without a shape for each, which says where it stands. `create_element` and
  `create_opening` set out the parts with every occurrence, drawn by their own types and tied to the type's (IfcRelDefinesByObject). It needs IFC4 or later.
- **More to compare by** (1.133.0): `compare_versions` tells the length units of the two files (`unit_scale`), how far a part moved and turned (`moved`), which wall an opening,
  a door or a window is in (`host`), and the parts that only got a new GlobalId (`replaced`).
- **Walls built up in parts, and back** (1.134.0, catalogue 1.113.0): `layers_to_parts` makes studs with insulation between them, sheets, claddings and
  what else each layer is of an upright straight wall, by a rule per layer. The parts are the wall's (IfcRelAggregates) and its body; the wall keeps its
  GlobalId, openings, joints and rooms, its type the layers, and a FootPrint and a Box its outline. `parts_to_layers` takes it back to the same body, and
  first names what the layers cannot say. Meanwhile what changes the wall's form or openings is refused. Walls that curve, lean or are cut by a roof are not taken.
- **A later schema, sooner** (1.135.0): `migrate_schema` takes over what is written alike in both schemas and makes only the rest anew. 50 MB in IFC4 became IFC4X3 in 4.5 s
  instead of 66 s, with the same result. An IFC2X3 approval's date, a metric's date and a material's yes or no now come along.
- **What an objective is for** (1.135.0, catalogue 1.114.0): `create_objective` and `edit_objective` take `intent`, `creating_actor` (an organisation, never a person) and `standard`, the
  document it comes from, which objectives of the same identification and edition share. `ChangeSet.objective_facts` reads them. IFC2X3 cannot tie a document to an objective.
- **A cost counted once** (1.135.0): a cost item that covers a whole and its parts counts one of them. It is counted again when something in it is deleted, and a note names an item
  that counts by a quantity of an element's old shape.
- **Small faults** (1.135.0): the core logs why a solid's volume cannot be reckoned, says that copies lie on what they were copied from only when they still do after the last step,
  and no longer offers the deprecated wall kind ELEMENTEDWALL in IFC4.
- **A type that follows its occurrence** (1.136.0, catalogue 1.115.0): `update_type_from_element` makes a type of parts as one of its occurrences is now, with parts moved, added,
  taken away or of another type, and the others follow part by part with their GlobalIds. What an occurrence has of its own stays, and the notes name it.
  `ChangeSet.type_update_facts` tells how many follow and what is kept before anything is written.
- **Longer descriptions** (1.136.0, catalogue 1.115.0): a description, which IFC sets no limit for (IfcText), may be 2000 characters (`description_length`) instead of 200 or 255.
  A longer one is shortened with a note, as before.
- **A judgement tied to its requirement** (1.137.0, catalogue 1.116.0): `set_approval` takes `objective` and `metric`, by name or id, and ties the approval to the requirement it answers
  (IfcResourceApprovalRelationship, IFC4 and later). `ChangeSet.approval_facts` reads status, date, reason, objects and requirements; names only with `people=True`. An approval
  goes with the last object it is about.
- **How far an upgrade has come** (1.137.0): `migrate_schema(model, schema, progress=f)` calls `f(done, total)` a few times a second. What f raises stops the work, and the
  model is as it was.
- **Doors and windows built up in parts, and back** (1.137.0, catalogue 1.116.0): `fill_to_parts` divides a type that `define_type` drew into frame, leaf or sash, glass, handle and
  threshold, as parts of the type and of its occurrences; `parts_to_fill` draws it as one again and refuses what that form cannot say unless `lose` is true. For swinging doors
  with one leaf and windows with one pane; the rest is refused with a reason. `ChangeSet.fill_split_facts` tells it before.
- **Floors and roofs built up in parts, and back** (1.138.0, catalogue 1.117.0): `layers_to_parts` and `parts_to_layers` take slabs too, level or sloping one way,
  a roof's slabs among them. A frame is joists or rafters with a member along each edge and trimmers and headers round each opening; `direction` turns the joists of a level slab.
  The slab's solid stays untouched under the name Reference, which is no body, so that the same body comes back. Slabs that fall toward drains or are cut are not taken.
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
- **Classes that look wrong** (1.142.0): `suspect_classes(model)` lists what seems to have the wrong IFC class, by ten rules on shape, place, relationships and names: what
  fills an opening or stands in a hole of a wall and is neither a door nor a window, doors and windows taken for each other, slabs that stand, walls that lie, beams and
  columns taken for each other, solid bodies the size of a room, places the walls enclose without an IfcSpace, spaces over each other or without walls, and names in Swedish,
  English and German that say another class. Each finding is a suspicion with its reason, how sure it is (`high`, `likely`, `uncertain`), what was measured and the class
  proposed; `steps` are the `change_class` steps that would make the change, each to take or leave, and `room_steps` the `create_spaces` steps for the places; nothing is changed. A shaft without a floor, a courtyard, a balcony, a plinth, a sloping
  slab and the parts of a whole are left alone. Also `ifc-model-ops suspects` and the MCP server's `suspect_classes`.
- **Next:** the AI tools, constants and the operation reference generated from the catalogue.

Check the catalogue and the core from the repository's root (Python 3.11 or later; the tests that apply operations need
IfcOpenShell and are skipped without it):

    python -I tools/check_catalogue.py
    python -I tools/operation_fields.py
    python -I tools/conformance.py
    python -I -m unittest discover -s tests

## Command line and MCP server

Version: comes with 1.40.0. Scripts and local AI agents can use the operations without a browser, through a command line and an
MCP server. Both are installed with the package (`ifc_model_ops_cli.py` and `ifc_model_ops_mcp.py` beside the core) and need
IfcOpenShell only to open, change and write models. They read and write only the files whose paths they are given, and never use
the network.

The command line, `ifc-model-ops` (or `python -m ifc_model_ops_cli`):

    ifc-model-ops ops [--json]                       the catalogue's operations: name, effect and since
    ifc-model-ops describe create_wall               an operation's schema, limits and examples, as JSON
    ifc-model-ops check steps.json                   the steps against the catalogue's schemas and limits, without a model
    ifc-model-ops apply in.ifc steps.json -o out.ifc [--changeset-id ID] [--dry-run] [--library [NAME=]types.ifc]...
    ifc-model-ops suspects in.ifc [--rule RULE]... [--limit N]
                                                     what seems to have the wrong class, with why, and the steps that would change it
    ifc-model-ops merge base.ifc other.ifc... -o out.ifc [--guid-conflict new|base|other] [--placement map|origin] [--units same|convert]
                       [--merge-named all|materials,material_sets,types,classifications]

A steps file is a JSON list of steps, each `{"tool": <operation>, ...its arguments}` as in a change set, or an object with that
list as `steps` and optionally a `changeset_id`. `apply` checks the steps against the catalogue, applies them with the core and
prints JSON: per step what it created (with the ref and the GlobalId), changed and deleted, the classes it made and the schema
findings on its elements; `after_steps` for the work after the steps (joins, quantities); `refs`, each ref's GlobalId; `summary`,
the classes and counts created, changed and deleted; the core's `notes`; and the findings of the schema check of the whole model.
`--dry-run` applies in memory and writes nothing. With `--changeset-id` the new GlobalIds are derived from the id, so that a
replay gives the same ones and a change set applied once is refused the second time. `--library` opens an .ifc file that steps take
types and elements of (`append_type`, `update_type`, `lift_type`, `append_element`), under NAME or the file's name without .ifc, which
a step gives in `library` (1.78.0); the file is only read. `merge` merges the files with
`merge_models` (above), the first as the base and the others in their order, writes the result and prints the report as JSON with
`ok` and `output`. The exit code is 0 when all went well, 1 when the catalogue or the core refused a step or the models, and 2 for
a usage or file error. `--version` and `--help` show the attribution.

The MCP server, `ifc-model-ops-mcp` (or `python -m ifc_model_ops_mcp`), speaks JSON-RPC 2.0 over standard input and output, one
message per line (initialize, notifications/initialized, ping, tools/list, tools/call), and is written with the standard library
alone. Its tools:

- `list_operations` and `describe_operation {name}`: the catalogue.
- `open_model {path}`: an .ifc file opened in a session; returns the session id, the schema and the storeys.
- `preview_changeset {session, steps, changeset_id, libraries}`: the steps applied to a copy of the model, reported as `apply` reports
  them; the model stays as it was. `libraries` is {name: path} of the .ifc files that steps name in `library` (1.78.0).
- `apply_changeset {session, steps, changeset_id, libraries}`: the same applied to the session's model, all steps or, when one is refused,
  none.
- `save_model {session, path}`: the model written to an .ifc file; `model_facts {session}`: the core's `facts`;
  `close_model {session}`.
- `suspect_classes {session, rules, limit}`: what seems to have the wrong class, and the steps that would change it (1.142.0).

`open_model` and `save_model` refuse a path that does not end in `.ifc`. An MCP client starts the server as a command, for
example with Claude Code `claude mcp add ifc-model-ops -- ifc-model-ops-mcp` where the package is installed, or without
installing it:

    uv run --with ifcopenshell --with "ifc-model-ops @ git+https://github.com/marwiss/ifc-model-ops@v1.142.0" ifc-model-ops-mcp

Errors, in both, are objects `{code, message, step, field, hint}`. `code` is one of `validation_error`, `unknown_operation`,
`limit_exceeded` (a limit of the catalogue, named in the hint), `not_found`, `model_error`, `already_applied`, `invalid_path`,
`file_error`, `usage_error`, `unknown_session`, `unknown_tool` and `internal_error`; `step` counts the steps from 1, as the core's
messages do; `field` is the JSON path of the argument at fault when it is known, such as `steps[1].storey` (the index from 0, as
JSON paths count); `hint` says what to do. The core's message is kept as it is. In the MCP server a tool that fails returns
`isError` with `{"error": …}` (and, for a refused change set, every `errors` and the `steps_done` before it); an unknown tool or
method is a JSON-RPC error with the object as its `data`.

## Licence

ifc-model-ops is licensed under the GNU Affero General Public License v3.0 or later ([LICENSE](LICENSE)), with the additional terms
below, given under section 7 of that licence. They are part of the licence of every copy and must be kept with it.

### Attribution (section 7 b)

Every work that contains ifc-model-ops or a part of it, modified or not, must show its users this attribution
([NOTICE](NOTICE)):

> Uses ifc-model-ops, https://github.com/marwiss/ifc-model-ops, licensed under AGPL-3.0-or-later.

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
