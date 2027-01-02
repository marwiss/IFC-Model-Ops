# Changes

What each version of ifc-model-ops brought, the latest last. Notes of earlier versions are in the
[releases](https://github.com/marwiss/IFC-Model-Ops/releases); the full notes of every version up to 1.137.0 are in
[that version's README](https://github.com/marwiss/IFC-Model-Ops/blob/v1.137.0/README.md).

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
- **Slabs with falls over a level underside, in parts** (1.156.0, catalogue 1.130.0): `layers_to_parts` takes a slab that falls toward drains and whose underside is level, when one of its rules has `taper`: that
  layer, such as tapered insulation or a screed, is as thick as the type says at the edges and thinner toward the drains. The layers over it follow the top and those under it are level. `create_slab` and
  `edit_element` give such a slab a type with layers, which was refused before; it has no layer set usage, since that says one thickness all over. `parts_to_layers` takes it back to the same body.
- **How far a comparison has come** (1.156.0): `compare_versions` takes `progress`, a function that is told of the elements read and that ends the comparison by raising an exception.
- **Closed paths end on their first point** (1.156.1): a railing, a handrail, a beam, a kerb, a covering, a pipe and a reinforcing bar along a path that ends where it begins had an axis that ended on a copy of
  the path's first point, which buildingSMART's rule GEM111 refuses. It ends on the point itself now.
- **A typed slab with falls over a level underside follows its type** (1.156.1): `edit_type` draws it anew when the layers get another thickness, and refuses the change when a drain would go through it.
  Its base quantities no longer keep the `Width` from before the falls, since it is not of one thickness.
- **Only what was asked for is written** (1.156.2): from the second change set on, with `history`, every object of the file that had no owner history was given one, though nobody had touched it: a change of one
  description wrote hundreds of rows, said that the application owned them, and made merges conflict. In IFC4 and later, where an owner history is optional, what had none has none now, also an element that is
  changed: IfcOwnerHistory cannot say who changed something without saying who owns it, which application made it and when. One that has a history gets it updated as before, what is made gets one, and in
  IFC2X3 every object has one. The application and the user are written only when a history names them.
- **Space boundaries that are as they were stay** (1.156.2): when a wall moves, the boundaries of the rooms beside it keep their instances and GlobalIds, and those whose face is the same their geometry.
- **The joins of walls stay when they are the same** (1.156.3): a wall that moves or gets another thickness keeps the IfcRelConnectsPathElements to the walls it still meets, with
  their GlobalIds, rows, names and owner histories; they were made anew before. A room named in `compute_space_boundaries` whose boundaries came out as they were is no longer among the changed.
- **A room's height** (1.157.0, catalogue 1.131.0): `edit_element` takes `height` for an IfcSpace, from its floor up. Its body, its base quantities that follow the height and its boundaries go along, and it
  keeps its GlobalId; `get_parameters` reads it. When a level slab is made, moved or changed so that rooms below reach into it, a note says how far, and the height that ends under it. Nothing is changed by itself.
- **Walls follow their roof** (1.158.0, catalogue 1.132.0): when `edit_element` changes a roof, the walls that `extend_walls` connected to it are fitted under it in the same step, and keep their GlobalIds, openings, joins and
  connection. A note names them. A wall that cannot follow keeps its shape, with a note that says why and gives the step that fits it; so do the walls of a roof moved with `transform_elements`.
- **Walls follow their slab, and what is moved** (1.159.0, catalogue 1.133.0): the walls that `extend_walls` connected to a slab follow it as those of a roof do, when its thickness, top, outline or type changes. When a roof or a slab is moved, its
  walls follow at the end of the change set, unless they moved with it or got another height there. In 1.158.0 a moved roof left its walls, with a note.
- **A schedule keeps the start it was given** (1.160.0, catalogue 1.134.0): `create_work_schedule` with a start before the first task, or a file with one, keeps it when tasks are made, moved, given other days or removed. A start that came
  from the tasks or is the time the schedule was made still follows them, and a task before the start still moves it. `read_element` also gives the documents tied to an object, the tasks and logbook entries about it, and of a task its days and elements.
- **A schedule keeps the finish it was given** (1.161.0, catalogue 1.135.0): as with the start in 1.160.0, a finish after the last task stays when tasks are made, moved, given other days or removed. A finish that came from
  the tasks still follows them, and a task that ends after the finish still moves it.
- **Footings lie under the slab on ground** (1.162.0, catalogue 1.136.0): `create_footings` without `below` puts the top of a footing at the underside of a slab that the wall stands on, where the footing would otherwise lie in the slab,
  and a note says how far down; `below` 0 keeps it at the wall's base, and a note says when a given `below` puts it in a slab. The end of a footing that meets no other of the step reaches as far as the wall's body, so that nothing is missing in a corner.
- **What a library's file says of itself** (1.163.0, catalogue 1.137.0): `set_library_information` writes the library's name, description, version, date, publisher, address and license in one step, in IFC's own
  entities, so that the file can be shared as it stands. `read_library_information` reads them, in Python, on the command line and in the MCP server, and says what is missing. `append_type` and `update_type` take them for
  a type's origin when the program that opened the library does not say them. The same step twice changes nothing. What types have too is left to them, a library that says
  something more than once is refused with a list of it, and an address must begin with https:// and have no user name or password in it.
- **Where rooms and elements stand** (1.164.0, catalogue 1.138.0): `list_rooms` gives each room's `outline`, its corners, and `floor`, how high it begins, and with `contents` also the doors and windows in its walls: those the
  file's room boundaries name, and of the others those with the room in front of them or behind them. `read_element` gives `place`: the storey, the origin, the rotation and the bounds of the shape. All are in metres in the storey's
  plane, as the steps take them. The catalogue says what `z` is in `create_element`: the underside of what stands, and the middle of the profile of what lies.
- **The gap under a door's leaf** (1.165.0, catalogue 1.139.0): `define_type` and `edit_fill_type` take `leaf_gap`, 0 to 0.1 m from the top of the threshold, or from the floor without one. The leaf's underside is raised, and its top,
  the handles, the lining and the opening stay. IFC has no property for it, so the form alone says it, and `fill_type_facts` reads it from there; when the form is not one it can be read from, `leaf_gap` is null, and a note says so when the
  type is drawn anew. It stays when the type changes, and through `fill_to_parts` and `parts_to_fill`, which now also takes a leaf that was raised in its own type. In IFC2X3 `edit_fill_type` keeps the depth of a door's leaf, which it
  drew at the usual 35 mm before.
- **A room fitted to its walls as they stand** (1.166.0, catalogue 1.140.0): `fit_spaces` draws the rooms named by `ids` anew to the walls round them, as after a merge in which both sides moved walls of the same room. Each keeps its GlobalId,
  name, properties and height; its base quantities and boundaries are made anew, and a note says the area before and after. It is refused, with why, when the walls do not close a room, when another room lies in the same one, and when walls
  part it into several. A storey's gross area (GFA) is not taken for a room, and a room with arcs that fits its walls keeps them.
- **What a merge left behind** (1.167.0): `stale_values(a, b)` names the base quantities and the room boundaries that do not follow the forms, as when one side raised a wall and the other measured it on the form it had. a is the version before
  and b the one after. Only the elements whose form, openings, parts, quantities or boundaries differ between them are measured, with the rooms beside them, and what did not hold in a already is left out. Each quantity comes with what the file
  `says` and what is `measured`. `untried` counts what could not be compared, and `ok` is null, with `why`, when nothing could be: `many` for more than `max_elements` elements (2000 unless another number is given). Neither file is changed.
- **Quantities that follow the form** (1.168.0): `create_dormer`, `edit_type`, `swap_fill`, `move_opening` and `edit_element` on an opening left quantities of the old form when an element had been measured: the net area and volume
  of the roof's slab and the net area of the roof, the depth and volume of the openings, and their size. Each quantity that is there is now counted anew after the steps, and one that can no longer be counted is taken away with a note.
  None is written that was not there, and a set that is shared, or measured by another method, is left alone. The net area of a slab with a dormer's opening is that of the slab's own face, as its gross area is, and not that of the plan.
- **The net area of a roof with an opening** (1.169.0): the net area of the whole roof is counted anew when it is there, as the sum of its slabs', by every step that changes one of its slabs or an opening in it: `create_slab_opening`,
  `edit_element` and `delete_elements` left it as it was. The quantities of an opening that was measured follow each step that draws it anew, such as another thickness or type of its wall.
- **A change that follows what it touches** (1.170.0): a host that keeps a model open can hand `ChangeSet` what it knows of the whole of it, `known=Known(model)`, and what is done to it, `touched=Touched(model, known)`. The change set then goes through
  what it touched and made instead of every object of the model, and `findings(ids=...)` asks what is known who shares a GlobalId. The report and the file are the same, and without the two nothing is changed. `Touched.back()` takes a change back, and
  `Known.advance(touched)`, after `Touched.let_go()` and `ChangeSet.clear_loose()`, keeps the model as the change left it; both put the inverse attributes back in the order they had. The host promises that nothing is done to the model without Touched knowing
  it. `Known(model, check=True)` has every change set read the model first and compare: when something was done untold it goes by the model alone, and `ChangeSet.known_fault` says why. `tests/both_ways.py` tries every change set of the suite both ways. `broken_rules(files=True)` tries the
  rules of the file as a whole as well, and then finds near a change all that the rules find in the whole file.
- **The same file each time** (1.170.0): a change set with an id gives the walls' joins the same GlobalIds each time it is applied, also where one step made a join and a later one undid it.
  In 1.156.3 to 1.169.0 such a join (IfcRelConnectsPathElements) got a GlobalId at random, so that a proposal and its approval gave different files. The files were sound: the joins were of the
  same walls, in the same way, each with a GlobalId of its own.
- **A step writes what it was asked for** (1.171.0): a step that leaves the form alone, such as a name, a property, a material, a classification, a status, a document or another storey, is not followed
  by anything else. Before, the work after the steps went by everything a change set had touched: a renamed wall got a Qto_ set, a classified roof slab or a door got IsExternal, a room got its boundaries
  anew, and the plan symbol of a named door was drawn again. The base quantities, IsExternal, the space boundaries, the casings and the plan symbols follow the elements that were made or whose form or place
  a step changed. What `set_properties` says of IsExternal stands; it was written over from the storey's topology. A new material leaves the quantities as they are: the core writes no weight, and one the file
  has is to be written anew by who wrote it. An interference that says that a frame lies within a wall changes the wall's net volume, which is written. An IfcRelDefinesByTemplate that had no property set in the file is left. `compute_quantities` and `compute_space_boundaries` write what was left out, when it is wanted.
- **A new material for an IfcWallStandardCase** (1.171.0): `assign` gives an element of a StandardCase class its material as one layer, as thick as those it had together, or as the profiles it had, in
  a usage that lies as before. Before it got the material alone, which the schema does not allow for those classes (HasMaterialLayerSetUsage). Its type keeps its layers.
- **A type keeps its form when its wall gets another** (1.171.0): ArchiCAD writes a wall's shape once, as the wall's own and as its type's (IfcRepresentationMap). An element that shares its shape so gets one of its own,
  with its styles and layers, before a step changes it. Before, a new height or another join of the wall changed the type too, and so everything else drawn by it.
- **A wall that gets another height is as external as it was** (1.172.0): `edit_element` with a wall's height, and nothing that moves it in the plan or changes how thick it is, writes no IsExternal from the storey's
  topology and says nothing of it. Before, a wall whose file did not say got one. The topology is then not read either, which was most of the time such a step took in a large model.
- **What is known of a whole model, from a host that read the file itself** (1.172.0): `Known(model, told={"count", "guids", "void", "unowned"})` takes it as it is said, and asks the model for nothing. The
  numbers in `guids` are the CRC-32 of each GlobalId above its STEP id (`Known.packed`), which any language can count out. A model of 290 MB took seven to eight seconds to be asked.
- **Slabs drawn by other programs** (1.173.0, catalogue 1.141.0): Revit writes a floor with its profile's z axis down, and one of four corners as a rectangle. `edit_element`, `split_slab`, `mirror_elements` and a wall under the slab now read it, and a step that
  changes its form draws it as `create_slab` does, the same in space, before it changes it. A slab that is not an outline extruded straight up or down is still refused, and the refusal says what it is: only faces, cut, standing, or sloping with
  its edges at right angles to its top. Its thickness and outline are not guessed from its faces.
- **The width and height of doors and windows drawn by other programs, or by a type** (1.173.0): `edit_element` with width, height, offset or sill takes an opening that Revit or ArchiCAD drew, through a straight wall, and a door or window whose shape
  is its type's. The panes and leaves grow, each by its share, and frames, linings and handles keep their sizes; a door's handle keeps its height above the floor. **The other doors and windows of the type keep their size and their
  shape**: the one that is changed gets a copy of the type, with a GlobalId of its own and the new size in its name, and a note says so. Another that is given the same size gets the same type. When it is the only one of its type the type is changed, and
  a type whose doors and windows already have several sizes, as ArchiCAD's may, stays theirs and gets one more shape. An opening that is not rectangular or not in a wall, a wall that is cut, curved or leaning, and
  a form with a slanting or curved edge where it would grow are refused with the reason. A plan drawing with a door's swing cannot be stretched and is taken off with a note. Properties of other programs that say the old size are named, and left.
- **A door or window type that gives no lining depth** (1.173.0): `create_opening` and `swap_fill` read from the type's shape where it stands in the wall, flush with its face, or in the middle when it is deeper than the wall. Before, it stood out from the wall's
  face. A shape drawn about its middle, as ArchiCAD's are, is placed in the opening, where it stood half its width beside it.
- **A type drawn about its middle is not drawn anew from its side** (1.173.0): `edit_fill_type` on a door or window type that ArchiCAD drew about its middle, or for several sizes, moved its doors and windows half their width out of their openings, or gave
  them all one size. It is now refused with the reason. One without a lining depth keeps its face in the wall where it was. The catalogue's descriptions say of slabs, openings, doors, windows and their types which of other programs' forms an operation takes, and which it refuses.
- **A door or window that says another size than its hole** (1.174.0): `parameters` gives its own width and height, which `edit_element` takes since 1.173.0, where it gave the hole's; what is read can be given back. The opening still
  gives the hole's, and offset and sill are always the hole's. When its frame leaves no room, `edit_element` says the size that was given, and the least it can have, in the same measure.
- **The form of what is built up in parts changed in one change set** (1.175.0, catalogue 1.142.0): `parts_to_layers`, the change, and `layers_to_parts` with `layers` null build a wall or a slab up again by the rule each layer had: spacing, sizes, the
  way the joists run, material, what fills the bays and the width of the sheets, read from the parts themselves, since IFC has no place for the rules. Nothing is guessed: a frame that was changed by hand gives no rule, and a wall too short to tell the
  spacing says so in a note. `ChangeSet.layer_parts_facts` tells before anything is changed the rules, what is not certain, what is lost, and how many parts are made anew with GlobalIds of their own.
- **A slab that another element or a plane cuts, in parts** (1.176.0, catalogue 1.143.0): `layers_to_parts` lays its parts out as in the whole slab and cuts each as the slab is cut there, in the same planes and by copies of the same
  bodies; a part of which nothing would be left is not made. `parts_to_layers` gives the same cut body back, and says first when a part is cut otherwise than the slab. A slab that falls toward drains and is cut too, and one joined to another body,
  are refused with the reason. No member is laid along the cut, for the rules say nothing of it.
- **Joists and sheets along a curved edge, and in slabs with falls toward drains** (1.177.0, catalogue 1.144.0): `layers_to_parts` ends joists and sheets of a width at the arc of a slab's edge, written as an arc, and bends one member along it.
  In a slab that falls toward drains, sheets of a width follow the top and are sawn along the lines between the drains, and joists and sheets lie in the level layers under the one that takes up the fall. A joist in a layer that follows the fall
  is refused, since it would have to bend. The length of a member with slanting ends was written as the thickness of its layer, and is now its own.
- **How many parts a slab becomes, told before** (1.178.0): `ChangeSet.layer_parts_facts` takes `layers`, a rule per layer, and then tells what `layers_to_parts` would make of each slab: how many joists, sheets and other
  parts, what the step would say, or why it would refuse. The step itself is carried out on a copy of the slab alone, so the number is the one it gives, also for a slab that is cut, has curved edges or falls toward drains,
  and the model is not changed. Walls are not counted so, since their parts follow the walls they meet. The catalogue is as in 1.177.0.
- **A flat of another file, with its rooms** (1.179.0, catalogue 1.145.0): `append_flat` fetches a whole flat out of another open file in one step: its rooms, the walls round and between them, their doors and windows, and
  what stands in the rooms. A wall that stands here already where the flat has one stays, and the flat's doors and windows are moved into it, so that no wall is there twice. A wall that goes on past the flat is cut at its
  corner. An earlier schema and other units are converted in a copy, and the file itself is never changed. Each thing keeps an IfcLibraryReference with its GlobalId in the file and a print of what the file said of it.
  `read_flat_sources` tells by them whether the source has changed since, and what is otherwise, new or gone there; also on the command line and in the MCP server.
- **The air flow measured at air terminals** (1.180.0, catalogue 1.146.0): `set_measured_air_flow` writes what was measured at each terminal and when, in l/s or m3/h, with the document it comes from. It lies in a performance
  history of the terminal (Pset_AirTerminalPHistory), beside the designed air flow, which is never changed; a value of null takes one off. `set_performance_history` tells the buildings and meters of its history as changed also
  when the step names none.
