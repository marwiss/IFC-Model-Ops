# SPDX-License-Identifier: AGPL-3.0-or-later
# ifc-model-ops, https://github.com/marwiss/ifc-model-ops: the core. Licensed under AGPL-3.0-or-later with the additional terms of
# section 7 in README.md (the attribution every work that contains this file shows its users); Dataspatium uses its copy under its
# own licence (README.md, "Dataspatium").
"""The core of ifc-model-ops: the operations of the catalogue (model-ops.json, form ``dataspatium-tools/1``) on an IFC model with
IfcOpenShell, the topology of the walls, and the guard of the STEP ids.

Nothing here reads or writes files or the network, and nothing depends on Pyodide: a host opens the model, hands it to the core
and writes it. The one file the module reads is the catalogue, and only when ``catalogue()`` is called. IfcOpenShell is imported where it is used, so the module imports with the standard library alone.

- ``ChangeSet(model).apply(ops)`` (``_ChangeSet``) carries out a list of operations, each a JSON object with its tool's name as
  ``tool`` and its arguments beside it, and keeps what it created, changed and deleted (``created``, ``changed``, ``deleted``);
  ``findings()`` is the schema check of the whole model after it. An operation that cannot be applied raises ``ModelOpsError``
  with the step, the tool and why, in English. The core checks the limits of the catalogue itself, so that a client that skips
  the catalogue's validator is held to them too.
- ``topology(model)`` (``_ifc_topology``) gives each storey the rooms its walls enclose, with their areas, walls and neighbours,
  the external walls with their facing, and the walls with an open end (``dangling``) and those it could not read
  (``unread_walls``) by GlobalId.
- ``_ifc_hold_ids`` and ``_ifc_keep_guard`` keep the STEP ids of a document across versions: an IfcDocumentReference named
  StepIdGuard holds the highest id the document has had, so that a deleted instance's id is never given to another.
- ``ChangeSet(model, changeset_id=…)`` derives the GlobalIds its steps make from the id (``derived_global_id``), so that the same
  steps give the same GlobalIds wherever they run; a derived GlobalId the model holds already is refused.
- ``new_model()`` is a new model as a client starts one, and ``facts(model)`` the facts of a model that the conformance cases
  compare (conformance/README.md): what every copy of the core must give for the same steps, on any version of IfcOpenShell.

The names keep those of the code they came from (Dataspatium's ``python/dataspatium.py``, where the core was written, and
Dataregium's copy ``opencde/ifcgraph/ops.py``), so that each copy is a diff away from the others; ``ChangeSet``, ``topology``,
``new_model``, ``facts`` and ``ModelOpsError`` are the public names. A host may subclass ``_ChangeSet``: Dataspatium adds the change proposal (``proposal``),
and Dataregium names the proposer in the owner histories (``owner_settings``).
"""

import math
import re
import sys
import threading

FORM = "dataspatium-tools/1"
__version__ = "1.42.0"


class _NotMirrored(Exception):
    """A geometric item of a form that mirror_item does not mirror (copy_building's mirror maps its representation mirrored)."""


class ModelOpsError(Exception):
    """An operation that cannot be applied, or a model the core cannot read: what and why, in English."""


DataspatiumError = ModelOpsError  # the name the core's code, and the hosts' code before the core moved here, catch it by


# Derived GlobalIds (proposed to Dataregium for ADR 0036): a change set with an id gives every GlobalId its steps make from the id,
# the step's number and the GlobalId's number within the step, so that the preview, a replay and the server give the same element
# the same GlobalId (Praxi: a GlobalId stays). IfcOpenShell's API takes its GlobalIds from ifcopenshell.guid.new when it is called,
# and so does the core: while such a change set applies a step, that function hands out the derived GlobalIds in the thread that
# applies it, and random ones in every other thread and outside the steps.
_GUIDS = threading.local()


def derived_global_id(changeset_id, step, n):
    """The n-th GlobalId that step ``step`` of the change set ``changeset_id`` makes, both counted from 1 (step 0 is the work after
    the steps, such as the walls' joins): the first 128 bits of the SHA-256 of ``'<changeset_id>:<step>:<n>'`` in UTF-8, with the
    version and variant bits of a UUID version 8 (RFC 9562), compressed as IFC's GlobalId."""
    import hashlib
    import ifcopenshell.guid
    b = bytearray(hashlib.sha256(("%s:%d:%d" % (changeset_id, step, n)).encode("utf-8")).digest()[:16])
    b[6] = (b[6] & 0x0F) | 0x80
    b[8] = (b[8] & 0x3F) | 0x80
    return ifcopenshell.guid.compress(b.hex())


def _guid_new():
    take = getattr(_GUIDS, "take", None)
    return take() if take is not None else _guid_new.random()


def _guid_hold():
    """Put _guid_new in the place of ifcopenshell.guid.new, once; it calls the function it replaced for random GlobalIds."""
    import ifcopenshell.guid
    if ifcopenshell.guid.new is not _guid_new:
        _guid_new.random = ifcopenshell.guid.new
        ifcopenshell.guid.new = _guid_new


def _is_na(v):
    if v is None:
        return True
    try:
        if v is getattr(sys.modules.get("pandas"), "NA", object()) or v is getattr(sys.modules.get("pandas"), "NaT", object()):
            return True
    except Exception:
        pass
    return isinstance(v, float) and math.isnan(v)


# The STEP id guard (decision F70 d, the same form as Dataregium's server writes): a loose IfcDocumentReference named StepIdGuard
# whose Identification (ItemReference in IFC2X3; attribute 2 in all three schemas, the name 3) is the highest id the document has
# had, at a fresh id one above it. It keeps the id history in the file itself, so that no writer gives a deleted id again (ifcmerge
# merges three ways on the ids). It is added only when the file's own highest id is below the history's, never edited or moved,
# and of several the highest is kept.
STEP_ID_GUARD = "StepIdGuard"


_ifc_ids = {}  # id(model) -> {"high": the highest id the document has had, "made": the id of the guard made on opening or None}


def _ifc_is_guard(e):
    """Whether an instance is a STEP id guard (its protected id an integer)."""
    try:
        return e.is_a() == "IfcDocumentReference" and e[2] == STEP_ID_GUARD and int(str(e[1]).strip()) >= 0
    except Exception:
        return False


def _ifc_guards(model):
    """The STEP id guards of a model as [(guard, protected id)], lowest id first."""
    try:
        refs = model.by_type("IfcDocumentReference")
    except Exception:
        return []
    return sorted(((e, int(str(e[1]).strip())) for e in refs if _ifc_is_guard(e)), key=lambda g: g[0].id())


def _ifc_new_guard(model, high):
    """A guard of `high` at the fresh id high + 1 (above IfcOpenShell's counter only if that refuses the id)."""
    try:
        return model.create_entity("IfcDocumentReference", None, str(int(high)), STEP_ID_GUARD, id=int(high) + 1)
    except Exception:
        return model.create_entity("IfcDocumentReference", None, str(int(high)), STEP_ID_GUARD)


def _ifc_hold_ids(model, known=0):
    """Hold the model's id history while it is changed: the highest id it has had is the most of `known` (the dataset's, which
    data/model keeps), the file's own highest and its guards' ids and protected ids. When the file's own is below that, a guard is
    made at once, which also makes IfcOpenShell number new instances above it; _ifc_keep_guard decides before writing whether it
    stays. Returns the model."""
    top = int(model.get_max_id() or 0)  # freshly opened: the file's highest id
    high = max(int(known or 0), top)
    for g, n in _ifc_guards(model):
        high = max(high, n, g.id())
    made = _ifc_new_guard(model, high).id() if top < high else None
    _ifc_ids[id(model)] = {"high": high, "made": made}
    return model


def _ifc_keep_guard(model, source=None):
    """Before writing a model held by _ifc_hold_ids (`source` when the written model is another one): a guard only when the file's
    own highest id is below the highest the document has had (the one made on opening stays then and goes otherwise; a new one when
    the change deleted the highest), and of several guards only the highest. Returns the model."""
    state = _ifc_ids.pop(id(source if source is not None else model), None) or {}
    made = state.get("made") if source is None or source is model else None
    high = int(state.get("high") or 0)
    for g, n in _ifc_guards(model):
        if g.id() != made:
            high = max(high, n, g.id())
    top = max((e.id() for e in model if e.id() != made), default=0)
    if made is not None and top >= high:
        try:
            model.remove(model.by_id(made))
        except Exception:
            pass
    elif made is None and top < high:
        _ifc_new_guard(model, high)
    for g, _ in _ifc_guards(model)[:-1]:
        if not model.get_inverse(g):
            model.remove(g)
    return model


def _ifc_text(v):
    return None if v is None else str(v)


def _ifc_value(v):
    if _is_na(v):
        return None
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, int):
        return int(v)
    if isinstance(v, float):
        return float(v)
    return str(v)


# ---- the change set of "Ändra med AI" ---------------------------------------------------------
# The AI's write tools never touch the model themselves: they fill a change set (a JSON list of operations) that the person
# previews and approves in the app; only then does _ifc_changeset() apply it, as a recipe step with undo. Lengths are metres and
# are scaled to the file's unit. A created element gets a ref ("new-1", "new-2", ...) in the order of the operations
# create_wall, create_slab, create_roof and create_opening, so that a later operation can name it before the file has given it an id;
# so does the type of define_type, which create_wall, create_slab and create_roof name as their type, and the element of create_element,
# which create_element names as part_of or host and whose type is a define_type ref as well.


def _cs_num(op, key, default=None, positive=False, unit="metres"):
    v = op.get(key)
    if v is None:
        if default is None:
            raise DataspatiumError("%s is required (%s)" % (key, unit))
        v = default
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise DataspatiumError("%s must be a number (%s)" % (key, unit))
    if positive and v <= 0:
        raise DataspatiumError("%s must be greater than zero" % key)
    return v


def _cs_xy(value, key):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise DataspatiumError("%s must be [x, y] in metres" % key)
    try:
        return float(value[0]), float(value[1])
    except (TypeError, ValueError):
        raise DataspatiumError("%s must be [x, y] in metres" % key)


def _cs_railing_posts(path, spacing):
    """A railing's posts along a path of (x, y) points (create_railing): one at every point, and between two points evenly as many
    as keep them at most `spacing` apart; a closed path (its last point its first) gets no second post at its start. Returns the
    posts as (x, y, dx, dy), each turned along its segment (the segment before the last point), and the path's length."""
    pts = [tuple(p) for p in path]
    closed = len(pts) > 2 and pts[0] == pts[-1]
    posts, length = [], 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        dx, dy = (x1 - x0) / seg, (y1 - y0) / seg
        n = max(1, int(math.ceil(seg / spacing - 1e-9)))
        posts += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, dx, dy) for k in range(n)]
        length += seg
    if not closed:
        x0, y0 = pts[-2]
        x1, y1 = pts[-1]
        seg = math.hypot(x1 - x0, y1 - y0)
        posts.append((x1, y1, (x1 - x0) / seg, (y1 - y0) / seg))
    return posts, length


def _cs_label(i):
    """A, B, ..., Z, AA, AB, ... for the grid's axes along X."""
    out = ""
    i += 1
    while i > 0:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def _cs_angle(degrees):
    """An IfcCompoundPlaneAngleMeasure: degrees, minutes, seconds and millionths of a second, every part carrying the sign."""
    sign = -1 if float(degrees) < 0 else 1
    micro = int(round(abs(float(degrees)) * 3600.0 * 1000000.0))
    d, micro = divmod(micro, 3600 * 1000000)
    m, micro = divmod(micro, 60 * 1000000)
    s, micro = divmod(micro, 1000000)
    return [sign * d, sign * m, sign * s, sign * micro]


# SWEREF 99's twelve local zones in the order of their EPSG codes 3007 to 3018; the compound codes with RH 2000 heights follow the
# same order: 5845 is SWEREF 99 TM + RH 2000 (3006) and 5846 to 5857 the local zones + RH 2000 (3007 to 3018).
CS_SWEREF_ZONES = ("12 00", "13 30", "15 00", "16 30", "18 00", "14 15", "15 45", "17 15", "18 45", "20 15", "21 45", "23 15")


CS_COMPOUND_RH2000 = (5845, 5857)


CS_RH2000 = "RH 2000"


def _cs_crs_plan(code):
    """The projected code of a compound code with RH 2000 (5845 to 5857 give 3006 to 3018), any other code as it is."""
    return code - 2839 if CS_COMPOUND_RH2000[0] <= code <= CS_COMPOUND_RH2000[1] else code


def _cs_crs_height(code):
    """The height system a compound EPSG code gives (RH 2000 for 5845 to 5857), None for a projected code without heights."""
    return CS_RH2000 if CS_COMPOUND_RH2000[0] <= code <= CS_COMPOUND_RH2000[1] else None


def _cs_crs_vertical(code, given=None):
    """IfcProjectedCRS.VerticalDatum: None when the code gives the height system itself (the compound codes), else the one given,
    else RH 2000 for SWEREF 99 (3006 to 3018), Sweden's height system, else None."""
    if _cs_crs_height(code):
        return None
    if given and str(given).strip():
        return str(given).strip()[:255]
    return CS_RH2000 if 3006 <= code <= 3018 else None


def _cs_crs_description(code, vertical=None):
    """IfcProjectedCRS.Description in plain words, such as 'SWEREF 99 18 00 + RH 2000' or 'ETRS89 / UTM zone 32N', with the height
    system of the code or the vertical datum; None for a code outside the table of _cs_crs_facts."""
    datum, projection, zone = _cs_crs_facts("EPSG:%d" % _cs_crs_plan(code))
    if datum is None:
        return None
    if datum == "SWEREF99":
        text = "SWEREF 99 %s" % zone
    else:
        text = "%s / %s" % ({"WGS84": "WGS 84"}.get(datum, datum), zone.replace("UTM ", "UTM zone ") if zone else projection)
    height = _cs_crs_height(code) or vertical
    return "%s + %s" % (text, height) if height else text


def _cs_crs_facts(crs):
    """The datum, projection and zone an EPSG code stands for, for the projected systems the Nordic countries draw in (and the
    compound codes of SWEREF 99 with RH 2000, whose plan is the projected code's); (None, None, None) for a code outside the table.
    IFC4 requires the datum on IfcProjectedCRS, IFC4X3 does not."""
    code = _cs_crs_plan(int(crs[5:]))
    if code == 3006:
        return "SWEREF99", "Transverse Mercator", "TM"
    if 3007 <= code <= 3018:
        return "SWEREF99", "Transverse Mercator", CS_SWEREF_ZONES[code - 3007]
    if 25828 <= code <= 25838:
        return "ETRS89", "Transverse Mercator", "UTM %dN" % (code - 25800)
    if code == 3067:
        return "ETRS89", "Transverse Mercator", "TM35FIN"
    if 3873 <= code <= 3885:
        return "ETRS89", "Transverse Mercator", "GK%dFIN" % (code - 3854)
    if 5105 <= code <= 5130:
        return "ETRS89", "Transverse Mercator", "NTM zone %d" % (code - 5100)
    if code == 3057:
        return "ISN93", "Lambert Conformal Conic", "Lambert 1993"
    if code == 8088:
        return "ISN2016", "Lambert Conformal Conic", "Lambert 2016"
    if 32601 <= code <= 32660:
        return "WGS84", "Transverse Mercator", "UTM %dN" % (code - 32600)
    if 32701 <= code <= 32760:
        return "WGS84", "Transverse Mercator", "UTM %dS" % (code - 32700)
    if code == 3857:
        return "WGS84", "Pseudo-Mercator", None
    return None, None, None


# Placements as matrices [X, Y, Z, origin] (the axes as columns, in file units), for reading where the walls stand.
def _cs_unit(v):
    n = math.sqrt(sum(c * c for c in v))
    return [c / n for c in v] if n > 1e-12 else None


def _cs_dot(u, v):
    return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]


def _cs_cross(u, v):
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def _cs_in_convex(poly, p, eps=1e-6):
    """Whether the point p lies in the convex polygon poly (x, y) or on its edge, within eps metres."""
    sign = 0
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        n = math.hypot(b[0] - a[0], b[1] - a[1])
        if n < 1e-12:
            continue
        cr = ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / n
        if abs(cr) <= eps:
            continue
        s = 1 if cr > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return True


def _cs_in_or_near(poly, p, tol):
    """Whether the point p lies in the polygon poly (x, y; any simple polygon) or within tol of its edge."""
    inside = False
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            inside = not inside
        dx, dy = b[0] - a[0], b[1] - a[1]
        n2 = dx * dx + dy * dy
        t = 0.0 if n2 < 1e-24 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2))
        if math.dist(p, (a[0] + t * dx, a[1] + t * dy)) <= tol:
            return True
    return inside


def _cs_clip_chain(item):
    """The swept solid under a body clipped as extend_walls clips a wall under a roof (IfcBooleanClippingResult DIFFERENCE with an
    unbounded IfcHalfSpaceSolid on an IfcPlane whose normal points up and away from the wall, AgreementFlag false) and the planes as
    (point, normal) in the body's coordinates, innermost first; (item, []) for an item that is not clipped, (None, None) for a
    clipping of another form."""
    planes = []
    while item.is_a("IfcBooleanClippingResult"):
        h = item.SecondOperand
        if item.Operator != "DIFFERENCE" or h.is_a() != "IfcHalfSpaceSolid" or not h.BaseSurface.is_a("IfcPlane") or h.AgreementFlag:
            return None, None
        m = _cs_axes(h.BaseSurface.Position)
        if m[2][2] < 0.05:
            return None, None
        planes.append((m[3], m[2]))
        item = item.FirstOperand
    return item, planes[::-1]


def _cs_plane_z(q, n, x, y):
    """The height of the plane through q with the normal n (not vertical) over (x, y)."""
    return q[2] - (n[0] * (x - q[0]) + n[1] * (y - q[1])) / n[2]


def _cs_turn(m, v):
    """The direction v of the matrix m's coordinates in its parent's."""
    return [m[0][i] * v[0] + m[1][i] * v[1] + m[2][i] * v[2] for i in range(3)]


def _cs_at(m, p):
    """The point p of the matrix m's coordinates in its parent's."""
    return [a + b for a, b in zip(_cs_turn(m, p), m[3])]


def _cs_compose(a, b):
    return [_cs_turn(a, b[0]), _cs_turn(a, b[1]), _cs_turn(a, b[2]), _cs_at(a, b[3])]


def _cs_invert(m):
    """The inverse of a rigid placement: the rotation transposed and the origin turned back."""
    x, y, z, o = m
    return [[x[0], y[0], z[0]], [x[1], y[1], z[1]], [x[2], y[2], z[2]], [-_cs_dot(x, o), -_cs_dot(y, o), -_cs_dot(z, o)]]


def _cs_axes(position):
    """An IfcAxis2Placement3D or 2D as a matrix; the identity for none."""
    if position is None:
        return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, 0.0]]
    origin = ([float(c) for c in position.Location.Coordinates] + [0.0, 0.0])[:3]
    if position.is_a("IfcAxis2Placement2D"):
        z = [0.0, 0.0, 1.0]
        ref = ([float(c) for c in position.RefDirection.DirectionRatios] + [0.0])[:3] if position.RefDirection is not None else [1.0, 0.0, 0.0]
    else:
        z = _cs_unit([float(c) for c in position.Axis.DirectionRatios]) if position.Axis is not None else [0.0, 0.0, 1.0]
        ref = [float(c) for c in position.RefDirection.DirectionRatios] if position.RefDirection is not None else ([0.0, 1.0, 0.0] if abs(z[0]) > 0.9 else [1.0, 0.0, 0.0])
    x = _cs_unit([a - _cs_dot(ref, z) * b for a, b in zip(ref, z)])
    return [x, [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]], z, origin]


def _cs_placement(placement, depth=0):
    """The absolute matrix of an object placement (a chain of IfcLocalPlacement); None for one the app cannot follow."""
    if placement is None:
        return _cs_axes(None)
    if depth > 64 or not placement.is_a("IfcLocalPlacement"):
        return None
    parent = _cs_placement(placement.PlacementRelTo, depth + 1)
    return None if parent is None else _cs_compose(parent, _cs_axes(placement.RelativePlacement))


def _cs_operator(t):
    """An IfcCartesianTransformationOperator3D as (matrix, scale): its axes as IFC's IfcBaseAxis derives them (Axis3, else z; Axis1
    made square to it, else x; Axis2 made square to both, keeping its sense, else the third of a right-handed frame), each times the
    scale, and its LocalOrigin."""
    def ratios(d):
        return [float(c) for c in d.DirectionRatios] if d is not None else None
    z = _cs_unit(ratios(t.Axis3) or [0.0, 0.0, 1.0])
    x1 = ratios(t.Axis1) or ([1.0, 0.0, 0.0] if abs(z[0]) < 0.9 else [0.0, 1.0, 0.0])
    x = _cs_unit([a - _cs_dot(x1, z) * b for a, b in zip(x1, z)])
    y2 = ratios(t.Axis2) or list(_cs_cross(z, x))
    y = _cs_unit([a - _cs_dot(y2, z) * b - _cs_dot(y2, x) * c for a, b, c in zip(y2, z, x)])
    scale = float(t.Scale) if t.Scale is not None else 1.0
    origin = ([float(c) for c in t.LocalOrigin.Coordinates] + [0.0, 0.0])[:3]
    return [[c * scale for c in x], [c * scale for c in y], [c * scale for c in z], origin], scale


_CS_PARAM_SIZES = {"IfcIShapeProfileDef": ("OverallWidth", "OverallDepth"), "IfcLShapeProfileDef": ("Width", "Depth"),
                   "IfcUShapeProfileDef": ("FlangeWidth", "Depth"), "IfcTShapeProfileDef": ("FlangeWidth", "Depth")}


def _cs_param_face(profile):
    """(area, perimeter) in the file's units of IFC's parameterized profiles create_element writes (the I, L, U and T shapes and
    the rectangular and round tubes) from their own attributes, with the fillets at the roots (the inner corners of a rectangular
    tube) and without edge radii or slopes; a tube's perimeter is its outside. None for another profile."""
    f = lambda key: float(getattr(profile, key, None) or 0.0)
    r = f("FilletRadius")
    if profile.is_a("IfcIShapeProfileDef"):
        b, h, w, t = f("OverallWidth"), f("OverallDepth"), f("WebThickness"), f("FlangeThickness")
        return 2 * b * t + (h - 2 * t) * w + (4 - math.pi) * r * r, 4 * b + 2 * h - 2 * w + (2 * math.pi - 8) * r
    if profile.is_a("IfcUShapeProfileDef"):
        b, h, w, t = f("FlangeWidth"), f("Depth"), f("WebThickness"), f("FlangeThickness")
        return 2 * b * t + (h - 2 * t) * w + (2 - math.pi / 2) * r * r, 4 * b + 2 * h - 2 * w + (math.pi - 4) * r
    if profile.is_a("IfcTShapeProfileDef"):
        b, h, w, t = f("FlangeWidth"), f("Depth"), f("WebThickness"), f("FlangeThickness")
        return b * t + (h - t) * w + (2 - math.pi / 2) * r * r, 2 * b + 2 * h + (math.pi - 4) * r
    if profile.is_a("IfcLShapeProfileDef"):
        h, t = f("Depth"), f("Thickness")
        b = f("Width") or h
        return t * (b + h - t) + (1 - math.pi / 4) * r * r, 2 * b + 2 * h + (math.pi / 2 - 2) * r
    if profile.is_a("IfcRectangleHollowProfileDef"):
        x, y, t, ri = f("XDim"), f("YDim"), f("WallThickness"), f("InnerFilletRadius")
        return x * y - (x - 2 * t) * (y - 2 * t) + (4 - math.pi) * ri * ri, 2 * (x + y)
    if profile.is_a("IfcCircleHollowProfileDef"):
        R, t = f("Radius"), f("WallThickness")
        return math.pi * (R * R - (R - t) * (R - t)), 2 * math.pi * R
    return None


def _cs_profile_points(profile):
    """The outer corners of a profile in its plane: rectangles (also a rectangular tube) and polyline outlines, and the bounding
    box of an I, L, U or T shape; [] for curves the app does not read."""
    sizes = _CS_PARAM_SIZES.get(profile.is_a())
    if sizes is not None:
        hy = float(getattr(profile, sizes[1]) or 0.0) / 2.0
        hx = float(getattr(profile, sizes[0], None) or 0.0) / 2.0 or hy
        m = _cs_axes(profile.Position)
        return [_cs_at(m, (x, y, 0.0))[:2] for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
    if profile.is_a("IfcRectangleProfileDef"):
        hx, hy = float(profile.XDim) / 2.0, float(profile.YDim) / 2.0
        m = _cs_axes(profile.Position)
        return [_cs_at(m, (x, y, 0.0))[:2] for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
    curve = profile.OuterCurve if profile.is_a("IfcArbitraryClosedProfileDef") else None
    if curve is not None and curve.is_a("IfcPolyline"):
        return [[float(c) for c in p.Coordinates][:2] for p in curve.Points]
    if curve is not None and curve.is_a("IfcIndexedPolyCurve"):
        return [[float(c) for c in p][:2] for p in curve.Points.CoordList]
    return []


def _cs_item_points(item, depth=0):
    """The corners of a body item in its own coordinates: extruded rectangles and polylines, Boolean results by their first operand,
    faceted and tessellated solids; [] for what the app does not read."""
    if item is None or depth > 16:
        return []
    if item.is_a("IfcBooleanResult"):
        return _cs_item_points(item.FirstOperand, depth + 1)
    if item.is_a("IfcMappedItem"):  # a type's shape (1.33.0): its map's items through the map's origin and the item's target
        src, op = item.MappingSource, item.MappingTarget
        origin = _cs_axes(src.MappingOrigin) if src.MappingOrigin is not None and src.MappingOrigin.is_a("IfcAxis2Placement3D") else _cs_axes(None)
        axes = [_cs_unit([float(c) for c in a.DirectionRatios] + [0.0] * (3 - len(a.DirectionRatios))) if a is not None else None
                for a in (op.Axis1, op.Axis2, getattr(op, "Axis3", None))]
        x = axes[0] or [1.0, 0.0, 0.0]
        z = axes[2] or [0.0, 0.0, 1.0]
        y = axes[1] or list(_cs_cross(z, x))
        k = float(op.Scale) if getattr(op, "Scale", None) is not None else 1.0
        target = [[c * k for c in x], [c * k for c in y], [c * k for c in z], ([float(c) for c in op.LocalOrigin.Coordinates] + [0.0])[:3]]
        m = _cs_compose(target, origin)
        return [_cs_at(m, p) for i in (src.MappedRepresentation.Items or ()) for p in _cs_item_points(i, depth + 1)]
    if item.is_a("IfcExtrudedAreaSolid"):
        d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
        m = _cs_axes(item.Position)
        return [_cs_at(m, (x + d[0] * k, y + d[1] * k, d[2] * k)) for x, y in _cs_profile_points(item.SweptArea) for k in (0.0, float(item.Depth))]
    if item.is_a("IfcFacetedBrep"):
        return [[float(c) for c in p.Coordinates] for f in item.Outer.CfsFaces for b in f.Bounds if b.Bound.is_a("IfcPolyLoop") for p in b.Bound.Polygon]
    if item.is_a("IfcTessellatedFaceSet"):
        return [[float(c) for c in p] for p in item.Coordinates.CoordList]
    return []


def _cs_rectangle(points):
    """Whether (x, y) points are the four corners of their bounding box (a closing corner may repeat the first)."""
    pts = list(points[:-1]) if len(points) > 4 and tuple(points[0]) == tuple(points[-1]) else list(points)
    if len(pts) != 4:
        return False
    x0, y0, x1, y1 = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    corners = set()
    for x, y in pts:
        cx = 0 if abs(x - x0) < 1e-3 else 1 if abs(x - x1) < 1e-3 else None
        cy = 0 if abs(y - y0) < 1e-3 else 1 if abs(y - y1) < 1e-3 else None
        if cx is None or cy is None:
            return False
        corners.add((cx, cy))
    return len(corners) == 4


def _cs_roof_faces(shape, length, width, overhang, ridge):
    """The faces of a roof over the rectangle [0, length] x [0, width] in metres: (fall, corners), fall the horizontal direction the
    face falls toward and corners its outline in plan, the eaves first and then the upper corners back, with the overhang beyond the
    rectangle on every side. A shed falls toward negative y (ridge x: negative x); a gable's ridge runs along the longer side unless
    ridge says x or y; a hip roof's hips run at 45 degrees in plan, so its ridge lies along the longer side (a point over a square)."""
    a, b, o = float(length), float(width), float(overhang)
    sw, se, ne, nw = (-o, -o), (a + o, -o), (a + o, b + o), (-o, b + o)
    south, north, west, east = (0.0, -1.0), (0.0, 1.0), (-1.0, 0.0), (1.0, 0.0)
    if shape == "flat" or (shape == "shed" and ridge != "x"):
        return [(south, [sw, se, ne, nw])]
    if shape == "shed":
        return [(west, [nw, sw, se, ne])]
    if shape == "gable":
        if ridge == "x" or (ridge != "y" and a >= b):
            return [(south, [sw, se, (a + o, b / 2.0), (-o, b / 2.0)]), (north, [ne, nw, (-o, b / 2.0), (a + o, b / 2.0)])]
        return [(west, [nw, sw, (a / 2.0, -o), (a / 2.0, b + o)]), (east, [se, ne, (a / 2.0, b + o), (a / 2.0, -o)])]
    if a >= b:
        r1, r2 = (b / 2.0, b / 2.0), (a - b / 2.0, b / 2.0)
        faces = [(south, [sw, se, r2, r1]), (north, [ne, nw, r1, r2]), (west, [nw, sw, r1]), (east, [se, ne, r2])]
    else:
        r1, r2 = (a / 2.0, a / 2.0), (a / 2.0, b - a / 2.0)
        faces = [(west, [nw, sw, r1, r2]), (east, [se, ne, r2, r1]), (south, [sw, se, r1]), (north, [ne, nw, r2])]
    return [(fall, [p for i, p in enumerate(c) if i == 0 or abs(p[0] - c[i - 1][0]) + abs(p[1] - c[i - 1][1]) > 1e-6]) for fall, c in faces]


def _cs_roof_tiers(shape, length, width, overhang, ridge, inset=None):
    """The faces of a roof as _cs_roof_faces gives them, each with its tier: 0 for a face that rises from the eaves (the only tier of
    gable, hip, shed and flat, and the steep lower faces of gambrel and mansard) and 1 for an upper face that rises from the break,
    `inset` metres in from the eaves. A gambrel's faces lie on the long sides (or as ridge says), split at the break; a mansard's
    lower faces run around all four sides with hips at 45 degrees in plan, and its upper faces are a hip roof over the rectangle
    inside the break."""
    if shape not in ("gambrel", "mansard"):
        return [(fall, corners, 0) for fall, corners in _cs_roof_faces(shape, length, width, overhang, ridge)]
    a, b, o, k = float(length), float(width), float(overhang), float(inset)
    sw, se, ne, nw = (-o, -o), (a + o, -o), (a + o, b + o), (-o, b + o)
    south, north, west, east = (0.0, -1.0), (0.0, 1.0), (-1.0, 0.0), (1.0, 0.0)
    if shape == "gambrel":
        if ridge == "x" or (ridge != "y" and a >= b):
            return [(south, [sw, se, (a + o, k), (-o, k)], 0), (south, [(-o, k), (a + o, k), (a + o, b / 2.0), (-o, b / 2.0)], 1),
                    (north, [ne, nw, (-o, b - k), (a + o, b - k)], 0), (north, [(a + o, b - k), (-o, b - k), (-o, b / 2.0), (a + o, b / 2.0)], 1)]
        return [(west, [nw, sw, (k, -o), (k, b + o)], 0), (west, [(k, b + o), (k, -o), (a / 2.0, -o), (a / 2.0, b + o)], 1),
                (east, [se, ne, (a - k, b + o), (a - k, -o)], 0), (east, [(a - k, -o), (a - k, b + o), (a / 2.0, b + o), (a / 2.0, -o)], 1)]
    lower = [(south, [sw, se, (a - k, k), (k, k)], 0), (east, [se, ne, (a - k, b - k), (a - k, k)], 0),
             (north, [ne, nw, (k, b - k), (a - k, b - k)], 0), (west, [nw, sw, (k, k), (k, b - k)], 0)]
    upper = [(fall, [(x + k, y + k) for x, y in corners], 1) for fall, corners in _cs_roof_faces("hip", a - 2.0 * k, b - 2.0 * k, 0.0, None)]
    return lower + upper


def _cs_type_values(model, ifc_class, kind):
    """The PredefinedTypes define_type gives a type class in the file's schema: the class's enumeration without USERDEFINED, which
    needs an ElementType, and without the values IFC4 and later deprecate (STANDARD and POLYGONAL for walls, rule IFC102); a roof
    type is ROOF."""
    if kind == "roof":
        return ["ROOF"]
    import ifcopenshell
    import ifcopenshell.util.attribute
    schema = ifcopenshell.schema_by_name(getattr(model, "schema_identifier", None) or model.schema)
    attr = next(a for a in schema.declaration_by_name(ifc_class).all_attributes() if a.name() == "PredefinedType")
    deprecated = ("STANDARD", "POLYGONAL") if ifc_class == "IfcWallType" and model.schema != "IFC2X3" else ()
    return [v for v in ifcopenshell.util.attribute.get_enum_items(attr) if v != "USERDEFINED" and v not in deprecated]


_QTO_NAMES = {}


def _cs_qto_names(schema, name):
    """The quantities of IfcOpenShell's template of the quantity set `name` in a schema, by their names in lower case to their
    spelling there; None when the schema has no template of it (IFC2X3)."""
    key = (str(schema), str(name))
    if key not in _QTO_NAMES:
        try:
            import ifcopenshell.util.pset
            template = ifcopenshell.util.pset.get_template(str(schema)).get_by_name(str(name))
        except Exception:
            template = None
        _QTO_NAMES[key] = None if template is None else {str(q.Name).lower(): str(q.Name) for q in (template.HasPropertyTemplates or ())}
    return _QTO_NAMES[key]


_PSET_TEMPLATES = {}


# The units a value might carry after its number ("40 dB"), in lower case without spaces. A value never carries its unit: IFC gives
# a property its unit (the Praxi study, recommendation 8; the native IFC study, recommendation 13).
_CS_UNITS = frozenset((
    "mm", "cm", "dm", "m", "km", "mm2", "cm2", "dm2", "m2", "km2", "mm²", "cm²", "dm²", "m²", "km²", "mm3", "cm3", "dm3", "m3", "mm³", "cm³",
    "dm³", "m³", "l", "liter", "litre", "g", "kg", "t", "ton", "n", "kn", "pa", "kpa", "mpa", "gpa", "db", "dba", "db(a)", "w", "kw", "mw",
    "wh", "kwh", "mwh", "w/m2k", "w/m²k", "w/(m2k)", "w/(m²k)", "w/m2,k", "w/m²,k", "w/(m2·k)", "w/(m²·k)", "w/m²·k", "w/mk", "w/(mk)",
    "w/m·k", "w/(m·k)", "m2k/w", "m²k/w", "°c", "°", "deg", "k", "%", "h", "min", "s", "l/s", "m3/h", "m³/h", "m3/s", "m³/s", "kg/m3",
    "kg/m³", "kg/m2", "kg/m²", "kg/m", "lux", "lx", "st", "pcs", "kr", "sek", "nok", "dkk", "isk", "eur", "kgco2e", "kgco2-ekv"))


def _cs_pset_templates(schema):
    """IfcOpenShell's property and quantity set templates of a schema (as in file.schema_identifier) by their names in lower case;
    empty when it has none."""
    key = str(schema)
    if key not in _PSET_TEMPLATES:
        try:
            import ifcopenshell.util.pset
            files = ifcopenshell.util.pset.get_template(key).templates
            _PSET_TEMPLATES[key] = {str(t.Name).lower(): t for f in files for t in f.by_type("IfcPropertySetTemplate") if t.Name}
        except Exception:
            _PSET_TEMPLATES[key] = {}
    return _PSET_TEMPLATES[key]


def _cs_unit_in(value):
    """(number, unit) of a text that is a number with one of _CS_UNITS written after it ("40 dB" gives ("40", "dB")); None otherwise."""
    if not isinstance(value, str):
        return None
    import re
    m = re.match(r"^\s*([-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?)\s*([^\d\s.,+-].*?)\s*$", value)
    if not m or m.group(2).replace(" ", "").lower() not in _CS_UNITS:
        return None
    return m.group(1), m.group(2)


def _terrain_number(v):
    """Whether v is a finite number of JSON (not a boolean)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _terrain_plane(a, b, c):
    """The height z(x, y) on the plane through the points a, b and c (x, y, z), which do not lie on a line seen from above."""
    d = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def z(x, y):
        u = ((x - a[0]) * (c[1] - a[1]) - (y - a[1]) * (c[0] - a[0])) / d
        v = ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) / d
        return a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
    return z


def _terrain_ears(ring):
    """A simple polygon's corners (x, y, ...), counter-clockwise, as triangles of their indices, counter-clockwise, by cutting off ears:
    a corner that turns left and whose triangle holds no other corner, not even on its edges, so that a corner lying on a straight
    stretch (where the polygon meets a neighbouring piece) stays a corner of the triangles. A polygon without such an ear is refused."""
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    tol = 1e-12 * max(max(xs) - min(xs), max(ys) - min(ys), 1e-300) ** 2

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def holds(p, a, b, c):
        return cross(a, b, p) >= -tol and cross(b, c, p) >= -tol and cross(c, a, p) >= -tol

    idx, out = list(range(len(ring))), []
    while len(idx) > 3:
        n = len(idx)
        for m in range(n):
            p, v, q = idx[m - 1], idx[m], idx[(m + 1) % n]
            if cross(ring[p], ring[v], ring[q]) <= tol:
                continue
            if any(holds(ring[r], ring[p], ring[v], ring[q]) for r in idx if r not in (p, v, q)):
                continue
            out.append((p, v, q))
            idx.pop(m)
            break
        else:
            raise DataspatiumError("a piece of the terrain along the outline cannot be split into triangles; simplify the outline")
    if cross(ring[idx[0]], ring[idx[1]], ring[idx[2]]) > tol:
        out.append(tuple(idx))
    return out


def _terrain_unspiked(ring):
    """A ring of point indices without repeats (a corner snapped onto its neighbour) and without spikes (a corner whose neighbours
    snapped onto one point, such as an outline's corner just inside a triangle whose crossings snapped onto the triangle's corner):
    the same area, nothing between the points it drops."""
    ring = list(ring)
    while True:
        ring = [i for n, i in enumerate(ring) if i != ring[n - 1]]
        n = next((n for n in range(len(ring)) if len(ring) > 2 and ring[n - 1] == ring[(n + 1) % len(ring)]), None)
        if n is None:
            return ring
        del ring[n]  # the spike's tip; its two feet are one point, made one on the next pass


def _terrain_ring(corners, idx, loose, eps):
    """A triangle's corners (counter-clockwise, with their indices idx) and the points of loose ({index: (x, y, z)}) that lie on its
    edges between the corners, in order round it, as indices; None when none does."""
    ring, hit = [], False
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    near = [(i, p) for i, p in loose.items() if i not in idx and min(xs) - eps <= p[0] <= max(xs) + eps and min(ys) - eps <= p[1] <= max(ys) + eps]
    for m in range(3):
        a, b = corners[m], corners[(m + 1) % 3]
        ring.append(idx[m])
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        on = []
        for i, p in near:
            t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (length * length)
            if 1e-9 < t < 1 - 1e-9 and abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / length <= eps:
                on.append((t, i))
        ring += [i for _, i in sorted(on)]
        hit = hit or bool(on)
    return ring if hit else None


def _mesh_oriented(points, triangles):
    """The triangles (i, j, k) of a closed mesh, each component turned so that its triangles run alike, every edge walked once each
    way, and face outward (its volume positive): a ModelOpsError for an edge that fewer or more than two triangles share (the mesh is
    open or not a manifold), or a component that cannot be turned alike (it is one-sided, as a Moebius strip)."""
    edges = {}
    for n, t in enumerate(triangles):
        for k in range(3):
            edges.setdefault(frozenset((t[k], t[(k + 1) % 3])), []).append(n)
    bad = [sorted(e) for e, ts in edges.items() if len(ts) != 2]
    if bad:
        raise DataspatiumError("the mesh does not close a volume: %d edges belong to %s triangles, such as the edge between points %s; every "
                               "edge must belong to exactly two" % (len(bad), "one or more than two", bad[0]))
    out = [tuple(t) for t in triangles]
    seen = [False] * len(out)

    def runs(t, a, b):
        return any(t[k] == a and t[(k + 1) % 3] == b for k in range(3))
    for first in range(len(out)):
        if seen[first]:
            continue
        seen[first], todo, part = True, [first], [first]
        while todo:
            n = todo.pop()
            t = out[n]
            for k in range(3):
                a, b = t[k], t[(k + 1) % 3]
                m = next(x for x in edges[frozenset((a, b))] if x != n)
                if not seen[m]:
                    if runs(out[m], a, b):  # it walks the shared edge the same way: turn it
                        out[m] = (out[m][0], out[m][2], out[m][1])
                    seen[m] = True
                    todo.append(m)
                    part.append(m)
                elif runs(out[m], a, b):
                    raise DataspatiumError("the mesh is one-sided: its triangles cannot all face outward")
        o = points[out[part[0]][0]]
        volume = sum(_cs_dot([points[a][q] - o[q] for q in range(3)], _cs_cross([points[b][q] - o[q] for q in range(3)], [points[c][q] - o[q] for q in range(3)]))
                     for a, b, c in (out[n] for n in part))
        if volume < 0:
            for n in part:
                out[n] = (out[n][0], out[n][2], out[n][1])
        elif volume == 0:
            raise DataspatiumError("a part of the mesh encloses no volume")
    return out


class _ChangeSet:
    """Applies a change set to an IfcOpenShell model and reports what it created, changed and deleted.

    The operations are the form "dataspatium-tools/1", which Dataregium takes in a change proposal as well; new operations and fields
    are added, never changed. Since recommendations 3, 5 and 6 of the native IFC study (2026-11-12):

        define_type {kind: wall | slab | roof, name, layers: [{material, thickness, category, role}], predefined_type}
            a type with a ref: IfcWallType, IfcSlabType, or IfcSlabType ROOF for the roof slabs of create_roof, with an
            IfcMaterialLayerSet of the layers (metres; a wall's from its right side to its left seen from start to end, a slab's and
            a roof's from the top down); category (IfcMaterial.Category: concrete, steel, aluminium, block, brick, stone, wood,
            glass, gypsum, plastic, earth) and role (IfcMaterialLayer.Category: load_bearing, insulation, inner_finish,
            outer_finish) are optional and null when not known; predefined_type null takes NOTDEFINED, FLOOR and ROOF.
        create_wall, create_slab, create_roof {..., type}
            type (optional) is the ref of a define_type step or a type's id or GlobalId; the element takes its thickness from the
            layers (a thickness given must equal them), gets IfcRelDefinesByType and an IfcMaterialLayerSetUsage, and has no
            PredefinedType of its own (op_define_type and give_type).

    At the end of apply the walls the change set created are joined where their axes meet (join_walls), and what it created or
    changed gets its base quantities (base_quantities).

    Since recommendation 13 of the native IFC study and 4, 8 and 9 of the Praxi study (2026-11-12):

        create_wall, create_slab {..., load_bearing, status}, create_roof {..., status}
            load_bearing (optional) true or false writes Pset_WallCommon.LoadBearing or Pset_SlabCommon.LoadBearing, and status
            (optional: NEW, EXISTING, DEMOLISH or TEMPORARY) Status in the common set (the roof's slabs and the IfcRoof too), on the
            type when every occurrence of it says the same, else on the element (write_marked); null or missing writes nothing.
        assign {..., category}
            category (optional) is the material's IfcMaterial.Category, one of MATERIAL_CATEGORIES, with material.
        set_properties
            a set named Pset_... or Qto_... is checked against IfcOpenShell's template of the file's schema: unknown sets and
            properties, values of the wrong type and numbers with their unit written after them are refused (op_set_properties).

    At the end of apply IsExternal follows the topology on the walls the change set created or changed, on their doors and windows,
    and on its roofs and roof slabs (write_external).

    Since PLAN.md item 5 (2026-11-13), the space boundaries are first level with their faces: create_spaces bounds each space by the
    faces of its walls and of the doors, windows and openings in them, and at the end of apply the spaces near what the change set
    created or changed (a wall made after the rooms, a slab below or above, a door, a moved wall) get theirs anew (space_boundaries).

    Since recommendations 2 and 3 of the Praxi study and 14 of the native IFC study (2026-11-12), all optional:

        create_storeys_and_grid {storeys: [{..., description, long_name}]}
            a storey's Description (such as "Plan 2 (Entré)") and LongName; given for a storey that exists, they are set on it.
        create_spaces {rooms: [{..., number, room_type}]}
            with number the space's Name is the number (unique among the model's spaces), its LongName the name and its
            Description the long_name; without one the name is the Name and long_name the LongName, as before. room_type is the
            room's type: ObjectType with PredefinedType USERDEFINED (IFC2X3: ObjectType alone).
        set_site {..., vertical_datum}
            the height system of the elevation for IfcProjectedCRS.VerticalDatum, when the EPSG code does not give it; null takes
            RH 2000 for SWEREF 99 (3006 to 3018). The compound codes 5845 to 5857 (SWEREF 99 TM and the local zones with RH 2000)
            are known; the CRS gets a Description in plain words and the metre as MapUnit, every parent representation context its
            own IfcMapConversion with the same values and the file's unit as Scale, and IFC4 and IFC2X3 buildings the height in
            ElevationOfRefHeight (map_conversion, building_height).

    Since recommendation 8 of the study of the IFC and BCF guidelines (2026-11-12), one new operation:

        set_responsible_party {organization, role, user_role, designation, contact_role, contact_person}
            the organisation that answers for the model file (organization, required) with its role (role: a value of IfcRoleEnum,
            COMMISSIONINGENGINEER spelled as IFC2X3 spells it there; USERDEFINED with user_role, the role's name; null for none),
            written natively: an IfcActor of the IfcOrganization, the role an IfcActorRole among its Roles, assigned to the
            IfcProject by an IfcRelAssignsToActor with that ActingRole. designation (the actor's Name: the short designation the
            project gives the party) and contact_role (its Description: whom to contact there, as a role) are optional;
            contact_person (optional, personal data the person enters) makes the actor an IfcPersonAndOrganization: a name sets it,
            "" removes it, and null or missing keeps the one the party has as long as the organisation stays. A second call
            changes the party in place and keeps its GlobalIds (op_set_responsible_party).

    Since recommendation 7 of the Praxi study and 17 of the native IFC study (2026-11-12), elements are changed in place so that their
    GlobalId stays for their whole life:

        edit_element {id, name, start, end, thickness, height, type, outline, offset, width, sill, pitch, overhang, base}
            changes an existing element (id: its id, GlobalId or a ref) and keeps its GlobalId; a field left out or null keeps its
            value. A wall of create_wall's form takes start and end ([x, y] metres in its storey's plane), thickness, height and type;
            a slab of create_slab's form outline, thickness and type, its top where it was; an opening of create_opening's form, or
            the door or window in it, offset, width, height and sill, the two together; a roof of create_roof's form pitch, overhang
            and base, its slabs following; any element name. The parameters are read from the element's representation (a wall's
            start and end from its Axis), never from a store of their own. The body, the Axis, the layer usage, the base quantities
            and the wall joins are made anew (op_edit_element); an element of another form, or a field its kind does not take, is an
            error that says what to do instead.
        transform_elements {ids, dx, dy, dz}
            the displacement is in the storey's plane; a door or window moves with its opening (IfcRelFillsElement,
            IfcRelVoidsElement), the site, the building and the storeys are refused, a point is moved in place or replaced so that
            none is left unused (rule IFC106), and a moved wall is joined anew (op_transform_elements).

    Since recommendations 4 and 11 of the native IFC study (2026-11-12), with new optional fields and one new operation:

        define_type {kind: ... | covering | column | beam | footing | railing | door | window, ..., material, material_category,
                     operation, partitioning, width, height, lining_depth}
            covering is layered as a slab is (IfcCoveringType); column, beam, footing and railing (IfcColumnType, IfcBeamType,
            IfcFootingType, IfcRailingType) take layers null and an optional material; door and window (IfcDoorType and IfcWindowType,
            IfcDoorStyle and IfcWindowStyle in IFC2X3) take operation (OperationType, DOOR_OPERATIONS) or partitioning
            (PartitioningType, WINDOW_PARTITIONS), width and height (metres) and lining_depth (metres), and get IfcOpenShell's door or
            window geometry as the type's representation map and their lining (and a door's panel) properties (define_element_type).
        create_element {storey, ifc_class, predefined_type, object_type, type, name, at: [x, y], z, rotation,
                        shape: {profile: rectangle | circle | polygon, x, y, radius, outline, depth, along: z | x}, stair, part_of, host}
            an element of ELEMENT_CLASSES with a ref: a SweptSolid contained in the storey, or aggregated in part_of (and on its
            storey) and never both; host is what an IfcCovering covers; IfcStair takes stair: {risers, riser_height, tread_length,
            width, thickness, landing} instead of shape and aggregates a sloped IfcStairFlight STRAIGHT with Pset_StairFlightCommon
            and, with a landing, an IfcSlab LANDING (op_create_element, create_stair).
        create_opening {..., type, side}
            type (optional) is a door or window type; the filling takes its size and its mapped geometry, stands flush with the
            wall's left face (side right: the right face) and a door opens toward that side (place_typed_fill).

    Since recommendation 4 of the native IFC study, glass façades (2026-11-13), with one new class and new optional fields:

        define_type {kind: ... | curtain_wall, ..., material, material_category, panel_material, member_width, member_depth,
                     panel_thickness}
            curtain_wall makes an IfcCurtainWallType (NOTDEFINED) with a ref, and its parts' types of the same name: an IfcPlateType
            CURTAIN_PANEL with one material layer of panel_material (null: Glass, category glass) panel_thickness thick, and an
            IfcMemberType MULLION, for mullions and transoms alike (IfcMemberTypeEnum has no TRANSOM), of material (null: Aluminium,
            category aluminium; material_category for another) with a member_width by member_depth rectangle as its material
            profile (IFC2X3: the material alone); metres, null: 0.05, 0.15 and 0.03 (curtain_types).
        create_element {ifc_class: IfcCurtainWall, ..., curtain: {start: [x, y], end: [x, y], height, base, bays, bay_width, rows,
                        row_height}, part_names: {panel, mullion, transom}}
            a curtain wall with a ref along its axis from start to end in the storey's plane, height (null: 3) from base (null: 0)
            metres above the storey, with an 'Axis' and no body of its own, aggregating its parts on an even grid: bays (a count) or
            bay_width (the most a bay is wide; null and null: 1.5 m), rows or row_height likewise; at, shape, stair, part_of and
            host are null. Its mullions, transoms (IfcMember MULLION) and panels (IfcPlate CURTAIN_PANEL) get no refs and are named
            with part_names (optional, the person's words; null: Panel, Mullion, Transom). A curtain wall type types them and gives
            their sizes and materials (create_curtain_wall). It gets Qto_CurtainWallQuantities, and IsExternal in
            Pset_CurtainWallCommon from the topology, which reads it as a wall.
        delete_elements
            a whole goes with its parts (a curtain wall's, a stair's, a roof's), so that none is left in no storey and no whole.

    Since PLAN.md items 6 and 7 (2026-11-22):

        create_element, and a curtain wall's parts
            the columns, beams and members get Qto_ColumnBaseQuantities, Qto_BeamBaseQuantities and Qto_MemberBaseQuantities, the
            panels Qto_PlateBaseQuantities, the footings Qto_FootingBaseQuantities and a stair's flight Qto_StairFlightBaseQuantities
            from their bodies (qto_profile, qto_plate, qto_footing, qto_flight), so that the app's own IDS Avfallshantering (AH-02)
            finds their volumes; a member with an IfcMaterialProfileSetUsage (a typed mullion or transom, IFC4 and later) also gets
            an 'Axis' along its body, as IFC4.3 says (member_axis).

    Since 1.9.0 (catalogue 1.5.0; Dataspatium's PLAN 25 step 8 P2, the place in IFC), one new operation:

        set_document {ids, name, identification, location, description, remove}
            a reference to a document outside the model, such as the detailed plan the site lies in: an IfcDocumentReference
            (Location the address, Identification its identity in its register, ItemReference in IFC2X3, Name, Description) related
            to the elements by an IfcRelAssociatesDocument; the model's reference of the same identification, location or name is
            changed in place, and remove true takes it off the elements given (op_set_document).

    Since 1.10.0 (catalogue 1.6.0; Dataspatium's PLAN 25 step 11, phase 4 of modelling: types and libraries, F509 a), four new
    operations. A library is an IFC file of types (an IfcProjectLibrary, or any model) that the host opens and gives the change set
    (ChangeSet(model, libraries=...)): the core reads no file and no network.

        append_type {library, type}
            the library's type (its GlobalId, or its name when that is unique there) copied into the model with its property sets,
            material, layers and representation maps (IfcOpenShell's append_asset), keeping the library's GlobalId; its origin an
            IfcLibraryReference (Location the library's address, Identification the type's GlobalId, Name its name) related to it by
            an IfcRelAssociatesLibrary, with an IfcLibraryInformation for the library's version when the address does not name it
            (always in IFC4). A type the model holds already is refused: update_type takes a newer version (op_append_type).
        update_type {id, library}
            the model's type made as the library's type of the same GlobalId is now, in place: its attributes, property sets and
            material, the occurrences' layer set usages moved to the new layers, walls and slabs of the type made anew to its
            thickness, and its library reference to the library's version; representation maps are not replaced, which a note says
            (op_update_type).
        change_type {ids, type}
            occurrences given another type of their class, in place: a wall or slab of create_wall's or create_slab's form takes the
            type's layers and thickness (edit_element's type), and other elements, whose shape is their own, the type alone; a door
            or window, whose shape is its type's, is refused with what to do instead (op_change_type).
        purge_unused {confirm}
            what nothing uses any more removed: types without occurrences that no library declares, material layer, profile and
            constituent sets and material lists that nothing uses, then materials that only their own properties, representations
            or references point to, then profiles nothing uses; each type removed is in the deleted list, and the counts in a note
            (op_purge_unused).

    Since 1.11.0 (catalogue 1.7.0; the rest of phase 4 of modelling), four new operations:

        rotate_elements {ids, angle, about: [x, y]}
            elements turned by angle degrees, counter-clockwise seen from above, about the vertical line through about in their
            storey's plane, as transform_elements moves them: what goes along, the joins made anew, the spaces fitted and the
            openings kept within their walls (relocate, turn).
        mirror_elements {ids, start: [x, y], end: [x, y]}
            elements mirrored in place in the vertical plane through the line from start to end: a wall of create_wall's form from
            the mirror image of its end to that of its start, so that its layers lie on the mirrored side, with its openings where
            their mirror images lie (edit_wall's mirror); a slab of create_slab's form and a space of create_spaces's form with their
            outlines mirrored (mirror_space); any other element turned to lie as its mirror image would, with a note, since its shape
            is not mirrored; doors and windows keep their types, which a note says (op_mirror_elements).
        copy_elements {ids, dx, dy, dz}
            copies with new GlobalIds, moved by the displacement: a wall with its openings, doors and windows, a whole with its
            parts, a door or window with its opening in the same wall, a space; each element given gets a ref to its copy (per
            item), the connections are made anew (op_copy_elements, copy_product).
        lift_type {library, type}
            a type of another model, opened like a library, copied into this model, a library of types, keeping its GlobalId and
            declared to its IfcProjectLibrary (made, named as the project, when it has none), without an origin
            (op_lift_type, project_library).

    Since 1.12.0 (catalogue 1.8.0; a door's and a window's lining and panels), one new operation:

        edit_fill_type {type, operation, partitioning, lining_depth, lining_thickness, frame_depth, width, height}
            a door or window type's operation or partitioning, its lining's depth and thickness and its panels' or frames' depth
            changed in place, keeping its GlobalId: the geometry made anew in the type's Body map, which its doors and windows map,
            the lining and panel properties written anew, and the doors and windows kept flush with their wall's face
            (op_edit_fill_type, fill_type_facts); define_type's door and window geometry takes lining_thickness and frame_depth too.

    Since 1.22.0 (catalogue 1.18.0; Dataspatium's PLAN 30 c, F196 c and F501 a: profiles classified), one more field:

        set_classification and remove_classification {..., profiles}
            the names (ProfileName) of the model's profiles: the class goes on, or comes off, every IfcProfileDef of each name,
            through the same IfcExternalReferenceRelationship as a material's (classified_profiles); IFC2X3 has no place for it.

    Since 1.21.0 (catalogue 1.17.0; Dataspatium's PLAN 28 step 5: releasing a control area), one new operation:

        set_approval {name, identifier, status, level, description, date, ids, remove}
            an approval (IfcApproval), such as the release of a control area for construction, with its status, its level (such as
            a maturity level) and its date, related to the objects it approves (elements, spaces, zones, storeys) by an
            IfcRelAssociatesApproval. The approval of the identifier, or else of the name, is changed in place; remove true takes
            the objects given out of it, and an approval that approves nothing goes. No person is written (op_set_approval).

    Since 1.20.0 (catalogue 1.16.0; phase 6: stairs that turn back), one more field:

        create_element {ifc_class: IfcStair, ..., stair: {..., turn: left | right, first, angle: 90 | 180}}
            with angle 180 a half-turn stair (HALF_TURN_STAIR): `first` risers up to a landing as long as the flights are wide and
            twice as wide, then the rest back beside the first flight on its left or right (create_stair). angle 90, the
            default, is the quarter-turn stair of 1.17.0.

    Since 1.19.0 (catalogue 1.15.0; Dataspatium's PLAN 28 step 4, phase 5 of modelling: rooms, zones and systems), one new
    operation:

        set_group {kind, name, ids, predefined_type, long_name, remove}
            a zone (IfcZone) of spaces, such as a flat or a fire compartment, or a system of elements: an IfcDistributionSystem
            when predefined_type is a value of its enumeration (HEATING, VENTILATION, ELECTRICAL ...), an IfcBuildingSystem when it
            is one of that one's (LOADBEARING, OUTERSHELL ...), an IfcSystem without one (and in IFC2X3, with ObjectType); the
            members assigned by an IfcRelAssignsToGroup, and a system serving the buildings they stand in by an
            IfcRelServicesBuildings. The group of the kind and name is changed in place; remove true takes the members given out of
            it, and an empty group goes (op_set_group).

    Since 1.12.1 (catalogue 1.8.0), no new operation: a type's origin in IFC2X3 is that schema's IfcLibraryReference (Location,
    ItemReference, Name) listed by its IfcLibraryInformation (library_reference, library_info, drop_unused), and purge_unused
    skips the material sets IFC2X3 lacks.

    Since 1.13.0 (catalogue 1.9.0; Dataspatium's PLAN 28 step 3, phase 6 of modelling: more building elements), one new class:

        create_element {ifc_class: IfcRamp, ..., ramp: {length, rise, width, thickness, landing}}
            a straight ramp (STRAIGHT_RUN_RAMP; ShapeType in IFC2X3) with a ref, contained in the storey at `at` and z, rising in the
            direction of rotation, that aggregates one sloped IfcRampFlight (STRAIGHT in IFC4 and later; ramp_solid) `length` metres
            long on the plan and `rise` metres high, `width` (null: 1.2) wide and `thickness` (null: 0.2) thick at right angles to
            the slope, with Pset_RampFlightCommon (Slope, ClearWidth) and Qto_RampFlightBaseQuantities, and with a landing an IfcSlab
            LANDING at the top as a stair's. shape and stair are null, and the rise is less than the length (steeper is a stair).
            The core states the slope and leaves the rules on it (such as BFS 2024:12, at most 1:12) to the checks (create_ramp).
            set_material gives a ramp's flight and landing the material as a stair's (stair_parts).

    Since 1.14.0 (catalogue 1.10.0; Dataspatium's PLAN 28 step 3, phase 6: columns and beams with profiles), more shapes:

        create_element {..., shape: {profile: i | l | u | t | rectangle_hollow | circle_hollow, x, y, radius, wall, flange, fillet,
            section, depth, along}}
            the element's body extruded from IFC's own parameterized profile (IfcIShapeProfileDef, IfcLShapeProfileDef,
            IfcUShapeProfileDef, IfcTShapeProfileDef, IfcRectangleHollowProfileDef, IfcCircleHollowProfileDef) centred on its
            bounding box as IFC places them: x the width (the flanges' or the horizontal leg's), y the depth, radius a round tube's
            outer radius, wall the web's, leg's or tube's thickness, flange the flanges' thickness, fillet the root radius (the
            inner corners' in a rectangular tube) or null, and section the designation (such as HEA 200) as the profile's
            ProfileName. The core takes the sizes as given and looks up no tables. Columns, beams and members get their base
            quantities from the profile's own area and outline (_cs_param_face); a tube's outer surface is its outside.

    Since 1.15.0 (catalogue 1.11.0; phase 6: the profile on the type, IFC's own way for columns and beams), more fields:

        define_type {kind: column | beam, ..., profile: {profile, x, y, radius, wall, flange, fillet, section}}
            a column or beam type whose profile is its IfcMaterialProfileSet: one IfcMaterialProfile of the material (or none) and the
            profile (rectangle, circle or a section, as create_element's shape takes them), named by the section or the type's
            name; IFC4 and later, since IFC2X3 has no profile sets (type_profile).
        create_element {..., type, shape: {profile: type, depth, along}}
            the element extruded from its type's profile, the same IfcProfileDef, with an IfcMaterialProfileSetUsage (CardinalPoint
            5, the profile's centre on the axis) and the 'Axis' IFC4.3 asks of it beside its body (profile_axis).

    Since 1.16.0 (catalogue 1.12.0; phase 6: railings along an edge), one more field:

        create_element {ifc_class: IfcRailing, ..., shape: null, railing: {path, height, rail, spacing, panel}}
            a railing along a path of [x, y] points in the storey's plane, such as a slab's or a balcony's edge (closed when its last
            point is its first): a top rail, posts at every corner and at most `spacing` apart, and with `panel` a panel that thick
            under the rail, all extruded solids of one body, with the path as its 'Axis', Pset_RailingCommon.Height and
            Qto_RailingBaseQuantities.Length (create_railing).

    Since 1.17.0 (catalogue 1.13.0; phase 6: stairs that turn), two more fields:

        create_element {ifc_class: IfcStair, ..., stair: {..., turn: left | right, first}}
            a quarter-turn stair (QUARTER_TURN_STAIR): `first` risers up to a square landing as wide as the flights, then the rest
            turning left or right, each flight an IfcStairFlight of its own (create_stair).

    Since 1.18.0 (catalogue 1.14.0; phase 6: roofs of two pitches), two more shapes and two more fields:

        create_roof {shape: gambrel | mansard, ..., lower_pitch, break}
            a gambrel roof (GAMBREL_ROOF; two sides, gable ends) or a mansard roof (MANSARD_ROOF; four sides, hipped), each side a
            steep lower face at lower_pitch from the eaves to a break `break` metres in, and a gentler upper face at pitch above it
            (_cs_roof_tiers); edit_element only lifts them.

    Since 1.23.0 (catalogue 1.19.0; Dataspatium's PLAN AG: dormers), one more operation:

        create_dormer {roof_id, side, center, shape, width, height, setback, pitch, overhang, thickness, wall_thickness,
                       window_width, window_height, sill, name, status}
            a gable or shed dormer on a face of a gable, hip or shed roof: an IfcRoof aggregated into the roof (IFC 4.3: a roof
            aggregates "other included roofs, such as dormers"), with its own roof slabs and its front and cheek walls as its parts,
            an IfcOpeningElement in the face's slab, and optionally a window in the front wall.

    Since 1.24.0 (catalogue 1.20.0; Dataspatium's IB-05: transoms of their own), two more fields:

        define_type {kind: curtain_wall, ..., transom_width, transom_depth}
            the transoms' width in the façade and depth across it (null: member_width and member_depth). When they differ from the
            mullions', the type gets a second IfcMemberType MULLION of its name with ElementType TRANSOM and their rectangle as its
            material profile, which types the transoms of its curtain walls; the rows are then spaced by the transoms' width.

    Since 1.25.0 (catalogue 1.21.0; Dataspatium's IB-19: reference designations), one more operation:

        set_reference_designation {designations: [{id, designation}]}
            each element's or type's reference designation after IEC 81346 (such as =VS01-RB001 or +B1=A1-QQA1) in its Tag, where
            Praxi puts it; null clears the Tag. The designation is checked for its form: aspects that begin with =, -, +, % or #,
            letters and digits, and a terminal after : at the end. A designation another object of the model has already is
            written all the same, and a note says so (op_set_reference_designation).

    Since 1.30.0 (catalogue 1.26.0; phase K2 of the course rebuild: class, choice and properties), three new operations:

        change_class {ids, ifc_class, predefined_type, object_type, detach}
            building elements given another concrete class of IfcElement in place, keeping their STEP ids, GlobalIds and every
            relationship (reclass; IfcOpenShell's reassign_class would change the type's other occurrences too); their type changes
            its class with them when the step names all its occurrences, else the step is refused unless detach takes them off it;
            the standard sets IFC does not apply to the new class are taken off, their properties moved to the new class's set of the
            same property where there is one, and the rest left out with a note (op_change_class, refit_sets).
        define_pset_template {name, description, applicable_entity, template_type, library, properties: [{name, description,
                              measure, values}]}
            a property set template of the project's own (IfcPropertySetTemplate with IfcSimplePropertyTemplates, an enumeration
            for values) declared in the IfcProjectLibrary by an IfcRelDeclares; set_properties then checks the set of its name
            against it, on the classes it applies to, and relates each set to it by an IfcRelDefinesByTemplate
            (op_define_pset_template, property_template, template_fits, link_template).
        set_attributes {items: [{id, name, description, long_name, object_type, tag}]}
            Name, Description, LongName, ObjectType and Tag of objects, each item its own, as a table brought back by GlobalId
            gives them; "" clears, null keeps (op_set_attributes).

    Since 1.31.0 (catalogue 1.27.0; phase K3 of the course rebuild: assemblies, rows and recesses), three new operations and a field:

        create_assembly {ids, name, predefined_type, object_type, type_name}
            an IfcElementAssembly with a ref whose parts are the elements given, aggregated by an IfcRelAggregates; it is contained in
            their storey and they no longer are, and their placements are made relative to its, keeping where they lie; type_name
            types it with an IfcElementAssemblyType of that name, so that alike assemblies share it (op_create_assembly,
            join_assembly).
        remove_assembly {ids}
            assemblies dissolved: their parts contained in the storey again, placed relative to it where they lie (op_remove_assembly).
        array_elements {ids, count, dx, dy, dz, assembly}
            a row of count elements along a line, the elements given and count - 1 ordinary copies (copy_elements), the k-th moved k
            steps; with assembly they are its parts. Nothing records the row, as IFC has no place for it (op_array_elements).
        create_opening {..., depth, side}
            with depth an IfcOpeningElement RECESS (IFC2X3: ObjectType Recess) that deep into the wall from its left face (side right:
            its right face), not through it; the wall's net volume loses the recess and its side area does not (recess_depth).

    Since 1.32.0 (catalogue 1.28.0; phase K4 of the course rebuild: rooms and coverings), one new operation:

        create_coverings {ids, predefined_type, type, thickness, height, side, name}
            an IfcCovering with a ref for each space or wall given: FLOORING on a space's floor and CEILING under its ceiling (at
            height above the floor, else under the lowest slab above it), from the space's outline less its storey's walls'
            footprints (covering_space); CLADDING on a wall's outer face (side, or the side away from its storey's rooms), with holes
            where its openings go through, round the corners once (covering_wall, cladding_run). Its thickness is its covering type's
            layers', which it gets as an IfcMaterialLayerSetUsage from the exposed face, or thickness. It covers its host as cover
            writes it: in IFC4 and later contained in the space or aggregated by the wall, in IFC2X3 contained in the storey with
            IfcRelCoversSpaces or IfcRelCoversBldgElements; with Qto_CoveringBaseQuantities (make_covering). delete_elements takes a
            space's or an element's coverings with it (coverings_of).

    Walls that are parts of an IfcElementAssembly contained in a storey count as that storey's walls again (_storey_walls): for the
    topology, the joins, IsExternal, the spaces and their boundaries, as a wall with its ledger still encloses its rooms.

    Since 1.33.0 (catalogue 1.29.0; phase K5 of the course rebuild: what K3 and K4 lacked), new operations:

        create_slab_opening {slab_id, outline, at, width, length, depth, side, name}
            an IfcOpeningElement with a ref that voids a slab, a roof's slab too (IfcRelVoidsElement), placed in the slab: the outline
            (or the rectangle from at, width along x and length along y) in the storey's plane projected straight down onto the plane
            of the slab's profile and extruded along that plane's normal, OPENING through the slab, or with depth RECESS (IFC2X3:
            ObjectType Recess) from its top or, side bottom, its underside (slab_plane, slab_hole_body). The slab's net area and volume
            lose it (slab_net); edit_element and mirror_elements draw it anew where it lies in the plan (slab_holes, refit_slab_holes).
        define_type_from_element {id, name}
            a type with a ref made from an element without one, of the class IFC gives its class (type_class_of), with its
            PredefinedType (USERDEFINED: its ObjectType as ElementType) and required attributes (fill_required): each representation of
            the element becomes a representation map of the type in its own coordinates, which it maps by an IfcMappedItem, keeping
            its GlobalId and STEP id; its material goes to the type, or with a layer or profile set usage the set while it keeps the
            usage and its shape; IfcRelDefinesByType relates them, and the type is declared to the project (declare). An IfcMappedItem's
            corners are read through its map (_cs_item_points).
        create_separation_line {storey, start, end, name}
            a room separation line with a ref: an IfcVirtualElement (IFC 4.3: BOUNDARY) from start to end, contained in the storey,
            its 'Axis' a Curve2D line and nothing else. The topology reads it as a wall of no thickness (_topo_line, _storey_bounds;
            its storeys count it in "lines"), so it closes or divides rooms, and the spaces it bounds get a VIRTUAL first-level
            boundary to it (ctx_walls, space_faces).
    and new fields:
        copy_elements {..., angle, about}
            the copies turned by angle degrees about the vertical line through about before they are moved by dx, dy, dz, as
            rotate_elements turns (turn); without angle nothing turns. In IFC2X3 the owner histories copy_class copied with the
            copies' sets (and with them a second IfcApplication) are dropped for the change set's own (owner_copies).
        create_coverings {..., base, top}
            a cladding between two levels, metres above the wall's storey (null: the wall's base and top, or base plus height),
            which must lie on the wall's body (covering_wall); top and height are not given together.
        create_coverings {predefined_type: INSULATION or MEMBRANE, side: top or bottom}
            a covering on a slab's top or underside, a roof's slab too, at right angles to it and less the openings through it
            (covering_slab): a part of the slab (IFC2X3: in its storey, IfcRelCoversBldgElements).
        delete_elements
            a placement or an IFC2X3 IfcRelCoversBldgElements or IfcRelCoversSpaces the deleted products leave unused goes too
            (sweep_left).
    and fixes:
        create_coverings CLADDING
            the walls in front of a face are compared on the face's own line (cladding_run), so that a wall set back in line with
            its neighbours' bodies, or running on in line with an inner wall, is clad only where nothing stands in front of it; the
            walls of the change set are joined before the coverings read them (join_now), so its corners are clad too.
    and a changed behaviour (decision B-145):
        create_spaces
            a space's body reaches the walls' inner faces, as IFC defines a space: the room the walls' axes enclose less the walls'
            bodies (room_inside, wall_feet), so that it does not overlap them, and Qto_SpaceBaseQuantities are measured on it
            (space_values: GrossFloorArea and NetFloorArea alike, GrossPerimeter along the faces); before, the outline and the gross
            quantities followed the axes. The topology still reads the axes; fit_spaces fits a space to the faces again, also one
            drawn to the axes before.

    Since 1.34.0 (catalogue 1.30.0; phase K5 of the course rebuild: the site and its terrain, the course's sections 126 to 130 and 135),
    new operations:

        create_terrain {grid: {origin, step, rows}, points, triangles, name}
            the site's ground, an IfcGeographicElement TERRAIN with a ref contained in the IfcSite and placed so that its coordinates are
            the project's (terrain_frame): a grid of heights (rows along y from the origin, heights along x, null where there is none;
            two triangles a square) or points with triangles (terrain_input), as an IfcTriangulatedIrregularNetwork in IFC 4.3 (each
            triangle counter-clockwise from above, flagged 0) and an open IfcTriangulatedFaceSet in IFC4 (terrain_item), within
            MAX_TERRAIN_POINTS and MAX_TERRAIN_TRIANGLES. IFC2X3 has neither and is refused.
        cut_terrain {id, outline, level}
            the terrain under an outline in the project's plan, in place: the triangles it crosses split along it on their own planes
            and their neighbours divided at the new points, so that the surface stays closed (terrain_split, _terrain_ears); level null
            flags the ground inside -2, a void, in IFC 4.3 and leaves it out in IFC4, and a level lays it flat at that height.
        create_building {name, long_name, description, at, elevation, rotation}
            an IfcBuilding with a ref aggregated in the site, its origin at `at` and `elevation` in the project's coordinates and turned
            `rotation` degrees (project_placement); its name is unique among the buildings and has no slash.
        create_existing_building {name, outline, base, height, top, status, building}
            a building that stands already as a simple volume: an IfcBuildingElementProxy with a ref, the outline extruded from base
            (null: the lowest height of the terrain at its corners, existing_base) to base + height or top, all in the project's
            coordinates, its status (null: EXISTING) in Pset_BuildingElementProxyCommon.Status (IFC2X3's set has none: a note) and
            Qto_BuildingElementProxyQuantities; contained in an IfcBuilding of its own of the name (building true or null) or in the
            site. delete_elements takes a building left with nothing in it along with the element it held.
        create_property_line {outline | points, kind, name, land_id}
            the plot's boundary (kind boundary, ObjectType PROPERTYLINE) or a setback line (SETBACK), decision B-146: an IfcAnnotation
            with a ref contained in the site, PredefinedType SURVEY in IFC 4.3, its 'Annotation' Curve2D polyline (closed for outline,
            open for points) in the Plan context's 'Annotation' sub-context (plan_annotation_context, which gives a new Plan context
            the model context's map conversion, GRF001); the site keeps no shape (SPS008), and land_id goes to its
            Pset_LandRegistration.LandID (IFC2X3: a note).
    and new fields:
        create_storeys_and_grid {..., building}
            the building the storeys go into (building_named: a name, GlobalId, STEP id or ref; null the first, as before); a storey of
            that name in it is the one that exists.
    and a changed behaviour:
        storey
            the storey an operation names: a name that storeys of two buildings have is refused, and building/storey or the storey's
            GlobalId names one; without a name, the lowest of the first building that has storeys. A space's default height and a
            slab's IsExternal look at the storeys of its own building (storeys_beside).
        every step
            ends with owner_copies, in every schema: the owner histories that copies made (copy_class and copy_deep copy them with a
            copy's quantity and property sets, with a second IfcApplication, IfcPersonAndOrganization and so on) give way to the
            change set's own, or to none when the model has none, and are removed with what came with them (IfcApplication UR1
            and UR2). This holds for copy_elements (turned or not), array_elements, split_wall, create_assembly,
            define_type_from_element, append_type and lift_type; rotate_elements and mirror_elements copy nothing.
        delete_elements
            reads all that goes (the records, the hosts, the placements, the buildings) before it removes anything, and removes
            by STEP id, so that nothing removed is read again: IfcOpenShell 0.9.1 refuses that where 0.9.0 still answered.

    Since 1.35.0 (catalogue 1.31.0; phase K5 of the course rebuild, the gaps its site phase found), a new operation:

        copy_building {id, name, at, elevation, rotation, mirror}
            a copy of a building (building_named) as a new IfcBuilding with a ref, placed as create_building places one
            (building_place): copy_class of the building and its storeys, each storey placed in the copy as the original in its
            building, and copy_product of everything contained in them and in the building and of the storeys' spaces with what they
            contain (building_contents), each copy placed relative to the copy of what its original was placed in (copy_placements),
            moved into the copies' relationships (regroup, rereference), its own material sets shared again (share_material) and its
            connections to other copies made anew (copy_connections). mirror mirrors the copies across the building's local y axis
            exactly: each copy placed as the mirror image of its frame and its shape mirrored item by item in its own coordinates
            (mirror_building, mirror_shape, mirror_item), or mapped through a mirroring operator where an item has another form.
            Should it fail once it has begun, what it made is removed again (undo_since).
    and new fields:
        cut_terrain {..., slope, margin, within, keep}
            with a level, a band round the outline shaped from the level to the ground: the outline offset by margin or by as far as
            the slope needs to meet the ground (terrain_reach), cut into the surface, and the band's points set by their distance
            from the outline (terrain_band), ending at the outline within (cut in too) and leaving the ground in the outlines of keep
            as it is; every cut snaps new points to the surface's within 0.1 mm (terrain_split), but only to a corner of the
            triangle split or a point on the same edge, so that the surface stays closed, and leaves no sliver below what
            create_terrain takes (terrain_tidy).
        create_existing_building {..., roof {shape, eaves, ridge_along}, mesh {points, triangles}, building}
            a gable or hip roof from the eaves to the top, the ridge along the footprint's longer or shorter side, as the outline
            extruded and clipped by the roof's faces (existing_roof); or the volume as a closed triangulated mesh (existing_mesh,
            _mesh_oriented); building may name a building the model has, which the volume is added to.
    and fixes:
        mirror_elements
            a space whose profile is an IfcArbitraryClosedProfileDef, as create_spaces draws it since 1.33.0, is mirrored again (its
            profile has no InnerCurves to read).
        copy_elements, array_elements, split_wall and copy_building
            the copies' derived GlobalIds are the same wherever the change set is applied: copy_class meets an element's
            relationships in the order of their ids (copy_class), not in a set's order, which changes from one run to the next.

    Since 1.36.0 (catalogue 1.32.0; phase K8 of the course rebuild: the fixes a check of the course's files proposes), three new
    operations and new optional fields:

        remove_psets {ids, psets, confirm}
            property sets of the names taken off the objects and types of ids, or of every object and type with ids null, removed
            with their properties when nothing else has them (drop_pset); Pset_ and Qto_ only off objects named (op_remove_psets).
        tidy_owner_history {anonymise, confirm}
            alike owner histories, applications, people, organisations, roles and addresses merged (owner_key, merge_into), the
            applications made to keep IfcApplication's UR1 and UR2 (merge_applications), the people made the neutral user without
            addresses with anonymise (anonymise_people), and what nothing uses removed (drop_unowned); every change keeps its history.
        tidy_relations {confirm}
            a part of an element taken out of a spatial container of its own, its whole contained there when it is in none
            (op_tidy_relations).
        purge_unused
            also distribution ports nothing nests or connects, and relationships that relate no object (purge_ports_and_relations).
        set_material {..., rename, description}
            the materials renamed (unless another has the name) and given IfcMaterial.Description.
        mirror_elements and copy_building's mirror
            a door or window of a type that states its hand (handed) takes a type of the other hand (hand_type: a copy with its maps
            mirrored, named by hand_name, made once and found again) and becomes its exact mirror image (give_hand).

    Since 1.37.0 (catalogue 1.33.0; the drawings Dataspatium draws, stored IFC's way as Bonsai stores them, without its
    EPset_Drawing), four new operations:

        create_drawing {name, identification, target_view, target_scale, camera {location, axis, ref_direction},
                        volume {width, height, near, far}, storey, members, labels [{element, text, position, extent}],
                        sheet {identification, name, revision, status}}
            an IfcAnnotation DRAWING with a ref, placed at the camera (x the drawing's right, y its up, z toward the viewer), its
            'Box' the view volume from near to far in front of it, in the Annotation sub-context of the view and scale
            (drawing_context); an IfcGroup DRAWING of it, its labels (IfcAnnotation TEXT, IfcTextLiteralWithExtent, assigned to
            their elements by IfcRelAssignsToProduct: put_label) and the members given; its document an IfcDocumentInformation
            DRAWING with an IfcDocumentReference associated to it, and a sheet an IfcDocumentInformation SHEET relating the
            drawings' documents (put_sheet). IFC2X3 is refused (drawing_schema).
        update_drawing {id, ...}
            the same fields in place, keeping the GlobalIds; what is not given stays where it is in the model (drawing_parts).
        remove_drawing {id, confirm}
            the drawing with its labels, group, documents, place on a sheet and a sub-context nothing else uses.
        set_material_style {material, target_view, target_scale, curve, hatching, fill, remove}
            an IfcMaterialDefinitionRepresentation of the material: an IfcStyledItem of an IfcCurveStyle and an IfcFillAreaStyle
            (IfcFillAreaStyleHatching, a colour) of draughting, in the model context or a view's sub-context.
    and a reader, drawing_facts, which gives a drawing of this form as create_drawing takes it. delete_elements refuses a drawing,
    a copy joins none of its original's drawings (unshare_drawings) and copy_building copies no drawing (of_drawing). And a fix:
        set_properties
            a Status or LoadBearing it writes in an element's common set stays; the create step's value no longer replaces it at
            the end of apply (write_marked).

    Since 1.38.0 (catalogue 1.34.0; more shapes and building parts, from a study of a modelling program), new fields:

        create_element's stair {..., rise, max_riser, end}
            risers and riser_height may be null: found from the rise (null: the storey's height above z), the fewest risers no
            higher than max_riser (default STAIR_MAX_RISER), and tread_length null from end (a straight stair from at to end) or
            Blondel's 2R + G (stair_measures). The stair gets Pset_StairCommon, its flights WaistThickness, and a note states the
            measures; stair_facts reads them back.
        create_element's railing {path: null, ..., sides, inset}
            with part_of a stair, a railing along its flights and round its landings on the left, right or both sides, its top at
            the height above the nosings' line (stair_layout, stair_runs): a round rail swept along each run
            (IfcSweptDiskSolidPolygonal; IfcSweptDiskSolid in IFC2X3), posts and panels (stair_railing_shape), Pset_RailingCommon's
            Height and Diameter, and Qto_RailingBaseQuantities.Length along the slope.
        create_slab {..., slope {direction, angle, rise, at}}
            a slab whose top slopes (slab_slope): drawn in the sloping plane and extruded straight down, so that its edges stay
            plumb; mirror_elements mirrors it exactly (sloping_slab), and edit_element refuses its measures.
        create_roof {..., direction}
            a roof follows an outline that is not a rectangle along x and y: flat and shed over any outline, gable and hip over a
            convex one (roof_outline, roof_outline_faces), and direction turns a gable's ridge or a shed's fall any way;
            edit_element only lifts such a roof (roof_follows_outline).

    Since 1.39.0 (catalogue 1.35.0; renovation, B3: what stands, what is built and what is taken down, and when), four new
    operations:

        set_status {ids, status}
            Status (PEnum_ElementStatus: NEW, EXISTING, DEMOLISH, TEMPORARY, OTHER, NOTKNOWN, UNSET) in each element's own common
            set, whichever its class has (status_set: Pset_<Class>Common, else Pset_<Class>TypeCommon, up the class hierarchy);
            types, classes without one and IFC2X3 are refused.
        create_phase {name, identification, description, schedule, predefined_type, start, finish, sequence_after}
            an IfcTask with a ref (IfcTaskTypeEnum, IfcTaskTime), a root task of an IfcWorkSchedule PLANNED by an
            IfcRelAssignsToControl, the schedule made and declared to the IfcProject (IfcRelDeclares) when the model has none of the
            name (schedule_named), following another phase by an IfcRelSequence FINISH_START. IFC2X3 is refused (phase_schema).
        assign_phase {ids, phase, remove}
            the products the phase operates on, by one IfcRelAssignsToProcess of the task.
        remove_phase {id, confirm}
            the task with its time, relationships and nested tasks (detach); a schedule left without tasks goes too.
    and a reader, phase_facts, which gives the schedules, the phases and each element's status and phases. delete_elements refuses
    a phase and removes an assignment left without elements, and a copied product is in its original's phases (share_phases).
    """

    CREATES = ("create_wall", "create_slab", "create_roof", "create_dormer", "create_opening", "create_spaces", "define_type", "create_element", "append_type", "copy_elements", "lift_type", "split_wall", "create_footings", "create_assembly", "array_elements", "create_coverings", "create_slab_opening", "define_type_from_element", "create_separation_line", "create_terrain", "create_building", "create_existing_building", "create_property_line", "copy_building", "create_drawing", "create_phase")
    ROOF_TYPES = {"gable": "GABLE_ROOF", "hip": "HIP_ROOF", "shed": "SHED_ROOF", "flat": "FLAT_ROOF", "gambrel": "GAMBREL_ROOF", "mansard": "MANSARD_ROOF"}
    # The limits the app's validator (src/ai/write-tools.js) checks, checked here too, so that every client is held to them
    # (model-ops.json 1.0.0 in ifc-model-ops: max_ids, max_rooms, max_outline, max_depth, layers_thickness, min_wall_length).
    MAX_IDS = 500
    MAX_ROOMS = 200
    MAX_OUTLINE = 500
    MAX_DEPTH = 200.0
    MAX_LAYERS_THICKNESS = 5.0
    MIN_WALL = 0.01
    MAX_WALL_BASE = 20.0
    GUID_CHARS = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$")  # IFC's base 64

    MAX_CHANGESET_ID = 200

    def __init__(self, model, changeset_id=None, history=None, libraries=None):
        import ifcopenshell.util.unit
        if changeset_id is not None and (not isinstance(changeset_id, str) or not changeset_id.strip()
                                         or len(changeset_id) > self.MAX_CHANGESET_ID):
            raise DataspatiumError("changeset_id must be a text of 1 to %d characters" % self.MAX_CHANGESET_ID)
        self.changeset_id = changeset_id  # with an id, the GlobalIds the steps make are derived from it (derived_global_id)
        self.history = self.checked_history(history)  # with it, the change set's own owner history (stamp_history)
        if libraries is not None and not callable(libraries) and not isinstance(libraries, dict):
            raise DataspatiumError("libraries must be a function or a dict from a library's name to {file, uri, name, version, date}")
        self.libraries = libraries  # the libraries the host opened for append_type and update_type (library)
        self._top_before = None  # the highest STEP id before the first apply: what is above it the change set made
        self.derived = []  # [step, n, GlobalId] of each GlobalId derived, in order
        self.steps_done = 0  # the steps applied so far, so that a second apply numbers its steps on from the first
        self._after_steps = 0  # the GlobalIds derived for step 0, the work after the steps, over every apply
        self.step_log = []  # what each step, and the work after the steps (step 0), did in IFC (step_record)
        self._step_touched = set()  # the ids of the elements touched since the last step_mark
        self.m = model
        try:
            self.scale = float(ifcopenshell.util.unit.calculate_unit_scale(model) or 1.0)  # metres per file unit
        except Exception:
            self.scale = 1.0
        self.refs = {}
        self._own_material = set()  # elements this change set gave a material by name (op_assign, F84 a)
        self.created = []
        self.changed = {}
        self.deleted = []
        self.notes = []  # what an operation could not do in the file's schema, for the report
        self.n_created = 0
        owners = model.by_type("IfcOwnerHistory")
        self.owner = owners[0] if owners else None
        self._body = None
        self._axis = None
        self._schema = None
        self.marks = {"LoadBearing": {}, "Status": {}}  # element id -> what its create step gave (write_marked)
        self.written = set()  # (element id, set, property) that set_properties wrote, which write_external may replace
        self.rejoin = set()  # ids of walls whose joins edit_element or transform_elements undid, for join_walls
        self.moved = {}  # wall id -> (axis, thickness) before the change set first moved or resized it, for fit_spaces
        self.slid = set()  # ids of doors and windows that moved along a wall that stayed, for fit_spaces
        self.fill_sizes = {}  # (width, height) in metres of the door and window types this change set defines, by STEP id
        self.unbounded = set()  # ids of spaces a deleted element bounded, whose other faces space_boundaries writes anew
        self._hands = {}  # door and window type id -> its type of the other hand, made once (hand_type, 1.36.0)
        self._squared = []  # (extrusion, its old profile, the note) of the walls square_wall squared in this step

    # -- units, lookups and bookkeeping
    def u(self, metres):
        return float(metres) / self.scale

    def entity(self, ref):
        """An element by its STEP id, its GlobalId (22 characters: a proposal names elements so, decision F34 a at Dataregium), or a
        ref of this change set."""
        if isinstance(ref, str) and ref in self.refs:
            return self.refs[ref]
        if isinstance(ref, str) and len(ref) == 22 and not ref.isdigit() and self.GUID_CHARS.issuperset(ref):
            try:
                e = self.m.by_guid(ref)
            except Exception:
                e = None
            if e is None:
                raise DataspatiumError("no element with GlobalId %r" % (ref,))
            return e
        try:
            e = self.m.by_id(int(ref))
        except Exception:
            raise DataspatiumError("no element with id %r" % (ref,))
        if e is None:
            raise DataspatiumError("no element with id %r" % (ref,))
        return e

    def spatial(self, e):
        """Whether an entity is of the spatial structure or the project: a site, a building, a storey, a space, a zone or the context
        (IfcSpatialElement in IFC4 and later, IfcSpatialStructureElement in IFC2X3, IfcProject and IfcProjectLibrary)."""
        return any(e.is_a(c) for c in ("IfcSpatialElement", "IfcSpatialStructureElement", "IfcProject", "IfcContext"))

    MAX_PARENTS = 16  # the most classes above a class that a step names; the core follows a hierarchy as deep

    def class_parents(self, given):
        """set_classification's parents checked: a list, from the top of the system down, of {code, name, uri}, each with a code or
        a name, as (code, name, uri); none for null or an empty list."""
        if given is None:
            return []
        if not isinstance(given, (list, tuple)):
            raise DataspatiumError("parents is a list of {code, name, uri}, from the top of the system down, or null")
        if len(given) > self.MAX_PARENTS:
            raise DataspatiumError("at most %d parents" % self.MAX_PARENTS)
        out = []
        for i, p in enumerate(given):
            if not isinstance(p, dict) or set(p) - {"code", "name", "uri"}:
                raise DataspatiumError("parent %d is an object {code, name, uri}" % (i + 1))
            code, name, uri = (str(p.get(k) or "").strip() or None for k in ("code", "name", "uri"))
            if not code and not name:
                raise DataspatiumError("parent %d needs a code or a name" % (i + 1))
            out.append((code, name, uri))
        return out

    def drop_class(self, ref):
        """A reference nothing uses any more removed, and the classes above it that nothing else uses after it."""
        while ref is not None and ref.is_a("IfcClassificationReference") and not self.m.get_total_inverses(ref):
            above = ref.ReferencedSource
            self.m.remove(ref)
            ref = above

    def classifiable(self, op):
        """The elements of op that a class may go on: objects and types (IfcObjectDefinition), the spatial structure too. Anything
        else, such as a material or a profile, is refused by name, as IfcRelAssociatesClassification relates no resource."""
        out = self.elements(op)
        for e in out:
            if not e.is_a("IfcObjectDefinition"):
                raise DataspatiumError("#%d is an %s: a class goes on elements, types and the spatial structure (site, building, storey, space), not on a resource such as a material or a profile; give a material by its name in materials" % (e.id(), e.is_a()))
        return out

    def classified_materials(self, op):
        """The materials of op's `materials` (1.8.0): every IfcMaterial of each name given, as set_material finds them; [] when the
        field is left out or null. IFC4 and IFC 4.3 relate a class to a material through an IfcExternalReferenceRelationship, since
        IfcRelAssociatesClassification relates no resource (IfcMaterialClassificationRelationship is deprecated since IFC4)."""
        names = op.get("materials")
        if names is None:
            return []
        if not isinstance(names, (list, tuple)) or not names:
            raise DataspatiumError("materials must be a list of the names of the model's materials, or null")
        if len(names) > self.MAX_IDS:
            raise DataspatiumError("at most %d materials in one step" % self.MAX_IDS)
        out = []
        for given in names:
            name = str(given or "").strip()
            found = [x for x in self.m.by_type("IfcMaterial") if name and str(x.Name or "") == name]
            if not found:
                known = sorted({str(x.Name) for x in self.m.by_type("IfcMaterial") if x.Name})
                raise DataspatiumError("the model has no material named %r; its materials are %s" % (name, ", ".join(known[:30]) or "none"))
            out.extend(x for x in found if x not in out)
        return out

    def classified_profiles(self, op):
        """The profiles of op's `profiles` (1.22.0): every IfcProfileDef whose ProfileName is one of the names given; [] when the
        field is left out or null. A profile is a resource like a material: IFC4 and IFC 4.3 relate its class through an
        IfcExternalReferenceRelationship (the profile's inverse HasExternalReference)."""
        names = op.get("profiles")
        if names is None:
            return []
        if not isinstance(names, (list, tuple)) or not names:
            raise DataspatiumError("profiles must be a list of the names (ProfileName) of the model's profiles, or null")
        if len(names) > self.MAX_IDS:
            raise DataspatiumError("at most %d profiles in one step" % self.MAX_IDS)
        out = []
        for given in names:
            name = str(given or "").strip()
            found = [x for x in self.m.by_type("IfcProfileDef") if name and str(x.ProfileName or "") == name]
            if not found:
                known = sorted({str(x.ProfileName) for x in self.m.by_type("IfcProfileDef") if x.ProfileName})
                raise DataspatiumError("the model has no profile named %r; its profiles are %s" % (name, ", ".join(known[:30]) or "none"))
            out.extend(x for x in found if x not in out)
        return out

    @staticmethod
    def resource_references(x):
        """The IfcExternalReferenceRelationships of a material (HasExternalReferences) or a profile (HasExternalReference)."""
        return getattr(x, "HasExternalReferences", None) or getattr(x, "HasExternalReference", None) or ()

    def elements(self, op):
        ids = op.get("ids")
        if not isinstance(ids, (list, tuple)) or not ids:
            raise DataspatiumError("ids must be a list of element ids or refs")
        if len(ids) > self.MAX_IDS:
            raise DataspatiumError("at most %d ids in one step" % self.MAX_IDS)
        return [self.entity(x) for x in ids]

    def storey(self, name, top=False):
        """A storey by its name; without one the lowest, or with top the highest. Since 1.34.0 a model may hold more than one building
        (create_building): a name is looked for among all the storeys, and a name that storeys of two buildings have is refused, to
        be given as "building/storey" (the building's name, a slash and the storey's) or as the storey's GlobalId, which are taken
        too; without a name the storey is the lowest (or highest) of the first building that has storeys."""
        storeys = self.m.by_type("IfcBuildingStorey")
        if not storeys:
            raise DataspatiumError("the model has no storey; create one with create_storeys_and_grid first")
        if name is None or str(name).strip() == "":
            pool = next((own for own in (self.storeys_of(b) for b in self.m.by_type("IfcBuilding")) if own), storeys)
            ordered = sorted(pool, key=lambda s: _topo_elevation(s, self.scale))  # IFC4.3's storeys have their height in the placement
            return ordered[-1] if top else ordered[0]
        text = str(name)
        if len(text) == 22 and self.GUID_CHARS.issuperset(text):
            try:
                e = self.m.by_guid(text)
            except Exception:
                e = None
            if e is not None and e.is_a("IfcBuildingStorey"):
                return e

        def same(a, b, exact):
            a, b = str(a or "").strip(), str(b or "").strip()
            return a == b if exact else a.lower() == b.lower()
        for exact in (True, False):
            found = [s for s in storeys if same(s.Name, text, exact)]
            owners = {}
            for s in found:
                owners.setdefault(self.building_of(s), s)
            if len(owners) > 1:
                raise DataspatiumError("storeys of %d buildings are named %r; give the storey as building/storey (%s) or by its GlobalId"
                                       % (len(owners), text, ", ".join("%s/%s" % (_ifc_text(b.Name) if b is not None else "?", _ifc_text(s.Name)) for b, s in owners.items())))
            if found:
                return found[0]
        for exact in (True, False):
            for k in [k for k, c in enumerate(text) if c == "/"]:
                for b in self.m.by_type("IfcBuilding"):
                    if same(b.Name, text[:k], exact):
                        for s in self.storeys_of(b):
                            if same(s.Name, text[k + 1:], exact):
                                return s
        raise DataspatiumError("no storey named %r; the storeys are %s" % (name, ", ".join(self.storey_label(s) for s in storeys)))

    def building_of(self, storey):
        """The IfcBuilding a storey (or a part of one) is aggregated in, or None."""
        e = storey
        for _ in range(8):
            e = next((r.RelatingObject for r in (getattr(e, "Decomposes", None) or ()) if r.is_a("IfcRelAggregates")), None)
            if e is None or e.is_a("IfcBuilding"):
                return e
        return None

    def storeys_of(self, building):
        """The storeys of a building, in the file's order."""
        return [s for s in self.m.by_type("IfcBuildingStorey") if self.building_of(s) == building]

    def storeys_beside(self, storey):
        """The storeys of the storey's building (all the model's when it is in none), which its height is measured against."""
        b = self.building_of(storey)
        return self.storeys_of(b) if b is not None else self.m.by_type("IfcBuildingStorey")

    def storey_label(self, s):
        """A storey's name, after its building's when the model has more than one building."""
        if len(self.m.by_type("IfcBuilding")) > 1 and self.building_of(s) is not None:
            return "%s/%s" % (_ifc_text(self.building_of(s).Name), _ifc_text(s.Name))
        return str(s.Name)

    def building_named(self, given):
        """create_storeys_and_grid's building: an IfcBuilding by its name, GlobalId, STEP id or ref; null is the model's first
        building, made under the site when it has none (building)."""
        if given is None or str(given).strip() == "":
            return self.building()
        text = str(given).strip()
        if isinstance(given, int) or text in self.refs or (len(text) == 22 and self.GUID_CHARS.issuperset(text) and not text.isdigit()):
            e = self.entity(given)
            if not e.is_a("IfcBuilding"):
                raise DataspatiumError("building must name a building (IfcBuilding), not %s #%d" % (e.is_a(), e.id()))
            return e
        buildings = self.m.by_type("IfcBuilding")
        for exact in (True, False):
            found = [b for b in buildings if (str(b.Name or "") == text if exact else str(b.Name or "").lower() == text.lower())]
            if found:
                return found[0]
        raise DataspatiumError("no building named %r; the buildings are %s" % (text, ", ".join(str(b.Name) for b in buildings) or "none"))

    def container(self, e):
        import ifcopenshell.util.element as el
        try:
            return el.get_container(e)
        except Exception:
            return None

    def record(self, e, storey=None):
        return {"id": e.id(), "guid": getattr(e, "GlobalId", None), "ifc_class": e.is_a(), "name": _ifc_text(getattr(e, "Name", None)),
                "storey": _ifc_text(getattr(storey, "Name", None)) if storey is not None else None}

    def register(self, e, storey=None, ref=True):
        rec = self.record(e, storey)
        if ref:
            self.n_created += 1
            rec["ref"] = "new-%d" % self.n_created
            self.refs[rec["ref"]] = e
        self.created.append(rec)
        return rec

    def touch(self, e):
        self._step_touched.add(e.id())
        if any(c["id"] == e.id() for c in self.created):
            return
        self.changed[e.id()] = self.record(e, self.container(e))

    # -- the right class (decision B-57.2): every class and enumeration value an operation sets is checked against the schema
    def schema_def(self):
        if self._schema is None:
            self._schema = _ifc_schema(getattr(self.m, "schema_identifier", None) or self.m.schema)
        return self._schema

    def check_class(self, ifc_class):
        """The entity's declaration in the file's schema; a DataspatiumError, with the classes to use instead, when it does not exist
        there or is abstract."""
        schema = self.schema_def()
        decl = _ifc_declaration(schema, ifc_class)
        if decl is not None and decl.as_entity() is not None and not decl.is_abstract():
            return decl
        if decl is not None and decl.as_entity() is not None:
            raise DataspatiumError("%s is abstract in %s; use one of %s" % (ifc_class, schema.name(), ", ".join(_ifc_concrete(decl)[:30])))
        import difflib
        near = difflib.get_close_matches(str(ifc_class), [d.name() for d in schema.declarations() if d.as_entity() is not None and not d.is_abstract()], 8, 0.6)
        raise DataspatiumError("%s is not an entity of %s%s" % (ifc_class, schema.name(), "; near: " + ", ".join(near) if near else ""))

    def check_enum(self, e, value, attribute="PredefinedType"):
        """Whether the schema gives the element the enumeration `attribute`; a DataspatiumError that lists the allowed values for one
        it does not take, and for USERDEFINED without the name of the type (ObjectType on an occurrence, ElementType on a type)."""
        items = _ifc_enum_items(self.check_class(e.is_a()), attribute)
        if items is None:
            return False
        gone = DEPRECATED_VALUES.get(self.m.schema, {}).get(e.is_a(), ()) if attribute == "PredefinedType" else ()
        allowed = [i for i in items if i not in gone]
        if value in gone:
            raise DataspatiumError("%s is deprecated for %s in %s (bSI rule IFC102); use one of %s" % (value, e.is_a(), self.schema_def().name(), ", ".join(allowed)))
        if value not in items:
            raise DataspatiumError("%s is not a %s of %s in %s; it takes %s" % (value, attribute, e.is_a(), self.schema_def().name(), ", ".join(allowed)))
        if value == "USERDEFINED" and attribute == "PredefinedType":
            named = "ElementType" if e.is_a("IfcTypeObject") else "ObjectType"
            if not str(getattr(e, named, None) or "").strip():
                raise DataspatiumError("%s USERDEFINED needs %s, the name of the user-defined type; or use one of %s" % (e.is_a(), named, ", ".join(i for i in allowed if i not in ("USERDEFINED", "NOTDEFINED"))))
        return True

    def predefined(self, e, value):
        """Set the element's PredefinedType after check_enum; an entity whose schema has none (walls, doors and windows in IFC2X3)
        takes nothing."""
        if self.check_enum(e, value):
            e.PredefinedType = value

    # -- the file's structure
    def root(self, ifc_class, name):
        import ifcopenshell.guid
        self.check_class(ifc_class)
        e = self.m.create_entity(ifc_class, GlobalId=ifcopenshell.guid.new(), Name=str(name))
        if self.owner is not None:
            e.OwnerHistory = self.owner
        return e

    def owner_settings(self):
        """IFC2X3 needs an owner history on every IfcRoot, also on the relationships the API makes: lend it the file's."""
        import ifcopenshell.api.owner.settings as settings
        if self.m.schema != "IFC2X3" or self.owner is None:
            return None
        previous = (settings.get_user, settings.get_application)
        owner = self.owner
        settings.get_user = lambda _file: owner.OwningUser
        settings.get_application = lambda _file: owner.OwningApplication
        return previous

    @staticmethod
    def restore_owner_settings(previous):
        if previous is None:
            return
        import ifcopenshell.api.owner.settings as settings
        settings.get_user, settings.get_application = previous

    def building(self):
        import ifcopenshell.api.aggregate
        buildings = self.m.by_type("IfcBuilding")
        if buildings:
            return buildings[0]
        site = self.site()
        building = self.root("IfcBuilding", "Building")
        building.CompositionType = "ELEMENT"
        building.ObjectPlacement = self.placement(site.ObjectPlacement, 0, 0, 0)
        ifcopenshell.api.aggregate.assign_object(self.m, products=[building], relating_object=site)
        self.register(building, ref=False)
        return building

    def site(self, name=None):
        """The file's site: the first IfcSite, or a new one under the project, with the buildings that hung on the project moved under it."""
        import ifcopenshell.api.aggregate
        sites = self.m.by_type("IfcSite")
        if sites:
            return sites[0]
        projects = self.m.by_type("IfcProject")
        if not projects:
            raise DataspatiumError("the model has no IfcProject")
        site = self.root("IfcSite", name or "Site")
        site.CompositionType = "ELEMENT"
        site.ObjectPlacement = self.placement(None, 0, 0, 0)
        ifcopenshell.api.aggregate.assign_object(self.m, products=[site], relating_object=projects[0])
        for building in self.m.by_type("IfcBuilding"):
            if any(rel.RelatingObject.id() == projects[0].id() for rel in (building.Decomposes or ())):
                ifcopenshell.api.aggregate.assign_object(self.m, products=[building], relating_object=site)
                self.touch(building)
        self.register(site, ref=False)
        return site

    def model_context(self):
        """The 3D model context (ContextType Model, not a sub-context), made when the file has none."""
        parents = [c for c in self.m.by_type("IfcGeometricRepresentationContext") if not c.is_a("IfcGeometricRepresentationSubContext") and (c.ContextType or "Model") == "Model"]
        if parents:
            return parents[0]
        import ifcopenshell.api.context
        return ifcopenshell.api.context.add_context(self.m, context_type="Model")

    def length_unit(self):
        """The project's length unit (an IfcNamedUnit), or None."""
        for project in self.m.by_type("IfcProject"):
            units = project.UnitsInContext
            for unit in ((units.Units or ()) if units is not None else ()):
                if unit.is_a("IfcNamedUnit") and getattr(unit, "UnitType", None) == "LENGTHUNIT":
                    return unit
        return None

    def body(self):
        if self._body is not None:
            return self._body
        subs = [c for c in self.m.by_type("IfcGeometricRepresentationSubContext") if (c.ContextIdentifier or "") == "Body"]
        if subs:
            self._body = subs[0]
            return subs[0]
        import ifcopenshell.api.context
        self._body = ifcopenshell.api.context.add_context(self.m, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=self.model_context())
        return self._body

    def axis_context(self):
        """The sub-context of the walls' 'Axis' representations (Model/Axis/GRAPH_VIEW), made when the file has none."""
        if self._axis is not None:
            return self._axis
        subs = [c for c in self.m.by_type("IfcGeometricRepresentationSubContext") if (c.ContextIdentifier or "") == "Axis"]
        if subs:
            self._axis = subs[0]
            return subs[0]
        import ifcopenshell.api.context
        self._axis = ifcopenshell.api.context.add_context(self.m, context_type="Model", context_identifier="Axis", target_view="GRAPH_VIEW", parent=self.model_context())
        return self._axis

    def contain(self, e, storey):
        import ifcopenshell.api.spatial
        ifcopenshell.api.spatial.assign_container(self.m, products=[e], relating_structure=storey)

    # -- geometry, in file units
    def point(self, x, y, z=None):
        return self.m.createIfcCartesianPoint([float(x), float(y)] if z is None else [float(x), float(y), float(z)])

    def direction(self, x, y, z=None):
        return self.m.createIfcDirection([float(x), float(y)] if z is None else [float(x), float(y), float(z)])

    def axis3(self, x, y, z, dx=1.0, dy=0.0):
        return self.m.createIfcAxis2Placement3D(self.point(x, y, z), self.direction(0, 0, 1), self.direction(dx, dy, 0))

    def placement(self, parent, x, y, z, dx=1.0, dy=0.0):
        return self.m.createIfcLocalPlacement(parent, self.axis3(x, y, z, dx, dy))

    def shape(self, solid):
        rep = self.m.createIfcShapeRepresentation(self.body(), "Body", "SweptSolid", [solid])
        return self.m.createIfcProductDefinitionShape(None, None, [rep])

    def box(self, length, width, height, x0=0.0, y0=0.0, z0=0.0):
        """A rectangle of length (X) by width (Y) with its corner at (x0, y0), extruded height along Z from z0."""
        position = self.m.createIfcAxis2Placement2D(self.point(x0 + length / 2.0, y0 + width / 2.0), None)
        profile = self.m.createIfcRectangleProfileDef("AREA", None, position, float(length), float(width))
        return self.shape(self.m.createIfcExtrudedAreaSolid(profile, self.axis3(0, 0, z0), self.direction(0, 0, 1), float(height)))

    def closed(self, outline):
        """A closed IfcPolyline through (x, y) corners: a repeated first corner at the end is dropped, and the line closes on the first
        corner's own IfcCartesianPoint, not a copy of it (bSI rule GEM111)."""
        corners = [tuple(float(v) for v in p) for p in outline]
        while len(corners) > 1 and corners[-1] == corners[0]:
            corners.pop()
        if len(corners) < 3:
            raise DataspatiumError("an outline needs at least three different corners")
        if len(corners) > self.MAX_OUTLINE:
            raise DataspatiumError("an outline has at most %d corners" % self.MAX_OUTLINE)
        pts = [self.point(x, y) for x, y in corners]
        return self.m.createIfcPolyline(pts + pts[:1])

    def prism(self, outline, height, z0=0.0):
        """A closed outline of (x, y) points extruded height along Z from z0."""
        profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed(outline))
        return self.shape(self.m.createIfcExtrudedAreaSolid(profile, self.axis3(0, 0, z0), self.direction(0, 0, 1), float(height)))

    def wall_thickness(self, wall):
        """The YDim of the wall's rectangle profile, in file units; 0.2 m when the wall has another shape."""
        rep = getattr(wall, "Representation", None)
        for r in (rep.Representations if rep is not None else []):
            for item in (r.Items or []):
                if item.is_a("IfcExtrudedAreaSolid") and item.SweptArea.is_a("IfcRectangleProfileDef"):
                    return float(item.SweptArea.YDim)
        return self.u(0.2)

    def grid_outline(self):
        pts = []
        for g in self.m.by_type("IfcGrid"):
            for axis in list(g.UAxes or []) + list(g.VAxes or []):
                curve = axis.AxisCurve
                for p in (curve.Points if curve.is_a("IfcPolyline") else []):
                    c = list(p.Coordinates)
                    pts.append((c[0] * self.scale, c[1] * self.scale))
        if not pts:
            raise DataspatiumError("give an outline, or create a grid first so that the slab can follow it")
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]

    def wall_extent(self, storey):
        """The bounding box (x0, y0, x1, y1) of the storey's walls in its plane and the height of their tops above it, in metres;
        (None, None) when no wall on the storey has a body the app can read."""
        frame = _cs_placement(storey.ObjectPlacement)
        if frame is None:
            return None, None
        back = _cs_invert(frame)
        pts = []
        for wall in _storey_walls(storey):  # a part of another whole, such as a dormer's wall, is not one of the storey's walls
            try:
                m = _cs_placement(wall.ObjectPlacement)
                rep = wall.Representation
                if m is None or rep is None:
                    continue
                m = _cs_compose(back, m)
                for r in rep.Representations or ():
                    if (r.RepresentationIdentifier or "") == "Body":
                        pts += [_cs_at(m, p) for item in (r.Items or ()) for p in _cs_item_points(item)]
            except Exception:
                continue
        if not pts:
            return None, None
        s = self.scale
        return (min(p[0] for p in pts) * s, min(p[1] for p in pts) * s, max(p[0] for p in pts) * s, max(p[1] for p in pts) * s), max(p[2] for p in pts) * s

    # -- the operations
    def op_create_storeys_and_grid(self, op):
        import ifcopenshell.api.aggregate
        storeys = op.get("storeys") or []
        grid = op.get("grid")
        if not storeys and not grid:
            raise DataspatiumError("give storeys, a grid or both")
        if any(not isinstance(s, dict) or not str(s.get("name") or "").strip() for s in storeys):
            raise DataspatiumError("every storey needs a name")
        building = self.building_named(op.get("building"))  # catalogue 1.30.0: the building the storeys go into
        made = []
        for s in storeys:
            existing = [x for x in self.storeys_of(building) if str(x.Name or "") == str(s["name"])]
            if existing:
                self.storey_texts(existing[0], s, touch=True)
                made.append(existing[0])
                continue
            elevation = _cs_num(s, "elevation", 0.0)
            storey = self.root("IfcBuildingStorey", s["name"])
            storey.CompositionType = "ELEMENT"
            self.storey_texts(storey, s)
            if self.m.schema != "IFC4X3":
                storey.Elevation = self.u(elevation)  # deprecated in IFC4.3 (IFC102): there the placement alone gives the height
            storey.ObjectPlacement = self.placement(building.ObjectPlacement, 0, 0, self.u(elevation))
            ifcopenshell.api.aggregate.assign_object(self.m, products=[storey], relating_object=building)
            self.register(storey, ref=False)
            made.append(storey)
        if grid:
            if not isinstance(grid, dict):
                raise DataspatiumError("grid must be an object with x_spacing, x_count, y_spacing and y_count")
            self.make_grid(grid, made[0] if made else self.storey(None))

    def storey_texts(self, storey, s, touch=False):
        """A storey's optional description (Description, such as 'Plan 2 (Entré)': the entrance level said in words) and long name
        (LongName), recommendation 2 of the Praxi study; on a storey that exists already only what differs is set, and it is changed."""
        changed = False
        for key, attribute in (("description", "Description"), ("long_name", "LongName")):
            value = str(s.get(key) or "").strip()[:255]
            if value and getattr(storey, attribute, None) != value:
                setattr(storey, attribute, value)
                changed = True
        if changed and touch:
            self.touch(storey)

    def make_grid(self, grid, storey):
        xs = _cs_num(grid, "x_spacing", positive=True)
        ys = _cs_num(grid, "y_spacing", positive=True)
        xc, yc = _cs_num(grid, "x_count", 1.0, positive=True), _cs_num(grid, "y_count", 1.0, positive=True)
        if xc != int(xc) or yc != int(yc) or xc > 100 or yc > 100:
            raise DataspatiumError("x_count and y_count must be whole numbers, at most 100")
        xn, yn = int(xc), int(yc)
        width, depth = xs * xn, ys * yn
        u_axes = [self.m.createIfcGridAxis(_cs_label(i), self.m.createIfcPolyline([self.point(self.u(i * xs), 0), self.point(self.u(i * xs), self.u(depth))]), True) for i in range(xn + 1)]
        v_axes = [self.m.createIfcGridAxis(str(j + 1), self.m.createIfcPolyline([self.point(0, self.u(j * ys)), self.point(self.u(width), self.u(j * ys))]), True) for j in range(yn + 1)]
        g = self.root("IfcGrid", "Grid")
        g.ObjectPlacement = self.placement(storey.ObjectPlacement, 0, 0, 0)
        g.UAxes = u_axes
        g.VAxes = v_axes
        self.contain(g, storey)
        self.register(g, storey, ref=False)

    def op_create_wall(self, op):
        op, typ = self.with_type(op, "wall")
        storey = self.storey(op.get("storey"))
        x1, y1 = _cs_xy(op.get("start"), "start")
        x2, y2 = _cs_xy(op.get("end"), "end")
        length = math.hypot(x2 - x1, y2 - y1)
        if length < self.MIN_WALL:
            raise DataspatiumError("start and end must be at least %g m apart" % self.MIN_WALL)
        thickness = _cs_num(op, "thickness", 0.2, positive=True)
        height = _cs_num(op, "height", 3.0, positive=True)
        base = _cs_num(op, "base", 0.0)  # catalogue 1.25.0: the underside above (or below) the storey, as a basement wall on the slab's underside
        if abs(base) > self.MAX_WALL_BASE:
            raise DataspatiumError("base must be at most %g m above or below the storey, not %g" % (self.MAX_WALL_BASE, base))
        wall = self.root("IfcWall", op.get("name") or "Wall")
        wall.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(x1), self.u(y1), 0, (x2 - x1) / length, (y2 - y1) / length)
        wall.Representation = self.box(self.u(length), self.u(thickness), self.u(height), 0, -self.u(thickness) / 2.0, self.u(base))
        # The centreline as the wall's 'Axis' (Curve2D), after the body, so that the topology reads it without the geometry kernel.
        axis = self.m.createIfcPolyline([self.point(0, 0), self.point(self.u(length), 0)])
        wall.Representation.Representations = list(wall.Representation.Representations) + [self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve2D", [axis])]
        # STANDARD is deprecated (IFC102): a wall the AI calls a non-load-bearing interior wall partitions, any other is solid.
        self.predefined(wall, "PARTITIONING" if op.get("partition") is True else "SOLIDWALL")
        self.contain(wall, storey)
        self.register(wall, storey)
        self.mark_common(wall, op)
        self.give_type(wall, typ, "AXIS2", "POSITIVE", -thickness / 2.0)  # the layers centred on the axis, the first on the right

    def op_create_separation_line(self, op):
        """A room separation line (BIMCraft's in the course's section 119): an IfcVirtualElement with a ref, IFC's imaginary boundary
        between spaces that nothing physical separates (IFC 4.3: PredefinedType BOUNDARY; IFC4 and IFC2X3 have none), from start to
        end in the storey's plane, contained in the storey and placed at start along the line, its 'Axis' a Curve2D line as a wall's
        is, with no body, material or quantities, which IFC gives a virtual element none of. The topology reads it as a wall of no
        thickness (_topo_line): it closes a room that the walls leave open, create_spaces makes the room's space up to it, and the
        space is bounded by it with a VIRTUAL first-level boundary (space_faces)."""
        storey = self.storey(op.get("storey"))
        x1, y1 = _cs_xy(op.get("start"), "start")
        x2, y2 = _cs_xy(op.get("end"), "end")
        length = math.hypot(x2 - x1, y2 - y1)
        if length < self.MIN_WALL:
            raise DataspatiumError("start and end must be at least %g m apart" % self.MIN_WALL)
        context = self.axis_context()
        e = self.root("IfcVirtualElement", op.get("name") or "Separation line")
        e.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(x1), self.u(y1), 0, (x2 - x1) / length, (y2 - y1) / length)
        axis = self.m.createIfcPolyline([self.point(0, 0), self.point(self.u(length), 0)])
        e.Representation = self.m.createIfcProductDefinitionShape(None, None, [self.m.createIfcShapeRepresentation(context, "Axis", "Curve2D", [axis])])
        if _ifc_enum_items(self.check_class("IfcVirtualElement")) is not None:
            self.predefined(e, "BOUNDARY")
        self.contain(e, storey)
        self.register(e, storey)

    def op_create_slab(self, op):
        op, typ = self.with_type(op, "slab")
        storey = self.storey(op.get("storey"))
        thickness = _cs_num(op, "thickness", 0.25, positive=True)
        outline = op.get("outline") or self.grid_outline()
        if not isinstance(outline, (list, tuple)) or len(outline) < 3:
            raise DataspatiumError("outline must be at least three [x, y] points")
        pts = [_cs_xy(p, "outline") for p in outline]
        sloped = self.slab_slope(op.get("slope"), pts) if op.get("slope") is not None else None
        slab = self.root("IfcSlab", op.get("name") or "Slab")
        slab.ObjectPlacement = self.placement(storey.ObjectPlacement, 0, 0, 0)
        if sloped is None:
            slab.Representation = self.prism([(self.u(x), self.u(y)) for x, y in pts], self.u(thickness), -self.u(thickness))
        else:  # catalogue 1.34.0: its top in the sloping plane, drawn there and extruded straight down, so that its edges stay plumb
            rise_to, angle, height = sloped
            pitch = math.radians(angle)
            fall = (-rise_to[0], -rise_to[1])
            top = [(x, y, height(x, y)) for x, y in pts]
            sin, cos = math.sin(pitch), math.cos(pitch)
            solid = self.plane_solid(top, (fall[0] * sin, fall[1] * sin, cos), (-fall[1], fall[0], 0.0), thickness / cos, (0.0, -sin, -cos))
            slab.Representation = self.shape(solid)
            self.notes.append("slab %s rises %.4g degrees (%.4g %%) toward %.4g degrees, its top %.4g m to %.4g m above the storey"
                              % (_ifc_text(slab.Name), angle, 100.0 * math.tan(pitch), math.degrees(math.atan2(rise_to[1], rise_to[0])) % 360.0,
                                 min(p[2] for p in top), max(p[2] for p in top)))
        self.predefined(slab, "FLOOR")
        self.contain(slab, storey)
        self.register(slab, storey)
        self.mark_common(slab, op)
        self.give_type(slab, typ, "AXIS3", "NEGATIVE", 0.0)  # the top at the storey, the first layer at the top (a sloping top too)

    MAX_SLAB_SLOPE = 60  # degrees: the steepest slab create_slab's slope makes (catalogue 1.34.0); steeper is a wall or a roof

    def slab_slope(self, slope, pts):
        """A sloping slab's top (create_slab's slope, catalogue 1.34.0): (the unit direction it rises toward in the storey's plane,
        its angle in degrees, the height of its top above the storey at (x, y) in metres). slope is {direction, angle, rise, at}:
        direction degrees counter-clockwise from x, the way it rises; angle degrees, or rise the metres its top rises across the outline
        in that direction, one of the two; at the point [x, y] where its top lies at the storey (default the outline's lowest)."""
        if not isinstance(slope, dict):
            raise DataspatiumError("slope must be {direction, angle, rise, at}")
        a = math.radians(_cs_num(slope, "direction", unit="degrees"))
        d = (round(math.cos(a), 12) + 0.0, round(math.sin(a), 12) + 0.0)
        along = [x * d[0] + y * d[1] for x, y in pts]
        span = max(along) - min(along)
        if (slope.get("angle") is None) == (slope.get("rise") is None):
            raise DataspatiumError("give slope.angle (degrees) or slope.rise (metres across the outline), one of the two")
        if slope.get("angle") is not None:
            angle = _cs_num(slope, "angle", positive=True, unit="degrees")
        else:
            angle = math.degrees(math.atan2(_cs_num(slope, "rise", positive=True), span))
        if angle > self.MAX_SLAB_SLOPE:
            raise DataspatiumError("a slab slopes at most %g degrees, not %.4g; a steeper one is a wall or a roof" % (self.MAX_SLAB_SLOPE, angle))
        base = min(along)
        if slope.get("at") is not None:
            ax, ay = _cs_xy(slope.get("at"), "slope.at")
            base = ax * d[0] + ay * d[1]
        tan = math.tan(math.radians(angle))
        return d, angle, lambda x, y: (x * d[0] + y * d[1] - base) * tan

    def op_create_roof(self, op):
        """A roof over a rectangle: an IfcRoof in the storey (the highest when none is named) that aggregates one roof slab (IfcSlab
        ROOF) per face, the roof alone with a ref. The rectangle is the outline's bounding box or the storey's walls'; the eaves lie on
        its sides at base above the storey (by default the top of the walls, else 2.7 m), every face rises inward at the pitch (the
        ridge base + half the span x tan(pitch) high), and the overhang reaches beyond the sides. A face is the polygon of its outline
        in its own plane (Axis the face's normal, RefDirection along the eaves), extruded straight up by thickness / cos(pitch): its
        thickness at right angles is the given one, and neighbouring faces meet in the vertical planes through the ridge and the hips
        without a gap or an overlap. A gambrel or mansard roof (1.18.0) has two tiers of faces (_cs_roof_tiers): the lower ones rise at
        lower_pitch (default 60 degrees, steeper than pitch) from the eaves to the break, `break` metres in (default a third of half the
        shorter span), and the upper ones at pitch (default 25 degrees) from there."""
        import ifcopenshell.api.aggregate
        op, typ = self.with_type(op, "roof")
        shape = str(op.get("shape") or "").strip().lower()
        if shape not in self.ROOF_TYPES:
            raise DataspatiumError("shape must be gable, hip, shed, flat, gambrel or mansard")
        tiered = shape in ("gambrel", "mansard")
        if not tiered and (op.get("lower_pitch") is not None or op.get("break") is not None):
            raise DataspatiumError("lower_pitch and break are for a gambrel or mansard roof; leave them null")
        storey = self.storey(op.get("storey"), top=True)
        flat = shape == "flat"
        pitch = 0.0 if flat else _cs_num(op, "pitch", 10.0 if shape == "shed" else 25.0 if tiered else 30.0, unit="degrees")
        if not flat and not 0.0 < pitch <= 75.0:
            raise DataspatiumError("pitch must be more than 0 and at most 75 degrees; use shape flat for a flat roof")
        overhang = _cs_num(op, "overhang", 0.0 if flat else 0.4)
        if overhang < 0:
            raise DataspatiumError("overhang must be zero or more (metres)")
        thickness = _cs_num(op, "thickness", 0.25, positive=True)
        ridge = str(op.get("ridge") or "").strip().lower() or None
        if ridge not in (None, "x", "y"):
            raise DataspatiumError("ridge must be x, y or null")
        direction = None if op.get("direction") is None else _cs_num(op, "direction", unit="degrees")  # catalogue 1.34.0
        if direction is not None and ridge is not None:
            raise DataspatiumError("give ridge or direction, not both")
        if direction is not None and shape not in ("gable", "shed"):
            raise DataspatiumError("direction is a gable's ridge or the way a shed roof falls; leave it null for a %s roof" % shape)
        outline = op.get("outline")
        extent, top = self.wall_extent(storey) if not outline or op.get("base") is None else (None, None)
        pts, polygon = None, None
        if outline:
            if not isinstance(outline, (list, tuple)) or len(outline) < 3:
                raise DataspatiumError("outline must be at least three [x, y] points")
            pts = [_cs_xy(p, "outline") for p in outline]
            extent = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
        elif extent is None:
            raise DataspatiumError("give an outline: storey %r has no walls whose shape the app can read" % _ifc_text(storey.Name))
        if pts is None and direction is not None:
            pts = [(extent[0], extent[1]), (extent[2], extent[1]), (extent[2], extent[3]), (extent[0], extent[3])]
        if pts is not None and (direction is not None or not _cs_rectangle(pts)):
            # catalogue 1.34.0: the roof follows the outline itself, in any direction (roof_outline_faces); a hip roof over an
            # outline that is not convex, and gambrel and mansard roofs, still cover its bounding box.
            polygon = self.roof_outline(pts, shape, extent)
            if polygon is None:
                self.notes.append("the roof's outline is not a rectangle along x and y (%d corners)%s, so the %s roof covers its bounding box%s"
                                  % (len(pts), " nor convex" if shape in ("gable", "hip") else "", shape,
                                     "; give a convex outline, or make one roof for each rectangle of it" if shape in ("gable", "hip") else ""))
        x0, y0, x1, y1 = extent
        length, width = x1 - x0, y1 - y0
        if length < 0.1 or width < 0.1:
            raise DataspatiumError("the roof must span at least 0.1 m along x and along y, not %.3g x %.3g m" % (length, width))
        base = _cs_num(op, "base", 2.7 if top is None else top)
        inset, lower = None, pitch
        if tiered:
            half = (min(length, width) if shape == "mansard" or ridge is None else width if ridge == "x" else length) / 2.0
            lower = _cs_num(op, "lower_pitch", 60.0, unit="degrees")
            if not pitch < lower <= 85.0:
                raise DataspatiumError("lower_pitch must be steeper than pitch (%g degrees) and at most 85 degrees" % pitch)
            inset = _cs_num(op, "break", round(half / 3.0, 3), positive=True)
            if inset > half - 0.05:
                raise DataspatiumError("break must leave at least 0.05 m to the middle of the roof: less than %g m, not %g" % (round(half - 0.05, 3), inset))
        name = op.get("name") or "Roof"
        roof = self.root("IfcRoof", name)
        roof.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(x0), self.u(y0), self.u(base))
        if self.m.schema == "IFC2X3":
            if self.check_enum(roof, self.ROOF_TYPES[shape], "ShapeType"):
                roof.ShapeType = self.ROOF_TYPES[shape]
        else:
            self.predefined(roof, self.ROOF_TYPES[shape])
        self.contain(roof, storey)
        self.register(roof, storey)
        slabs = []
        if polygon is not None:
            if direction is None:
                direction = self.roof_direction(polygon, shape, ridge)
            faces = self.roof_outline_faces(polygon, shape, math.radians(pitch), overhang, direction)
        for i, (fall, corners, tier) in enumerate(_cs_roof_tiers(shape, length, width, overhang, ridge, inset) if polygon is None else faces):
            if polygon is not None:  # corners are the face's underside, (x, y, z) metres in the roof's placement
                solid = self.face_solid(corners, fall, math.radians(pitch), thickness)
            elif tier == 0:
                solid = self.roof_solid(fall, corners, length, width, math.radians(lower), thickness)
            else:  # an upper face rises at pitch from the break, where the lower faces end
                solid = self.roof_solid(fall, corners, length, width, math.radians(pitch), thickness, inset, inset * math.tan(math.radians(lower)))
            slab = self.root("IfcSlab", "%s %d" % (name, i + 1))
            slab.ObjectPlacement = self.placement(roof.ObjectPlacement, 0, 0, 0)
            slab.Representation = self.shape(solid)
            self.predefined(slab, "ROOF")
            slabs.append(slab)
        ifcopenshell.api.aggregate.assign_object(self.m, products=slabs, relating_object=roof)
        for slab in slabs:
            self.register(slab, storey, ref=False)
        for slab in slabs:  # the layers rise from the face's underside, the plane of the slab's profile
            self.give_type(slab, typ, "AXIS3", "POSITIVE", 0.0)
        for e in [roof] + slabs:
            self.mark_common(e, op)

    def roof_outline(self, pts, shape, extent):
        """The outline a roof follows (catalogue 1.34.0), a shapely polygon in metres relative to its bounding box's lower corner (the
        roof's placement) without corners on a straight line: for a flat or shed roof any simple outline, for a gable or hip roof a
        convex one; None for another, which then covers its bounding box. An outline that crosses itself is refused."""
        from shapely.geometry import Polygon
        if shape in ("gambrel", "mansard"):
            return None
        poly = Polygon([(x - extent[0], y - extent[1]) for x, y in pts])
        if not poly.is_valid or poly.area < 0.01:
            raise DataspatiumError("the roof's outline must be a polygon that does not cross itself, of at least 0.01 m²")
        poly = poly.simplify(0.0)
        if shape in ("gable", "hip") and poly.convex_hull.area - poly.area > 1e-6 * max(1.0, poly.area):
            return None
        return poly

    @staticmethod
    def roof_direction(poly, shape, ridge):
        """The direction in degrees a roof over an outline takes when none is given (catalogue 1.34.0): a gable's ridge along the
        outline's longest side (ridge x or y: along that axis), and a shed's fall toward negative y (ridge x: toward negative x), as
        over a rectangle; flat and hip roofs take none."""
        if shape == "shed":
            return 180.0 if ridge == "x" else 270.0
        if shape == "gable" and ridge in ("x", "y"):
            return 0.0 if ridge == "x" else 90.0
        ring = list(poly.exterior.coords)
        a, b = max(zip(ring, ring[1:]), key=lambda e: math.dist(e[0], e[1]))
        return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0

    def roof_outline_faces(self, poly, shape, pitch, overhang, direction):
        """The faces of a roof that follows an outline (roof_outline; catalogue 1.34.0), as (fall, corners, 0): fall the horizontal
        direction the face falls toward and corners its underside, (x, y, z) metres in the roof's placement, over the outline widened
        by the overhang (mitred). The eaves lie at the roof's base where the outline reaches farthest out, and every face rises inward
        at the pitch: a flat roof is the widened outline at 0; a shed roof one face falling toward `direction` (degrees); a gable roof
        over a convex outline two faces either side of a ridge along `direction` through the middle of the outline's width across it;
        a hip roof over a convex outline one face per side, each where its side is the nearest (the lowest of the planes rising from
        the sides, as the straight skeleton is over a convex outline)."""
        from shapely.geometry import Polygon
        from shapely.geometry.polygon import orient
        poly = orient(poly, 1.0)  # counter-clockwise: each side's inward normal on its left
        wide = poly.buffer(overhang, join_style=2, mitre_limit=5.0) if overhang > 0 else poly  # a sharp corner bevelled, as shapely does
        tan, faces = math.tan(pitch), []
        minx, miny, maxx, maxy = wide.bounds
        reach = 4.0 * (maxx - minx + maxy - miny) + 10.0

        def half(n, k):
            """The half-plane n . p <= k, as a polygon large enough to hold the roof."""
            t, cx, cy = (-n[1], n[0]), (minx + maxx) / 2.0, (miny + maxy) / 2.0  # n is a unit vector
            off = cx * n[0] + cy * n[1] - k
            c, r = (cx - off * n[0], cy - off * n[1]), reach + abs(off)  # the box's middle on the line, and far enough to hold the box
            return Polygon([(c[0] + t[0] * r, c[1] + t[1] * r), (c[0] - t[0] * r, c[1] - t[1] * r),
                            (c[0] - t[0] * r - n[0] * r, c[1] - t[1] * r - n[1] * r), (c[0] + t[0] * r - n[0] * r, c[1] + t[1] * r - n[1] * r)])

        def pieces(geom):
            """The polygons of a shapely geometry of some area."""
            parts = getattr(geom, "geoms", None)
            return [g for g in (parts if parts is not None else [geom]) if g.geom_type == "Polygon" and g.area > 1e-6]

        def face(region, fall, z):
            ring = [(round(x, 9) + 0.0, round(y, 9) + 0.0) for x, y in list(orient(region, 1.0).exterior.coords)[:-1]]
            faces.append((fall, [(x, y, z(x, y)) for x, y in ring], 0))

        ring = list(poly.exterior.coords)
        if shape == "flat":
            face(wide, (0.0, -1.0), lambda x, y: 0.0)
        elif shape == "shed":
            a = math.radians(direction)
            f = (round(math.cos(a), 12) + 0.0, round(math.sin(a), 12) + 0.0)
            low = max(x * f[0] + y * f[1] for x, y in ring)
            face(wide, f, lambda x, y: (low - x * f[0] - y * f[1]) * tan)
        elif shape == "gable":
            a = math.radians(direction)
            c = (round(-math.sin(a), 12) + 0.0, round(math.cos(a), 12) + 0.0)  # across the ridge
            across = [x * c[0] + y * c[1] for x, y in ring]
            lo, hi = min(across), max(across)
            mid = (lo + hi) / 2.0
            for g in pieces(wide.intersection(half(c, mid))):
                face(g, (-c[0], -c[1]), lambda x, y: (x * c[0] + y * c[1] - lo) * tan)
            for g in pieces(wide.intersection(half((-c[0], -c[1]), -mid))):
                face(g, c, lambda x, y: (hi - x * c[0] - y * c[1]) * tan)
        else:  # hip, over a convex outline
            sides = []
            for (ax, ay), (bx, by) in zip(ring, ring[1:]):
                d = math.hypot(bx - ax, by - ay)
                n = (-(by - ay) / d, (bx - ax) / d)  # inward, on the left of a counter-clockwise outline
                sides.append((n, n[0] * ax + n[1] * ay))
            for i, (n, k) in enumerate(sides):
                region = wide
                for j, (m, l) in enumerate(sides):
                    if j != i:  # nearer this side than that: n . p - k <= m . p - l
                        w = (n[0] - m[0], n[1] - m[1])
                        size = math.hypot(*w)
                        if size > 1e-12:
                            region = region.intersection(half((w[0] / size, w[1] / size), (k - l) / size))
                for g in pieces(region):
                    face(g, (-n[0], -n[1]), lambda x, y, n=n, k=k: (x * n[0] + y * n[1] - k) * tan)
        if not faces:
            raise DataspatiumError("the roof's outline gives no faces")
        return faces

    DORMER_SIDES = {"-x": (-1.0, 0.0), "+x": (1.0, 0.0), "-y": (0.0, -1.0), "+y": (0.0, 1.0)}

    def op_create_dormer(self, op):
        """A dormer on a face of a roof of create_roof's form (gable, hip or shed): an IfcRoof (GABLE_ROOF or SHED_ROOF) aggregated into
        the roof, as IFC 4.3 places a dormer ("other included roofs, such as dormers (represented by IfcRoof)"), which aggregates its
        own roof slabs (IfcSlab ROOF) and its front and cheek walls (IfcWall); each part is placed in the dormer's placement and the
        dormer in the roof's, which IFC asks of an aggregate. The parts are not contained in the storey, so the storey's walls stay those
        the plan tools read (wall_extent, the topology). An IfcOpeningElement voids the face's slab between the cheek walls, from the
        front wall back to where the dormer meets the roof, and with window_width a window fills an opening in the front wall
        (create_opening). side is the direction the face falls toward in the storey's plane (-x, +x, -y or +y); center is where the
        dormer's middle lies along the eaves, as a coordinate of the storey's plane (x for a face falling along y, else y; null: the
        middle of the roof); setback is metres in from the wall line (the edge of the roof's rectangle) to the front wall's outer face,
        width the dormer's outer width and height its front wall's height above the roof's surface there. A gable dormer's ridge runs
        into the roof at right angles to the eaves and its two faces fall sideways at pitch (default 35 degrees); a shed dormer's face
        falls toward the eaves at pitch (default 10), at least 2 degrees gentler than the roof's. The dormer's roof reaches overhang
        beyond its walls (default 0.2 m) and its faces end where they meet the roof's surface. The dormer must lie within its face:
        below the ridge and between the hips or the ends."""
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.feature
        host = self.entity(op.get("roof_id"))
        if not host.is_a("IfcRoof"):
            raise DataspatiumError("roof_id must name a roof (IfcRoof), not %s" % host.is_a())
        if self.dormer_of(host) is not None:
            raise DataspatiumError("roof #%d is itself a dormer; put the dormer on the main roof" % host.id())
        if self.roof_shape(host) not in ("gable", "hip", "shed"):
            raise DataspatiumError("a dormer goes on a gable, hip or shed roof of create_roof's form, not on roof #%d (%s)"
                                   % (host.id(), self.roof_shape(host) or "another form"))
        f = self.roof_frame(host)
        R = _cs_placement(host.ObjectPlacement)
        rel = _cs_compose(_cs_invert(f["S"]), R)
        if abs(rel[0][0] - 1.0) > 1e-6:
            raise DataspatiumError("roof #%d is turned in its storey; a dormer goes on a roof whose sides run along x and y" % host.id())
        side = str(op.get("side") or "").strip().lower()
        if side not in self.DORMER_SIDES:
            raise DataspatiumError("side must be -x, +x, -y or +y: the direction the roof's face falls toward")
        fall = self.DORMER_SIDES[side]
        slab = next((x["slab"] for x in f["faces"] if x["fall"] and x["fall"][0] * fall[0] + x["fall"][1] * fall[1] > 0.999), None)
        poly = next((c for fl, c in _cs_roof_faces(f["shape"], f["length"], f["width"], 0.0, f["ridge"]) if fl == fall), None)
        if slab is None or poly is None:
            raise DataspatiumError("roof #%d has no face that falls toward %s" % (host.id(), side))
        shape = str(op.get("shape") or "gable").strip().lower()
        if shape not in ("gable", "shed"):
            raise DataspatiumError("shape must be gable or shed")
        L, W, s_ = f["length"], f["width"], self.scale
        along_y = side in ("-y", "+y")
        span = L if along_y else W
        origin = rel[3][0] * s_ if along_y else rel[3][1] * s_
        c = (_cs_num(op, "center") - origin) if op.get("center") is not None else span / 2.0
        P = math.radians(f["pitch"])
        tanP, lift = math.tan(P), f["thickness"] / math.cos(P)
        pitch = _cs_num(op, "pitch", 35.0 if shape == "gable" else 10.0, unit="degrees")
        if shape == "gable" and not 5.0 <= pitch <= 75.0:
            raise DataspatiumError("a gable dormer's pitch must be 5 to 75 degrees")
        if shape == "shed" and not 0.0 < pitch <= f["pitch"] - 2.0:
            raise DataspatiumError("a shed dormer's pitch must be more than 0 and at least 2 degrees gentler than the roof's (%g degrees)" % round(f["pitch"], 3))
        q = math.radians(pitch)
        tanq = math.tan(q)
        width = _cs_num(op, "width", 1.8, positive=True)
        height = _cs_num(op, "height", 1.3, positive=True)
        setback = _cs_num(op, "setback", 0.5)
        overhang = _cs_num(op, "overhang", 0.2)
        thickness = _cs_num(op, "thickness", f["thickness"], positive=True)
        wall = _cs_num(op, "wall_thickness", 0.15, positive=True)
        if setback < 0 or overhang < 0:
            raise DataspatiumError("setback and overhang must be zero or more (metres)")
        if width < 2 * wall + 0.3:
            raise DataspatiumError("width must leave at least 0.3 m between the cheek walls (%g m thick)" % wall)
        hw = width / 2.0

        def ztop(v):  # the roof's surface above the eaves, v metres in from the wall line
            return v * tanP + lift
        zb, ze = ztop(setback), ztop(setback) + height
        if shape == "gable":
            zr = ze + hw * tanq
            back = (zr - lift) / tanP  # where the ridge meets the roof
            end = setback + height / tanP  # where the cheeks' tops meet it
        else:
            back = end = setback + height / (tanP - tanq)
        if end < setback + wall + 0.05:
            raise DataspatiumError("the dormer is too low for its walls: give a greater height")
        for u, v in ((c - hw, setback), (c + hw, setback), (c - hw, end), (c + hw, end), (c, back)):
            if not _cs_in_convex(poly, self.dormer_xy(side, L, W, u, v)):
                raise DataspatiumError("the dormer does not fit on the roof's face toward %s: keep it below the ridge and between the face's hips or ends; make it narrower or lower, or move center" % side)
        storey = self.container(host)
        name = op.get("name") or "Dormer"
        dormer = self.root("IfcRoof", name)
        dormer.ObjectPlacement = self.placement(host.ObjectPlacement, 0, 0, 0)
        kind = "GABLE_ROOF" if shape == "gable" else "SHED_ROOF"
        if self.m.schema == "IFC2X3":
            if self.check_enum(dormer, kind, "ShapeType"):
                dormer.ShapeType = kind
        else:
            self.predefined(dormer, kind)
        self.register(dormer, storey)
        ax, ay = (1.0, 0.0) if along_y else (0.0, 1.0)  # u's direction in the roof's plane
        xy = lambda u, v: self.dormer_xy(side, L, W, u, v)  # noqa: E731
        parts, o = [], overhang
        if shape == "gable":
            def vmeet(d):  # where the dormer's face, d in from the ridge, meets the roof's surface
                return (zr - d * tanq - lift) / tanP
            if vmeet(hw + o) <= setback - o + 0.01:
                raise DataspatiumError("the dormer's overhang reaches the roof's surface before its eaves: give a smaller overhang")
            faces = []
            for k in (-1.0, 1.0):
                pts = [(c, setback - o, zr), (c + k * (hw + o), setback - o, zr - (hw + o) * tanq),
                       (c + k * (hw + o), vmeet(hw + o), zr - (hw + o) * tanq), (c, vmeet(0.0), zr)]
                faces.append(((k * ax, k * ay), pts))
        else:
            def zs(v):
                return ze + (v - setback) * tanq
            pts = [(c - hw - o, setback - o, zs(setback - o)), (c + hw + o, setback - o, zs(setback - o)),
                   (c + hw + o, back, zs(back)), (c - hw - o, back, zs(back))]
            faces = [(fall, pts)]
        for i, (fl, pts) in enumerate(faces):
            corners = [xy(u, v) + (z,) for u, v, z in pts]
            s = self.root("IfcSlab", "%s %d" % (name, i + 1))
            s.ObjectPlacement = self.placement(dormer.ObjectPlacement, 0, 0, 0)
            s.Representation = self.shape(self.face_solid(corners, fl, q, thickness))
            self.predefined(s, "ROOF")
            parts.append(s)
        # The front wall: create_wall's form (a box on its axis, with the axis as 'Axis'), so create_opening can put a window in it;
        # a gable dormer's wall has the gable's triangle above it as a second solid.
        fx, fy = xy(c - hw, setback + wall / 2.0)
        front = self.root("IfcWall", "%s front wall" % name)
        front.ObjectPlacement = self.placement(dormer.ObjectPlacement, self.u(fx), self.u(fy), self.u(zb), ax, ay)
        front.Representation = self.box(self.u(width), self.u(wall), self.u(height), 0, -self.u(wall) / 2.0, 0)
        if shape == "gable":
            tri = [(0.0, -wall / 2.0, height), (hw, -wall / 2.0, height + hw * tanq), (width, -wall / 2.0, height)]
            body = front.Representation.Representations[0]
            body.Items = list(body.Items) + [self.plane_solid(tri, (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), wall)]
        line = self.m.createIfcPolyline([self.point(0, 0), self.point(self.u(width), 0)])
        front.Representation.Representations = list(front.Representation.Representations) + [self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve2D", [line])]
        self.predefined(front, "SOLIDWALL")
        parts.append(front)
        for k in (-1.0, 1.0):  # the cheek walls, from behind the front wall back to where they meet the roof, thick inward
            u = c + k * hw
            v0 = setback + wall
            top0 = ze if shape == "gable" else ze + wall * tanq
            top1 = ze if shape == "gable" else ze + (end - setback) * tanq
            pts = [xy(u, v0) + (ztop(v0),), xy(u, v0) + (top0,), xy(u, end) + (top1,)]
            n = (-k * ax, -k * ay, 0.0)
            cheek = self.root("IfcWall", "%s cheek wall %d" % (name, 1 if k < 0 else 2))
            cheek.ObjectPlacement = self.placement(dormer.ObjectPlacement, 0, 0, 0)
            cheek.Representation = self.shape(self.plane_solid(pts, n, _cs_cross((0.0, 0.0, 1.0), n), wall))
            self.predefined(cheek, "SOLIDWALL")
            parts.append(cheek)
        ifcopenshell.api.aggregate.assign_object(self.m, products=[dormer], relating_object=host)
        ifcopenshell.api.aggregate.assign_object(self.m, products=parts, relating_object=dormer)
        for e in parts:
            self.register(e, storey, ref=False)
        # The hole in the roof's face between the cheeks, from the front wall back to where the dormer meets the roof.
        (x0, y0), (x1, y1) = xy(c - hw + wall, setback), xy(c + hw - wall, end)
        bx0, by0, bx1, by1 = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
        z0 = setback * tanP - 0.1
        opening = self.root("IfcOpeningElement", "%s opening" % name)
        opening.ObjectPlacement = self.placement(slab.ObjectPlacement, 0, 0, 0)
        opening.Representation = self.box(self.u(bx1 - bx0), self.u(by1 - by0), self.u(ztop(end) + 0.1 - z0), self.u(bx0), self.u(by0), self.u(z0))
        self.predefined(opening, "OPENING")
        ifcopenshell.api.feature.add_feature(self.m, feature=opening, element=slab)
        self.register(opening, storey, ref=False)
        self.touch(slab)
        self.touch(host)
        for e in [dormer] + parts:
            self.mark_common(e, op)
        if op.get("window_width") is not None:
            ww = _cs_num(op, "window_width", positive=True)
            sill = _cs_num(op, "sill", 0.2)
            wh = _cs_num(op, "window_height", round(height - sill - 0.15, 3), positive=True)
            if ww > width - 2 * wall - 0.1 or sill < 0 or sill + wh > height:
                raise DataspatiumError("the window must fit in the front wall: at most %g m wide and sill + height at most %g m" % (round(width - 2 * wall - 0.1, 3), height))
            n0, mark = self.n_created, len(self.created)
            self.op_create_opening({"wall_id": front.id(), "fill": "window", "offset": (width - ww) / 2.0, "width": ww, "height": wh, "sill": sill, "name": "%s window" % name})
            for rec in self.created[mark:]:  # the window is a part of this step, which has one ref: the dormer's
                if rec.pop("ref", None) is not None:
                    self.refs = {k: v for k, v in self.refs.items() if not (k.startswith("new-") and int(k[4:]) > n0)}
                rec["storey"] = _ifc_text(getattr(storey, "Name", None)) if storey is not None else None
                e = self.m.by_id(rec["id"])
                if e.is_a("IfcWindow") and storey is not None:
                    self.contain(e, storey)
            self.n_created = n0

    def dormer_xy(self, side, length, width, u, v):
        """The point of a roof's rectangle (metres in the roof's placement) u along the eaves of its face toward side and v in from the
        wall line."""
        return {"-y": (u, v), "+y": (u, width - v), "-x": (v, u), "+x": (length - v, u)}[side]

    def dormer_of(self, e):
        """The dormer an element is, or is a part of: a roof aggregated into a roof (create_dormer); else None."""
        for _ in range(3):
            whole = next((r.RelatingObject for r in (getattr(e, "Decomposes", None) or ())), None)
            if whole is None:
                return None
            if e.is_a("IfcRoof") and whole.is_a("IfcRoof"):
                return e
            e = whole
        return None

    def dormers(self, roof):
        return [o for rel in (getattr(roof, "IsDecomposedBy", None) or ()) for o in (rel.RelatedObjects or ()) if o.is_a("IfcRoof")]

    def op_create_opening(self, op):
        import ifcopenshell.api.feature
        wall = self.entity(op.get("wall_id"))
        if not wall.is_a("IfcWall"):
            raise DataspatiumError("wall_id must name a wall, not %s" % wall.is_a())
        fill = op.get("fill")
        if fill not in (None, "", "door", "window"):
            raise DataspatiumError("fill must be door, window or null")
        recess = self.recess_depth(op, wall, fill)
        typed = self.fill_type(op, fill or None)  # a door or window type gives the fill, its size and its geometry
        if typed is not None:
            fill = typed["fill"]
        offset = _cs_num(op, "offset", 0.0)
        width = typed["width"] if typed else _cs_num(op, "width", 0.9, positive=True)
        height = typed["height"] if typed else _cs_num(op, "height", 2.1, positive=True)
        sill = _cs_num(op, "sill", 0.0)
        thickness = self.wall_thickness(wall)
        storey = self.container(wall)
        opening = self.root("IfcOpeningElement", op.get("name") or ("Recess" if recess else "Opening"))
        opening.ObjectPlacement = self.placement(wall.ObjectPlacement, self.u(offset), 0, self.u(sill))
        margin = self.u(0.02)
        if recess is None:
            opening.Representation = self.box(self.u(width), thickness + 2 * margin, self.u(height), 0, -thickness / 2.0 - margin, 0)
        else:  # from the face on its side into the wall, and out past that face as an opening through reaches past both
            depth, face, left = recess
            opening.Representation = self.box(self.u(width), depth + margin, self.u(height), 0, face - depth if left else face - margin, 0)
        if recess is not None and self.m.schema == "IFC2X3":
            opening.ObjectType = "Recess"  # IFC2X3 has no PredefinedType here; its documentation names the kind in ObjectType
        self.predefined(opening, "RECESS" if recess else "OPENING")
        ifcopenshell.api.feature.add_feature(self.m, feature=opening, element=wall)
        self.touch(wall)
        if not fill:
            self.register(opening, storey)
            return
        self.register(opening, storey, ref=False)
        e = self.root("IfcDoor" if fill == "door" else "IfcWindow", op.get("name") or ("Door" if fill == "door" else "Window"))
        if typed is None:
            e.ObjectPlacement = self.placement(opening.ObjectPlacement, 0, 0, 0)
            leaf = self.u(0.05)
            e.Representation = self.box(self.u(width), leaf, self.u(height), 0, -leaf / 2.0, 0)
        else:
            self.place_typed_fill(e, opening, wall, typed, thickness, op.get("side"))
        e.OverallHeight = self.u(height)
        e.OverallWidth = self.u(width)
        if typed is None:
            self.predefined(e, "DOOR" if fill == "door" else "WINDOW")
        ifcopenshell.api.feature.add_filling(self.m, opening=opening, element=e)
        if storey is not None:
            self.contain(e, storey)
        self.register(e, storey)
        if typed is not None:
            self.relate_type(e, typed["type"])
        # A door or window in a wall that already bounds spaces bounds the one whose edge it stands on, as create_spaces would have.
        mid = self.plan_point(e, self.u(width) / 2.0)
        for b in list(getattr(wall, "ProvidesBoundaries", None) or ()):
            outline = self.space_outline(b.RelatingSpace) if b.RelatingSpace.is_a("IfcSpace") else None
            if mid is not None and outline is not None and outline.boundary.distance(_topo_point(mid)) <= thickness * self.scale / 2.0 + 0.05:
                self.bound(b.RelatingSpace, e, b.InternalOrExternalBoundary == "EXTERNAL")

    def recess_depth(self, op, wall, fill):
        """create_opening's depth (1.31.0): None for an opening through the wall; for a recess, an IfcOpeningElement RECESS that deep
        into the wall from its left face (side right: its right face), (depth, the face's y in the wall's coordinates, left) in file
        units."""
        if op.get("depth") is None:
            return None
        if fill or op.get("type") not in (None, ""):
            raise DataspatiumError("a recess holds no door or window; leave fill and type null, or depth null for an opening through the wall")
        depth = _cs_num(op, "depth", positive=True)
        body = self.wall_box(wall)
        if body is None:
            raise DataspatiumError("wall #%d is not drawn as create_wall draws a wall, so its faces cannot be found for a recess" % wall.id())
        t = float(body.SweptArea.YDim)
        if self.u(depth) >= t - self.u(0.001):
            raise DataspatiumError("a recess %g m deep does not stop inside wall #%d, %g m thick; leave depth null for an opening through it" % (depth, wall.id(), t * self.scale))
        side = op.get("side") or "left"
        if side not in ("left", "right"):
            raise DataspatiumError("side is left or right, the face of the wall the recess is cut from")
        cy = float(body.SweptArea.Position.Location.Coordinates[1])
        return self.u(depth), cy + t / 2.0 if side == "left" else cy - t / 2.0, side == "left"

    @staticmethod
    def is_recess(opening):
        """Whether an opening is a recess: PredefinedType RECESS, or in IFC2X3, which has none, ObjectType Recess."""
        value = getattr(opening, "PredefinedType", None) if hasattr(opening, "PredefinedType") else getattr(opening, "ObjectType", None)
        return str(value or "").upper() == "RECESS"

    # -- openings and recesses in slabs and roofs (1.33.0, phase K5 of the course rebuild)
    SLAB_MARGIN = 0.02  # metres an opening through a slab reaches past its faces, as one through a wall does

    def op_create_slab_opening(self, op):
        """An opening or a recess in a slab, a roof's slab too: an IfcOpeningElement that voids it (IfcRelVoidsElement), placed in the
        slab, whose body is the outline given in the storey's plane (or the rectangle of at, width and length) projected straight down
        onto the plane of the slab's profile and extruded along that plane's normal (slab_plane, slab_hole_body): OPENING through the
        slab, or with depth RECESS (IFC2X3: ObjectType Recess) that deep into it from its top or, side bottom, its underside. The slab's
        net quantities lose it (qto_slab), and edit_element and mirror_elements keep it where it lies in the plan (refit_slab_holes)."""
        import ifcopenshell.api.feature
        from shapely.geometry import Polygon
        slab = self.entity(op.get("slab_id"))
        if slab.is_a("IfcRoof"):
            raise DataspatiumError("slab_id names roof #%d %r; name the roof slab (IfcSlab ROOF) the opening goes through, one of its parts"
                                   % (slab.id(), _ifc_text(slab.Name) or ""))
        if not slab.is_a("IfcSlab"):
            raise DataspatiumError("slab_id must name a slab (IfcSlab, a roof's slab too), not %s; an opening in a wall is create_opening's" % slab.is_a())
        f = self.slab_plane(slab)
        local = [self.plane_point(f, p) for p in self.slab_opening_plan(op)]
        hole, area = Polygon(local), self.scale * self.scale
        if not hole.is_valid or hole.area * area < 1e-6:
            raise DataspatiumError("the opening's outline crosses itself or encloses no area")
        if hole.intersection(f["outline"]).area * area < 1e-6:
            raise DataspatiumError("the opening lies outside slab #%d %r, as seen from above" % (slab.id(), _ifc_text(slab.Name) or ""))
        side = op.get("side")
        if op.get("depth") is None:
            if side not in (None, ""):
                raise DataspatiumError("side is the face a recess is cut from: give depth too, or leave side null for an opening through the slab")
            kind, depth = "through", None
        else:
            depth = _cs_num(op, "depth", positive=True)
            low, high = f["faces"]
            if self.u(depth) >= abs(high - low) - self.u(0.001):
                raise DataspatiumError("a recess %g m deep does not stop inside slab #%d, %g m thick; leave depth null for an opening through it"
                                       % (depth, slab.id(), round(abs(high - low) * self.scale, 6)))
            kind = side or "top"
            if kind not in ("top", "bottom"):
                raise DataspatiumError("side is top or bottom, the face of the slab the recess is cut from")
            depth = self.u(depth)
        recess = kind != "through"
        opening = self.root("IfcOpeningElement", op.get("name") or ("Recess" if recess else "Opening"))
        opening.ObjectPlacement = self.placement(slab.ObjectPlacement, 0, 0, 0)
        opening.Representation = self.shape(self.slab_hole_body(f, local, kind, depth))
        if recess and self.m.schema == "IFC2X3":
            opening.ObjectType = "Recess"  # IFC2X3 has no PredefinedType here; its documentation names the kind in ObjectType
        self.predefined(opening, "RECESS" if recess else "OPENING")
        ifcopenshell.api.feature.add_feature(self.m, feature=opening, element=slab)
        self.touch(slab)
        self.register(opening, f["storey"])

    def slab_opening_plan(self, op):
        """create_slab_opening's outline as (x, y) corners in metres in the storey's plane: outline, or the rectangle from at (its
        corner of the least x and y) width along x and length along y."""
        outline, at = op.get("outline"), op.get("at")
        if outline is not None and (at is not None or op.get("width") is not None or op.get("length") is not None):
            raise DataspatiumError("give outline, or at with width and length, not both")
        if outline is not None:
            if not isinstance(outline, (list, tuple)) or len(outline) < 3:
                raise DataspatiumError("outline must be at least three [x, y] points")
            pts = [_cs_xy(p, "outline") for p in outline]
            while len(pts) > 1 and pts[-1] == pts[0]:
                pts.pop()
            if len(set(pts)) < 3:
                raise DataspatiumError("an outline needs at least three different corners")
            if len(pts) > self.MAX_OUTLINE:
                raise DataspatiumError("an outline has at most %d corners" % self.MAX_OUTLINE)
            return pts
        if at is None:
            raise DataspatiumError("give outline, or at with width and length")
        x, y = _cs_xy(at, "at")
        w, length = _cs_num(op, "width", positive=True), _cs_num(op, "length", positive=True)
        return [(x, y), (x + w, y), (x + w, y + length), (x, y + length)]

    def slab_plane(self, slab, refuse=True):
        """A slab's body as an opening in it reads it: one IfcExtrudedAreaSolid (under Boolean results, their first operand) of a profile
        with straight edges whose plane does not stand on edge, in a storey (the roof's, for a roof's slab): {"plane": the matrix of
        the profile's plane in the slab's coordinates, "world": its absolute matrix, "faces": (underside, top), their offsets along the
        plane's normal, "outline": the profile (shapely) in the plane, all in file units, "storey", "S": the storey's absolute matrix,
        "sweep": the extrusion (x, y, z) in the plane's coordinates, so that the face at offset z is the profile moved by x and y}.
        A slab of another form is refused, or with refuse false gives None."""
        from shapely.geometry import Polygon
        rep = getattr(slab, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        item = items[0] if len(items) == 1 else None
        while item is not None and item.is_a("IfcBooleanResult"):
            item = item.FirstOperand
        storey, e = self.container(slab), slab
        for _ in range(4):
            if storey is not None:
                break
            e = next((r.RelatingObject for r in (getattr(e, "Decomposes", None) or ()) if r.is_a("IfcRelAggregates")), None)
            if e is None:
                break
            storey = self.container(e)
        P = _cs_placement(getattr(slab, "ObjectPlacement", None))
        S = _cs_placement(storey.ObjectPlacement) if storey is not None else None
        why, pts, d = None, [], None
        if item is None or not item.is_a("IfcExtrudedAreaSolid"):
            why = "its body is not one extruded profile"
        else:
            pts = _cs_profile_points(item.SweptArea)
            d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
        if why is None and (P is None or S is None):
            why = "it is in no storey, or its placement cannot be read"
        elif why is None and len(pts) < 3:
            why = "its profile is not drawn with straight edges"
        elif why is None and (d is None or abs(d[2]) < 1e-6):
            why = "its body is not extruded out of its profile's plane"
        W = _cs_compose(P, _cs_axes(item.Position)) if why is None else None
        if why is None and abs(W[2][2]) < 0.05:
            why = "its faces stand on edge"
        if why is not None:
            if not refuse:
                return None
            raise DataspatiumError("slab #%d %r cannot take an opening: %s" % (slab.id(), _ifc_text(slab.Name) or "", why))
        outline = Polygon(pts)
        if not outline.is_valid:
            outline = outline.buffer(0)
        t = float(item.Depth) * d[2]
        faces = (0.0, t) if t * W[2][2] > 0 else (t, 0.0)
        return {"plane": _cs_axes(item.Position), "world": W, "faces": faces, "outline": outline, "storey": storey, "S": S,
                "sweep": (float(item.Depth) * d[0], float(item.Depth) * d[1], t)}

    def plane_point(self, f, p):
        """A point (x, y) of the storey's plane in metres, projected straight down onto the plane of a slab's profile (slab_plane):
        (x, y) in that plane's coordinates, in file units."""
        q = _cs_at(f["S"], (self.u(p[0]), self.u(p[1]), 0.0))
        W = f["world"]
        n, o = W[2], W[3]
        q[2] += _cs_dot([o[i] - q[i] for i in range(3)], n) / n[2]
        local = _cs_at(_cs_invert(W), q)
        return round(local[0], 9), round(local[1], 9)

    def slab_hole_body(self, f, local, kind, depth):
        """The body of an opening in a slab (slab_plane f), in the slab's coordinates: the outline local ((x, y) in the profile's plane,
        file units) extruded along the plane's normal through the slab and SLAB_MARGIN past both faces (kind through), or depth (file
        units) into it from its top or bottom face and SLAB_MARGIN out past that face."""
        low, high = f["faces"]
        up = 1.0 if high >= low else -1.0
        m = self.u(self.SLAB_MARGIN)
        if kind == "through":
            a, b = low - up * m, high + up * m
        elif kind == "top":
            a, b = high - up * depth, high + up * m
        else:
            a, b = low - up * m, low + up * depth
        w0, w1 = min(a, b), max(a, b)
        P = f["plane"]
        position = self.m.createIfcAxis2Placement3D(self.point(*[round(c, 9) for c in _cs_at(P, (0.0, 0.0, w0))]),
                                                    self.direction(*[round(c, 12) for c in P[2]]), self.direction(*[round(c, 12) for c in P[0]]))
        profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed(local))
        return self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), round(w1 - w0, 9))

    def slab_holes(self, slab):
        """The openings of create_slab_opening's form in a slab, as refit_slab_holes keeps them: [{"opening", "plan": its outline in the
        storey's plane in metres, "kind": through, top or bottom, "depth": a recess's, file units}], the profile read in the slab's
        plane (slab_hole); an opening of another form is left out."""
        f = self.slab_plane(slab, refuse=False)
        out = []
        for rel in (getattr(slab, "HasOpenings", None) or ()) if f is not None else ():
            o = rel.RelatedOpeningElement
            got = self.slab_hole(o, slab, f)
            if got is None:
                continue
            poly, w0, w1 = got
            up = 1.0 if f["faces"][1] >= f["faces"][0] else -1.0  # heights along the normal, from the underside up
            low, high = up * f["faces"][0], up * f["faces"][1]
            h0, h1, tol = min(up * w0, up * w1), max(up * w0, up * w1), self.u(0.001)
            if h0 <= low + tol and h1 >= high - tol:
                kind, depth = "through", None
            elif h1 >= high - tol:
                kind, depth = "top", high - h0
            else:
                kind, depth = "bottom", h1 - low
            W, s = f["world"], self.scale
            plan = []
            for x, y in list(poly.exterior.coords)[:-1]:
                q = _cs_at(_cs_invert(f["S"]), _cs_at(W, (x, y, 0.0)))
                plan.append((round(q[0] * s, 9), round(q[1] * s, 9)))
            out.append({"opening": o, "plan": plan, "kind": kind, "depth": depth})
        return out

    def slab_hole(self, opening, slab, f):
        """(outline, w0, w1) of an opening in a slab (slab_plane f) whose body is one profile with straight edges extruded at right
        angles to the slab's profile plane: the outline (shapely, in the plane's coordinates) and the stretch along the plane's normal
        it fills, in file units; None for another form."""
        from shapely.geometry import Polygon
        rep = getattr(opening, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        Po, Ps = _cs_placement(getattr(opening, "ObjectPlacement", None)), _cs_placement(getattr(slab, "ObjectPlacement", None))
        if len(items) != 1 or not items[0].is_a("IfcExtrudedAreaSolid") or Po is None or Ps is None:
            return None
        item = items[0]
        X = _cs_compose(_cs_invert(f["world"]), _cs_compose(Po, _cs_axes(item.Position)))
        d = _cs_unit(_cs_turn(X, [float(c) for c in item.ExtrudedDirection.DirectionRatios]))
        if d is None or abs(abs(X[2][2]) - 1.0) > 1e-6 or abs(abs(d[2]) - 1.0) > 1e-6:
            return None
        pts = [_cs_at(X, (x, y, 0.0)) for x, y in _cs_profile_points(item.SweptArea)]
        if len(pts) < 3:
            return None
        poly = Polygon([(p[0], p[1]) for p in pts])
        if not poly.is_valid or poly.area <= 0:
            return None
        z0 = X[3][2]
        z1 = z0 + float(item.Depth) * d[2]
        return poly, min(z0, z1), max(z0, z1)

    def refit_slab_holes(self, slab, holes):
        """Draw the openings of slab_holes anew in a slab that edit_element or mirror_elements changed, where their outlines lie in the
        storey's plan, through it or as deep from the same face as before; a note for those it cannot."""
        f = self.slab_plane(slab, refuse=False) if holes else None
        for h in holes:
            o = h["opening"]
            if f is None:
                self.note_once("opening %s keeps its body: slab %s is no longer of a form the app reads" % (self.element_label(o), self.element_label(slab)))
                continue
            old = o.Representation
            o.Representation = self.shape(self.slab_hole_body(f, [self.plane_point(f, p) for p in h["plan"]], h["kind"], h["depth"]))
            self.drop(old)
            self.touch(o)

    # -- spaces and their boundaries
    # First-level boundaries (IFC4: IfcRelSpaceBoundary1stLevel; IFC2X3, which has no such class: IfcRelSpaceBoundary named '1stLevel',
    # the implementer agreement's name): one per planar face where a wall, a slab, a door, a window or an opening bounds the space.
    # A face is an IfcConnectionSurfaceGeometry with an IfcCurveBoundedPlane in the space's object coordinates (the form IFC gives for a
    # planar boundary in all three schemas, which IfcOpenShell's kernel builds; IfcFaceBasedSurfaceModel is deprecated in IFC4 and
    # IFC4.3, rule IFC102): an IfcPlane whose Axis points away from the space, and closed 2D IfcPolylines in its (u, v), the outer one
    # counter-clockwise about the Axis and the inner ones clockwise. As IFC4 defines the first level, a door's, a window's or an
    # opening's face overlaps its wall's, which is not cut, and names it as ParentBoundary (IFC4 and later).
    BOUND_CLASSES = ("IfcWall", "IfcSlab", "IfcDoor", "IfcWindow", "IfcOpeningElement", "IfcVirtualElement")
    BOUND_EPS = 1e-5  # metres: how near a wall's face a stretch of the outline inside the walls must lie to be that face
    BOUND_MIN = 0.01  # metres: the narrowest face written
    BOUND_TOUCH = 0.05  # metres: how far a wall may stand from a space, or a slab from its floor or top, and still bound it

    def bound(self, space, element, external, face=None, virtual=False, parent=None, reuse=None):
        """A first-level space boundary of a space against an element: PHYSICAL (VIRTUAL for an opening without a door or window),
        INTERNAL or EXTERNAL by `external` (True, False, or None for the value of the boundary reused, else NOTDEFINED), with the face
        (face_geometry) as its ConnectionGeometry when given, and in IFC4 and later the boundary it lies in as ParentBoundary. `reuse` is
        an earlier boundary of the pair, which keeps its GlobalId (an IfcRelSpaceBoundary of IFC4 becomes IfcRelSpaceBoundary1stLevel)."""
        import ifcopenshell.guid
        import ifcopenshell.util.element
        first = self.m.schema != "IFC2X3"
        cls = "IfcRelSpaceBoundary1stLevel" if first else "IfcRelSpaceBoundary"
        side = "EXTERNAL" if external is True else "INTERNAL" if external is False else (reuse.InternalOrExternalBoundary if reuse is not None else None) or "NOTDEFINED"
        guid = None
        if reuse is not None and reuse.is_a() != cls:
            guid = reuse.GlobalId
            self.unbound(reuse)
            reuse = None
        rel = reuse if reuse is not None else self.m.create_entity(cls, GlobalId=guid or ifcopenshell.guid.new())
        # A face as it was keeps its geometry, so that a version that bounds a space anew changes only what moved (two versions made
        # on the same base then merge without a conflict on every boundary of the space).
        plan = self.face_plan(space, face) if face is not None else None
        old = rel.ConnectionGeometry
        kept = old is not None and plan is not None and self.same_face(old, plan)
        if old is not None and not kept:
            rel.ConnectionGeometry = None
            ifcopenshell.util.element.remove_deep2(self.m, old)
        rel.RelatingSpace = space
        rel.RelatedBuildingElement = element
        rel.PhysicalOrVirtualBoundary = "VIRTUAL" if virtual else "PHYSICAL"
        rel.InternalOrExternalBoundary = side
        if not kept:
            rel.ConnectionGeometry = self.face_geometry(space, face, plan) if face is not None else None
        if first:
            rel.ParentBoundary = parent
        else:
            rel.Name = "1stLevel"
        if self.owner is not None and rel.OwnerHistory is None:
            rel.OwnerHistory = self.owner
        return rel

    def face_plan(self, space, face):
        """A face's geometry before it is written (face_geometry): its plane's origin, normal and u direction in the space's object
        coordinates and file units, rounded as written, and its outer ring and holes as the corners of their closed polylines in the
        plane's (u, v), the outer ring counter-clockwise about the normal and the holes clockwise."""
        from shapely.geometry import Polygon
        from shapely.geometry.polygon import orient
        back = _cs_invert(_cs_placement(space.ObjectPlacement))
        s = self.scale

        def local(p):
            return _cs_at(back, [float(c) / s for c in p])
        o = local(face["o"])
        x = _cs_unit(_cs_turn(back, face["x"]))
        z = _cs_unit(_cs_turn(back, face["z"]))
        y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]]

        def uv(p):
            q = [a - b for a, b in zip(local(p), o)]
            return round(_cs_dot(q, x), 6) + 0.0, round(_cs_dot(q, y), 6) + 0.0
        rings = [[uv(p) for p in ring] for ring in face["rings"]]
        poly = orient(Polygon(rings[0], rings[1:]), sign=1.0)  # the outer ring counter-clockwise about the normal, the holes clockwise

        def corners(ring):
            pts = []
            for c in list(ring.coords)[:-1]:
                if not pts or pts[-1] != c:
                    pts.append(c)
            while len(pts) > 1 and pts[-1] == pts[0]:
                pts.pop()
            return pts
        return {"o": [round(c, 9) + 0.0 for c in o], "z": [round(c, 12) + 0.0 for c in z], "x": [round(c, 12) + 0.0 for c in x],
                "outer": corners(poly.exterior), "holes": [corners(r) for r in poly.interiors]}

    def same_face(self, geometry, plan):
        """Whether an IfcConnectionSurfaceGeometry written by face_geometry is the face planned (face_plan): the same plane and the
        same rings, corner by corner."""
        surface = getattr(geometry, "SurfaceOnRelatingElement", None)
        if surface is None or not surface.is_a("IfcCurveBoundedPlane") or getattr(geometry, "SurfaceOnRelatedElement", None) is not None:
            return False
        position = getattr(surface.BasisSurface, "Position", None)
        if position is None or position.Axis is None or position.RefDirection is None:
            return False

        def near(a, b):
            return a is not None and len(a) == len(b) and all(abs(float(p) - float(q)) <= 1e-9 for p, q in zip(a, b))

        def ring(curve):
            if curve is None or not curve.is_a("IfcPolyline"):
                return None
            pts = [tuple(p.Coordinates) for p in curve.Points]
            return pts[:-1] if len(pts) > 1 and pts[-1] == pts[0] else pts

        def rings_near(a, b):
            return a is not None and len(a) == len(b) and all(near(p, q) for p, q in zip(a, b))
        holes = list(surface.InnerBoundaries or ())
        return (near(position.Location.Coordinates, plan["o"]) and near(position.Axis.DirectionRatios, plan["z"])
                and near(position.RefDirection.DirectionRatios, plan["x"]) and rings_near(ring(surface.OuterBoundary), plan["outer"])
                and len(holes) == len(plan["holes"]) and all(rings_near(ring(c), h) for c, h in zip(holes, plan["holes"])))

    def face_geometry(self, space, face, plan=None):
        """The IfcConnectionSurfaceGeometry of a face in the space's object coordinates, in file units. face: "o" (the plane's origin),
        "x" (its u direction) and "z" (its normal, away from the space) in the world in metres, and "rings": the outer ring and the
        holes as 3D points in the world in metres, on the plane; plan, when given, is the face's face_plan."""
        plan = plan or self.face_plan(space, face)
        position = self.m.createIfcAxis2Placement3D(self.point(*plan["o"]), self.direction(*plan["z"]), self.direction(*plan["x"]))
        surface = self.m.createIfcCurveBoundedPlane(self.m.createIfcPlane(position), self.closed(plan["outer"]), [self.closed(r) for r in plan["holes"]])
        return self.m.createIfcConnectionSurfaceGeometry(surface, None)

    def maintained(self, rel):
        """Whether the app writes a boundary anew: a first-level one (not IfcRelSpaceBoundary2ndLevel, not named '2ndLevel') against a
        wall, slab, door, window or opening. Another program's second-level boundaries, and boundaries to other elements, stay."""
        if rel.is_a("IfcRelSpaceBoundary2ndLevel") or str(rel.Name or "").strip().lower() == "2ndlevel":
            return False
        e = rel.RelatedBuildingElement
        return e is not None and any(e.is_a(c) for c in self.BOUND_CLASSES)

    def prism_of(self, product):
        """(outline, bottom, top) of a product whose body is one extrusion straight up of a polygonal profile (a Boolean result by its
        first operand): the outline a shapely polygon in the world's plan with the profile's voids as holes, the heights in the world,
        all in metres; None for another body."""
        from shapely.geometry import Polygon
        m = _cs_placement(getattr(product, "ObjectPlacement", None))
        rep = getattr(product, "Representation", None)
        if m is None or rep is None:
            return None
        items = [i for r in (rep.Representations or ()) if (r.RepresentationIdentifier or "Body") == "Body" for i in (r.Items or ())]
        while len(items) == 1 and items[0].is_a("IfcBooleanResult"):
            items = [items[0].FirstOperand]
        if len(items) != 1 or not items[0].is_a("IfcExtrudedAreaSolid"):
            return None
        item = items[0]
        p = _cs_compose(m, _cs_axes(item.Position))
        d = _cs_unit(_cs_turn(p, [float(c) for c in item.ExtrudedDirection.DirectionRatios]))
        if d is None or abs(d[2]) < 0.9999 or abs(p[2][2]) < 0.9999:
            return None
        profile = item.SweptArea
        rings = [_cs_profile_points(profile)]
        for c in (getattr(profile, "InnerCurves", None) or ()):
            pts = ([[float(v) for v in q.Coordinates][:2] for q in c.Points] if c.is_a("IfcPolyline")
                   else [[float(v) for v in q][:2] for q in c.Points.CoordList] if c.is_a("IfcIndexedPolyCurve") else [])
            if len(pts) >= 3:
                rings.append(pts)
        if len(rings[0]) < 3:
            return None
        s = self.scale
        world = [[(q[0] * s, q[1] * s) for q in (_cs_at(p, (x, y, 0.0)) for x, y in ring)] for ring in rings]
        poly = Polygon(world[0], world[1:])
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty or poly.geom_type != "Polygon":
            return None
        z0 = p[3][2] * s
        z1 = z0 + float(item.Depth) * d[2] * s
        return poly, min(z0, z1), max(z0, z1)

    def world_points(self, e):
        """The corners of an element's body in the world, in metres (_cs_item_points); [] when the app cannot read them."""
        m = _cs_placement(getattr(e, "ObjectPlacement", None))
        rep = getattr(e, "Representation", None)
        if m is None or rep is None:
            return []
        s = self.scale
        return [[c * s for c in _cs_at(m, p)] for r in (rep.Representations or ()) if (r.RepresentationIdentifier or "Body") == "Body"
                for item in (r.Items or ()) for p in _cs_item_points(item)]

    def host_of(self, e):
        """The element whose opening a door, window or opening is in; None for another element."""
        opening = e
        if not e.is_a("IfcOpeningElement"):
            fills = list(getattr(e, "FillsVoids", None) or ())
            opening = fills[0].RelatingOpeningElement if fills else None
        voids = list(getattr(opening, "VoidsElements", None) or ()) if opening is not None else []
        return voids[0].RelatingBuildingElement if voids else None

    def space_storey(self, space):
        """The storey a space is aggregated in, through spaces it is part of; None when it is in none."""
        e = space
        for _ in range(8):
            rel = next(iter(getattr(e, "Decomposes", None) or ()), None)
            if rel is None:
                return None
            e = rel.RelatingObject
            if e.is_a("IfcBuildingStorey"):
                return e
        return None

    def bound_context(self, external=None):
        """The readings the boundaries of one step share: walls per storey, slabs, spaces' bodies and, per storey, the walls the
        topology finds external and those it finds in rooms (external: {storey id: (external ids, room wall ids)}, given by
        create_spaces, which has the topology)."""
        return {"walls": {}, "slabs": None, "solids": {}, "sides": dict(external or {}), "settings": [None]}

    def ctx_walls(self, ctx, storey):
        """The walls of a storey as the boundaries read them, as the topology does: [{"e", "segs": [(a, b)], "w", "band", "z"}], the
        straight pieces of the centreline, the thickness and the footprint in the world's plan and the body's bottom and top (None
        when unread), in metres."""
        if storey.id() in ctx["walls"]:
            return ctx["walls"][storey.id()]
        from shapely.geometry import LineString
        from shapely.ops import unary_union
        out = []
        for w in _storey_bounds(storey, self.scale):  # a room separation line too (1.33.0), of no thickness
            try:
                line = _topo_axis(w, self.scale)
                width = (0.0 if w.is_a("IfcVirtualElement") else _topo_thickness(w, self.scale)) if line else None
            except Exception:
                line = None
            if not line:
                try:
                    if ctx["settings"][0] is None:
                        ctx["settings"][0] = _topo_settings()
                    line, width = _topo_footprint(w, ctx["settings"][0])
                except Exception:
                    line = None
            segs = [(tuple(a), tuple(b)) for a, b in zip(line or (), (line or ())[1:]) if math.dist(a, b) > 1e-6]
            if not segs:
                continue
            width = float(0.2 if width is None else width)
            zs = [p[2] for p in self.world_points(w)]
            out.append({"e": w, "segs": segs, "w": width, "band": unary_union([LineString([a, b]).buffer(width / 2.0, cap_style="flat") if width > 0 else LineString([a, b]) for a, b in segs]),
                        "z": (min(zs), max(zs)) if zs else None})
        ctx["walls"][storey.id()] = out
        return out

    def ctx_slabs(self, ctx):
        """The model's slabs that lie flat as the boundaries read them: [{"e", "foot", "z0", "z1"}] in metres (prism_of)."""
        if ctx["slabs"] is None:
            ctx["slabs"] = []
            for e in self.m.by_type("IfcSlab"):
                got = self.prism_of(e)
                if got is not None:
                    ctx["slabs"].append({"e": e, "foot": got[0], "z0": got[1], "z1": got[2]})
        return ctx["slabs"]

    def ctx_solid(self, ctx, space):
        if space.id() not in ctx["solids"]:
            ctx["solids"][space.id()] = self.prism_of(space)
        return ctx["solids"][space.id()]

    def ctx_sides(self, ctx, storey):
        """(external wall ids, wall ids in rooms) of a storey's topology; None when it finds no room there or cannot be computed."""
        if storey.id() not in ctx["sides"]:
            try:
                rec = next((r for r in _ifc_topology(self.m, storeys={_ifc_text(storey.Name)}, shapes=True) if r["_storey"].id() == storey.id()), None)
            except Exception:
                rec = None
            ctx["sides"][storey.id()] = ({x["wall"] for x in rec["external"]}, {w for room in rec["rooms"] for w in room["walls"]}) if rec and rec["rooms"] else None
        return ctx["sides"][storey.id()]

    def slab_external(self, slab, storey, floor):
        """Whether a slab is external to the spaces above it (floor) or below it: the slab's IsExternal when it has one; else true for a
        roof slab and a base slab, and for a floor on the lowest storey and a ceiling over the highest."""
        import ifcopenshell.util.element as el
        try:
            value = el.get_pset(slab, "Pset_SlabCommon", "IsExternal")
        except Exception:
            value = None
        if isinstance(value, bool):
            return value
        try:
            kind = str(el.get_predefined_type(slab) or "")
        except Exception:
            kind = str(getattr(slab, "PredefinedType", None) or "")
        if kind == "ROOF" or (floor and kind == "BASESLAB"):
            return True
        levels = [_topo_elevation(s, self.scale) for s in self.storeys_beside(storey)]
        z = _topo_elevation(storey, self.scale)
        return z <= min(levels) + 1e-6 if floor else z >= max(levels) - 1e-6

    def wall_openings(self, wall):
        """[(element, opening, virtual)]: the doors and windows in a wall's openings by their opening, and in IFC4 and later an opening
        without one as a virtual boundary of the IfcOpeningElement (IFC2X3's rule WR1 takes no element for a virtual boundary);
        recesses are left out."""
        out = []
        for v in (getattr(wall, "HasOpenings", None) or ()):
            o = v.RelatedOpeningElement
            if self.is_recess(o):
                continue
            fills = [f.RelatedBuildingElement for f in (getattr(o, "HasFillings", None) or ()) if f.RelatedBuildingElement.is_a("IfcDoor") or f.RelatedBuildingElement.is_a("IfcWindow")]
            if fills:
                out += [(f, o, False) for f in fills]
            elif self.m.schema != "IFC2X3":
                out.append((o, o, True))
        return out

    def space_faces(self, space, ctx):
        """The faces that bound a space, or None when its body is not an extrusion straight up of a polygon (prism_of) or it is in no
        storey: (faces, read), read the ids of the elements the app read for it (the walls of its storey with their doors, windows and
        openings, and the flat slabs), whose earlier boundaries the faces replace.

        Inside the walls the space's outline is less the walls' footprints; a wall bounds the space along each straight piece of its
        centreline where that outline runs along the piece's face (half the thickness to either side), from the floor's top (the slab
        below, else the space's bottom) to the ceiling's underside (the slab above, else the space's top), within the wall's own height.
        A door, window or opening in such a face bounds it where its opening's body lies, in the same plane. A slab lying flat whose
        thickness reaches the space's bottom (top), within BOUND_TOUCH, bounds it with its top (underside) inside the walls."""
        from shapely.geometry import LineString, Point
        from shapely.ops import unary_union
        solid = self.ctx_solid(ctx, space)
        storey = self.space_storey(space)
        if solid is None or storey is None:
            return None
        P, z0, z1 = solid
        walls = self.ctx_walls(ctx, storey)
        near = [w for w in walls if w["band"].distance(P) <= self.BOUND_TOUCH]
        bands = [w["band"] for w in near if w["w"] > 0]
        inside = P.difference(unary_union(bands)) if bands else P
        touch, eps, least = self.BOUND_TOUCH, self.BOUND_EPS, self.BOUND_MIN
        slabs = [x for x in self.ctx_slabs(ctx) if x["foot"].intersects(inside)]
        floors = [x for x in slabs if x["z0"] - touch <= z0 <= x["z1"] + touch]
        ceilings = [x for x in slabs if x not in floors and x["z0"] - touch <= z1 <= x["z1"] + touch]
        bottom = max([z0] + [x["z1"] for x in floors])
        top = min([z1] + [x["z0"] for x in ceilings])
        if top - bottom < least:
            bottom, top = z0, z1
        sides = self.ctx_sides(ctx, storey)
        read = {w["e"].id() for w in walls} | {x["e"].id() for x in self.ctx_slabs(ctx)} | {e.id() for w in walls for e, _, _ in self.wall_openings(w["e"])}
        edge = inside.boundary
        faces = []
        for w in near:
            if sides is None:
                external = None
            else:
                external = True if w["e"].id() in sides[0] else False if w["e"].id() in sides[1] else None
            holes = self.wall_openings(w["e"])
            lo, hi = (max(bottom, w["z"][0]), min(top, w["z"][1])) if w["z"] else (bottom, top)
            if hi - lo < least:
                continue
            for a, b in w["segs"]:
                length = math.dist(a, b)
                d = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
                n = (-d[1], d[0])
                for sign in (1.0, -1.0):
                    if w["w"] <= 0 and not P.covers(Point(a[0] + d[0] * length / 2.0 + n[0] * sign * touch, a[1] + d[1] * length / 2.0 + n[1] * sign * touch)):
                        continue  # a line of no thickness bounds the space on its side only
                    fa = (a[0] + n[0] * sign * w["w"] / 2.0, a[1] + n[1] * sign * w["w"] / 2.0)
                    fb = (fa[0] + d[0] * length, fa[1] + d[1] * length)
                    hit = edge.intersection(LineString([fa, fb]).buffer(eps, cap_style="flat"))
                    spans = []
                    for g in getattr(hit, "geoms", [hit]):
                        ts = [(c[0] - fa[0]) * d[0] + (c[1] - fa[1]) * d[1] for c in getattr(g, "coords", ())]
                        if ts:
                            spans.append([max(0.0, min(ts)), min(length, max(ts))])
                    merged = []
                    for span in sorted(spans):
                        if merged and span[0] <= merged[-1][1] + 2 * eps:
                            merged[-1][1] = max(merged[-1][1], span[1])
                        else:
                            merged.append(span)

                    def at(t, zz):
                        return (fa[0] + d[0] * t, fa[1] + d[1] * t, zz)

                    def rect(t0, t1, g0, g1):
                        start = t0 if sign > 0 else t1  # u runs along the face as seen from the space, so that the normal points away
                        return {"o": at(start, g0), "x": (sign * d[0], sign * d[1], 0.0), "z": (-sign * n[0], -sign * n[1], 0.0),
                                "rings": [[at(t0, g0), at(t1, g0), at(t1, g1), at(t0, g1)]], "area": (t1 - t0) * (g1 - g0)}
                    for s0, s1 in merged:
                        if s1 - s0 < least:
                            continue
                        faces.append(dict(rect(s0, s1, lo, hi), e=w["e"], external=external, virtual=w["e"].is_a("IfcVirtualElement")))
                        parent = len(faces) - 1
                        for e, opening, virtual in holes:
                            pts = self.world_points(opening) or self.world_points(e)
                            if not pts:
                                continue
                            ts = [(p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1] for p in pts]
                            off = sum((p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1] for p in pts) / len(pts)
                            if abs(off) > w["w"] / 2.0 + touch:
                                continue  # in another straight piece of the wall
                            q0, q1 = max(min(ts), s0), min(max(ts), s1)
                            g0, g1 = max(min(p[2] for p in pts), lo), min(max(p[2] for p in pts), hi)
                            if q1 - q0 >= least and g1 - g0 >= least:
                                faces.append(dict(rect(q0, q1, g0, g1), e=e, external=external, virtual=virtual, parent=parent))
        for floor, group in ((True, floors), (False, ceilings)):
            for x in group:
                part = inside.intersection(x["foot"])
                z = x["z1"] if floor else x["z0"]
                for poly in getattr(part, "geoms", [part]):
                    if poly.geom_type != "Polygon" or poly.area < least * least:
                        continue
                    minx, miny, _, maxy = poly.bounds
                    rings = [[(c[0], c[1], z) for c in ring.coords[:-1]] for ring in [poly.exterior] + list(poly.interiors)]
                    faces.append({"o": (minx, maxy if floor else miny, z), "x": (1.0, 0.0, 0.0), "z": (0.0, 0.0, -1.0 if floor else 1.0), "rings": rings,
                                  "area": poly.area, "e": x["e"], "external": self.slab_external(x["e"], storey, floor)})
        return faces, read

    def bound_space(self, space, ctx):
        """Write a space's first-level boundaries from its faces (space_faces): an earlier boundary of the space to an element the app
        read is reused for that element's faces in order, so that it keeps its GlobalId, and one left over is removed; boundaries to
        other elements stay. False, with nothing changed, when the faces cannot be read."""
        got = self.space_faces(space, ctx)
        if got is None:
            return False
        faces, read = got
        old = {}
        for rel in list(getattr(space, "BoundedBy", None) or ()):
            e = rel.RelatedBuildingElement
            if e is not None and e.id() in read and self.maintained(rel):
                old.setdefault(e.id(), []).append(rel)
        rels = []
        for f in faces:
            reuse = old.get(f["e"].id())
            parent = rels[f["parent"]] if f.get("parent") is not None else None
            rels.append(self.bound(space, f["e"], f["external"], f, f.get("virtual", False), parent, reuse.pop(0) if reuse else None))
        for rest in old.values():
            for rel in rest:
                self.unbound(rel)
        return True

    def space_boundaries(self):
        """At the end of apply, after the joins: the boundaries (bound_space) of the spaces that what the change set created or changed
        bounds or bounded — a wall on their storey within BOUND_TOUCH of them, a slab at their floor or top, a door, window or
        opening by its wall, and the spaces themselves — so that a wall made after the rooms bounds them and the faces follow a door
        or a moved wall. A deleted element's boundaries went with it (remove_product), and the spaces it bounded (unbounded) get the
        others anew, so that the faces next to a deleted wall or under a deleted ceiling reach as far as they now do; a space whose body
        the app cannot read keeps its boundaries, with a note."""
        everywhere = self.m.by_type("IfcSpace")
        if not everywhere:
            return
        spaces, walls, slabs = {}, {}, {}
        for i in sorted(self.unbounded):
            try:
                spaces[i] = self.m.by_id(i)
            except Exception:
                continue  # the space itself was deleted
        for i in dict.fromkeys([r["id"] for r in self.created] + list(self.changed)):
            try:
                e = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            for x in (e, self.host_of(e) if e.is_a("IfcDoor") or e.is_a("IfcWindow") or e.is_a("IfcOpeningElement") else None):
                for rel in (getattr(x, "ProvidesBoundaries", None) or ()):
                    if rel.RelatingSpace is not None and rel.RelatingSpace.is_a("IfcSpace"):
                        spaces[rel.RelatingSpace.id()] = rel.RelatingSpace
                for kind, into in (("IfcSpace", spaces), ("IfcWall", walls), ("IfcVirtualElement", walls), ("IfcSlab", slabs)):
                    if x is not None and x.is_a(kind):
                        into[x.id()] = x
        if not (spaces or walls or slabs):
            return
        ctx = self.bound_context()
        storeys = {}
        for s in everywhere:
            storey = self.space_storey(s)
            if storey is not None:
                storeys.setdefault(storey.id(), []).append(s)
        for w in walls.values():
            storey = self.container(w)
            mine = next((x for x in self.ctx_walls(ctx, storey) if x["e"].id() == w.id()), None) if storey is not None and storey.id() in storeys else None
            for s in (storeys[storey.id()] if mine is not None else ()):
                solid = self.ctx_solid(ctx, s)
                if solid is not None and mine["band"].distance(solid[0]) <= self.BOUND_TOUCH:
                    spaces[s.id()] = s
        for x in (x for x in self.ctx_slabs(ctx) if x["e"].id() in slabs):
            for s in everywhere:
                solid = self.ctx_solid(ctx, s)
                if solid is not None and x["foot"].intersects(solid[0]) and any(x["z0"] - self.BOUND_TOUCH <= z <= x["z1"] + self.BOUND_TOUCH for z in solid[1:]):
                    spaces[s.id()] = s
        for s in sorted(spaces.values(), key=lambda s: s.id()):
            if not self.bound_space(s, ctx):
                self.note_once("the boundaries of space %s keep their faces: the app reads only a space in a storey whose body is extruded "
                               "straight up from a polygon" % self.element_label(s))

    @staticmethod
    def fillings(wall):
        """The doors and windows in a wall's openings."""
        return [f.RelatedBuildingElement for v in (getattr(wall, "HasOpenings", None) or ()) for f in (getattr(v.RelatedOpeningElement, "HasFillings", None) or ())]

    def plan_point(self, e, along=0.0):
        """Where an element's placement stands in the world's plan, `along` file units along its x axis, in metres; None if unknown."""
        m = _cs_placement(getattr(e, "ObjectPlacement", None))
        if m is None:
            return None
        p = _cs_at(m, (along, 0.0, 0.0))
        return p[0] * self.scale, p[1] * self.scale

    def space_outline(self, space):
        """A space's footprint in the world's plan in metres (shapely): the profile of an extruded body, else the hull of its body's
        corners; None without a body the app can read."""
        from shapely.geometry import MultiPoint, Polygon
        m = _cs_placement(space.ObjectPlacement)
        rep = space.Representation
        pts = []
        for r in (rep.Representations if rep is not None and m is not None else ()):
            if (r.RepresentationIdentifier or "Body") != "Body":
                continue
            for item in (r.Items or ()):
                corners = [_cs_at(m, p) for p in _cs_item_points(item)]
                if item.is_a("IfcExtrudedAreaSolid") and len(corners) >= 6:
                    return Polygon([(q[0] * self.scale, q[1] * self.scale) for q in corners[::2]])
                pts += corners
        hull = MultiPoint([(q[0] * self.scale, q[1] * self.scale) for q in pts]).convex_hull if len(pts) >= 3 else None
        return hull if hull is not None and hull.geom_type == "Polygon" else None

    def storey_height(self, storey):
        """The default height of a storey's spaces in metres: up to the next storey, else to the top of its walls, else 3."""
        z = _topo_elevation(storey, self.scale)
        above = sorted(e for e in (_topo_elevation(s, self.scale) for s in self.storeys_beside(storey)) if e > z + 1e-6)
        if above:
            return above[0] - z
        top = self.wall_extent(storey)[1]
        return top if top and top > 0 else 3.0

    def pick_rooms(self, topo, rooms, frame):
        """The listed rooms of one storey's topology, as (room, name, long name): each by a point inside it in the storey's plane, or by
        its index in get_topology. A point that hits no room, an index that does not exist and a room named twice are errors."""
        storey = _ifc_text(topo["_storey"].Name)
        back = _cs_invert(frame)

        def where(r):
            p = r["polygon"].representative_point()
            q = _cs_at(back, (p.x / self.scale, p.y / self.scale, frame[3][2]))
            return "%d at (%.2f, %.2f)" % (r["index"], q[0] * self.scale, q[1] * self.scale)
        out, seen = [], {}
        for i, entry in enumerate(rooms):
            if not isinstance(entry, dict) or not str(entry.get("name") or "").strip():
                raise DataspatiumError("room %d needs a name" % (i + 1))
            if entry.get("at") is not None:
                x, y = _cs_xy(entry.get("at"), "at")
                w = _cs_at(frame, (x / self.scale, y / self.scale, 0.0))
                hit = [r for r in topo["rooms"] if r["polygon"].contains(_topo_point((w[0] * self.scale, w[1] * self.scale)))]
                if not hit:
                    raise DataspatiumError("room %d: no closed room on storey %r has (%g, %g) inside; its rooms are %s" % (i + 1, storey, x, y, "; ".join(where(r) for r in topo["rooms"])))
                room = hit[0]
            else:
                index = entry.get("index")
                if isinstance(index, bool) or not isinstance(index, (int, float)) or int(index) != index or not 1 <= int(index) <= len(topo["rooms"]):
                    raise DataspatiumError("room %d: storey %r has rooms 1 to %d, not %r" % (i + 1, storey, len(topo["rooms"]), index))
                room = topo["rooms"][int(index) - 1]
            if room["index"] in seen:
                raise DataspatiumError("rooms %d and %d are the same room (%s)" % (seen[room["index"]], i + 1, where(room)))
            seen[room["index"]] = i + 1
            out.append(self.room_names(room, entry, i, out))
        return out

    def room_names(self, room, entry, i, before):
        """(room, Name, LongName) of a listed room. With a number (optional, recommendation 2 of the Praxi study) the number is the
        Name, unique among the model's spaces and the rooms listed before, the name the LongName and long_name the Description;
        without one the name is the Name and long_name the LongName, as before numbers came. room_type (optional) is the room's
        type, written as ObjectType with PredefinedType USERDEFINED by make_space, which reads it and the Description from room["ifc"]
        (the topology's room dicts are made for this operation alone)."""
        name = str(entry["name"]).strip()[:255]
        long_name = str(entry.get("long_name") or "").strip()[:255] or None
        number = str(entry.get("number") if entry.get("number") is not None else "").strip()[:255]
        room["ifc"] = {"room_type": str(entry.get("room_type") or "").strip()[:255] or None}
        if not number:
            return room, name, long_name
        if number in {n for _, n, _ in before}:
            first = next(k for k, (_, n, _) in enumerate(before) if n == number)
            raise DataspatiumError("room %d has the number of room %d; a room number is unique in the building" % (i + 1, first + 1))
        taken = next((s for s in self.m.by_type("IfcSpace") if str(s.Name or "") == number), None)
        if taken is not None:
            raise DataspatiumError("room %d: the space #%d has its number already; a room number is unique in the building" % (i + 1, taken.id()))
        room["ifc"]["description"] = long_name
        return room, number, name

    def make_space(self, storey, frame, room, name, long_name, height):
        """An IfcSpace with the room's outline inside the walls' faces (room["inside"], room_inside; holes as voids) in the storey's
        plane, extruded height metres up from the storey."""
        back = _cs_invert(frame)

        def curve(ring):
            return self.closed([_cs_at(back, (c[0] / self.scale, c[1] / self.scale, frame[3][2]))[:2] for c in ring.coords])
        poly = room["inside"]
        if poly.interiors:
            profile = self.m.createIfcArbitraryProfileDefWithVoids("AREA", None, curve(poly.exterior), [curve(r) for r in poly.interiors])
        else:
            profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, curve(poly.exterior))
        space = self.root("IfcSpace", name)
        space.LongName = long_name
        space.CompositionType = "ELEMENT"
        extra = room.get("ifc") or {}
        if extra.get("description"):
            space.Description = extra["description"]
        if extra.get("room_type"):
            space.ObjectType = extra["room_type"]  # the room's type (Praxi: ObjectType with USERDEFINED); IFC2X3 has no PredefinedType
        if self.m.schema == "IFC2X3":
            if self.check_enum(space, "INTERNAL", "InteriorOrExteriorSpace"):
                space.InteriorOrExteriorSpace = "INTERNAL"
        elif extra.get("room_type"):
            self.predefined(space, "USERDEFINED")
        elif self.m.schema == "IFC4X3":
            self.predefined(space, "SPACE")  # INTERNAL is deprecated in IFC4.3 (IFC102); that the room is inside is IsExternal false
        else:
            self.predefined(space, "INTERNAL")
        space.ObjectPlacement = self.placement(storey.ObjectPlacement, 0, 0, 0)
        space.Representation = self.shape(self.m.createIfcExtrudedAreaSolid(profile, self.axis3(0, 0, 0), self.direction(0, 0, 1), self.u(height)))
        return space

    def space_quantities(self, space, room, height):
        """Qto_SpaceBaseQuantities in the file's units (space_values): the area and perimeter inside the walls' faces, the volumes."""
        import ifcopenshell.api.pset
        import ifcopenshell.util.unit

        def per(kind):
            try:
                return float(ifcopenshell.util.unit.calculate_unit_scale(self.m, kind) or 1.0)
            except Exception:
                return 1.0
        area, volume = per("AREAUNIT"), per("VOLUMEUNIT")
        values = self.space_values(room, height)
        qto = ifcopenshell.api.pset.add_qto(self.m, product=space, name="Qto_SpaceBaseQuantities")
        ifcopenshell.api.pset.edit_qto(self.m, qto=qto, properties={
            k: self.u(v) if kind == "length" else v / area if kind == "area" else v / volume for k, (kind, v) in values.items()})

    def op_create_spaces(self, op):
        """The rooms the walls enclose as spaces, from the topology of the file as it stands at this step, so that walls made earlier
        in the change set count: per room an IfcSpace aggregated in its storey, with the room's outline inside the walls' faces
        (room_inside; since 1.33.0, B-145) extruded to the height (by default up to the next storey, or to the top of the walls),
        Qto_SpaceBaseQuantities measured on it, and first-level physical space boundaries
        with their faces (bound_space) to the walls along its edge (external where the topology finds the wall external) and to the
        doors, windows and openings in their faces toward it; the slabs below and above get theirs at the end of apply
        (space_boundaries), as do walls made later. Listed rooms need the storey and get a ref each, in their order; without a list
        every room on the storey (or on every storey with rooms) is made, named by default_name with its index for {n}, and none gets
        a ref."""
        import ifcopenshell.api.aggregate
        rooms = op.get("rooms")
        listed = rooms is not None
        if listed and (not isinstance(rooms, list) or not rooms):
            raise DataspatiumError("rooms must be a list of {at or index, name, long_name}, or null for every room")
        if listed and len(rooms) > self.MAX_ROOMS:
            raise DataspatiumError("at most %d rooms in one step" % self.MAX_ROOMS)
        named = str(op.get("storey") or "").strip()
        if listed and not named:
            raise DataspatiumError("name the storey the rooms are on; storey null goes with rooms null")
        storey = self.storey(named) if named else None
        height = None if op.get("height") is None else _cs_num(op, "height", positive=True)
        found = [x for x in _ifc_topology(self.m, storeys={_ifc_text(storey.Name)} if storey is not None else None, shapes=True)
                 if x["rooms"] and (storey is None or x["_storey"].id() == storey.id())]
        if not found:
            raise DataspatiumError("the walls enclose no room on %s; close the walls first (the preview's topology shows the open ends)"
                                   % ("storey %r" % _ifc_text(storey.Name) if storey is not None else "any storey"))
        template = str(op.get("default_name") or "Room {n}")
        made = 0
        for topo in found:
            s = topo["_storey"]
            frame = _cs_placement(s.ObjectPlacement)
            if frame is None:
                raise DataspatiumError("the placement of storey %r cannot be followed" % _ifc_text(s.Name))
            chosen = self.pick_rooms(topo, rooms, frame) if listed else [(r, template.replace("{n}", str(r["index"])), None) for r in topo["rooms"]]
            h = height or self.storey_height(s)
            external = {e["wall"] for e in topo["external"]}
            ctx = self.bound_context({s.id(): (external, {w for r in topo["rooms"] for w in r["walls"]})})
            z = frame[3][2] * self.scale
            for room, _, _ in chosen:
                room["inside"] = self.room_inside(room, s, ctx, z, z + h)
            # The storey's spaces so far: a room one of them covers is not made twice, and a name is not given twice.
            others = [(p, self.space_outline(p)) for rel in (getattr(s, "IsDecomposedBy", None) or ()) for p in rel.RelatedObjects if p.is_a("IfcSpace")]
            covered = [(room, name, next((p for p, o in others if o is not None and o.contains(room["inside"].representative_point())), None)) for room, name, _ in chosen]
            for room, name, space in covered:
                if space is not None and listed:
                    raise DataspatiumError("room %d on storey %r lies in the space %r already" % (room["index"], _ifc_text(s.Name), _ifc_text(space.Name)))
                if space is not None:
                    self.notes.append("room %d on storey %s was left out: the space %s covers it already" % (room["index"], _ifc_text(s.Name), _ifc_text(space.Name)))
            chosen = [c for c, (_, _, space) in zip(chosen, covered) if space is None]
            twice = [n for _, n, _ in chosen if n in {str(p.Name or "") for p, _ in others}]
            if twice:
                raise DataspatiumError("storey #%d has a space with the name or number of a listed room already" % s.id())
            if not chosen:
                continue
            made += len(chosen)
            spaces = [self.make_space(s, frame, room, name, long_name, h) for room, name, long_name in chosen]
            ifcopenshell.api.aggregate.assign_object(self.m, products=spaces, relating_object=s)
            for space, (room, _, _) in zip(spaces, chosen):
                self.space_quantities(space, room, h)
                if self.m.schema == "IFC4X3" or (self.m.schema == "IFC4" and space.PredefinedType == "USERDEFINED"):  # no INTERNAL to say it
                    import ifcopenshell.api.pset
                    pset = ifcopenshell.api.pset.add_pset(self.m, product=space, name="Pset_SpaceCommon")
                    ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={"IsExternal": False})
                # The first-level boundaries with their faces (bound_space; walls, doors and windows now, slabs made later at the end
                # of apply); a wall of the room's that the faces miss is bound without one, as before faces came.
                self.bound_space(space, ctx)
                faced = {r.RelatedBuildingElement.id() for r in (getattr(space, "BoundedBy", None) or ()) if r.RelatedBuildingElement is not None}
                for i in room["walls"]:
                    if i not in faced:
                        x = self.m.by_id(i)
                        self.bound(space, x, i in external, virtual=x.is_a("IfcVirtualElement"))
                self.register(space, s, ref=listed)
        if not made:
            raise DataspatiumError("every room the walls enclose has a space already")

    def op_set_properties(self, op):
        """Properties of one set on elements or types. A set named Pset_... or Qto_... must be IfcOpenShell's template of that name in
        the file's schema (property_template), and its properties are spelled and checked as the template says (checked_properties); a
        Qto_ set becomes an IfcElementQuantity. A set of the model's own takes text, numbers and booleans as they come, though not a
        number with its unit written after it. The element's own set of the name is edited, never its type's (put_properties)."""
        name = str(op.get("pset") or "").strip()
        props = op.get("properties")
        if not name or not isinstance(props, dict) or not props:
            raise DataspatiumError("pset and properties (an object of name: value) are required")
        template, name = self.property_template(name)
        values = self.checked_properties(template, name, props)
        elements = self.elements(op)
        own = template is not None and self.project_template(template)
        if own:
            for e in elements:
                self.template_fits(template, e)
        for e in elements:
            pset = self.put_properties(e, template, name, values)
            if own:
                self.link_template(pset, template)
            self.written.update((e.id(), name, key) for key in values)
            if name == self.common_set(e):
                # A Status or LoadBearing written here is the element's from now on: its create step's value is not written over it
                # at the end of apply (write_marked), as it was before 1.37.0.
                for prop in self.marks:
                    if prop in values:
                        self.marks[prop].pop(e.id(), None)
            self.touch(e)

    # -- property set templates of the project's own (1.30.0, catalogue 1.26.0)
    TEMPLATE_TYPES = ("PSET_TYPEDRIVENOVERRIDE", "PSET_OCCURRENCEDRIVEN", "PSET_TYPEDRIVENONLY")
    MAX_TEMPLATE_PROPERTIES = 100
    MAX_ENUMERATION = MAX_TEMPLATE_PROPERTIES  # the catalogue's template_properties holds both
    IFC_TEXT = 255  # an IfcLabel's and an IfcIdentifier's length

    def op_define_pset_template(self, op):
        """A property set template of the project's own (IfcPropertySetTemplate) with its properties (IfcSimplePropertyTemplate:
        name, description, PrimaryMeasureType and, for a list of values, an IfcPropertyEnumeration), declared in the model's
        IfcProjectLibrary by an IfcRelDeclares (the library made, and declared to the IfcProject, when the model has none). The
        set's name is the template's, which set_properties then checks values against (property_template); Pset_ and Qto_ are
        buildingSMART's and refused. A template of the same name is changed in place, keeping its GlobalId: the properties given
        are added or changed, the others stay; once sets are made from it a property keeps its measure and its values. IFC4 and
        later: IFC2X3 has no templates."""
        import ifcopenshell.api.project
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("IFC2X3 has no property set templates (IfcPropertySetTemplate came with IFC4)")
        name = str(op.get("name") or "").strip()
        if not name or len(name) > self.IFC_TEXT:
            raise DataspatiumError("name is the property set's name, 1 to %d characters" % self.IFC_TEXT)
        if name.lower().startswith(("pset_", "qto_")):
            raise DataspatiumError("%s: names that start with Pset_ or Qto_ are buildingSMART's own sets; name the set of your own "
                                   "country-origin-project_Name, such as SE-ACME-42_Room" % name)
        template_type = str(op.get("template_type") or self.TEMPLATE_TYPES[0]).strip().upper()
        if template_type not in self.TEMPLATE_TYPES:
            raise DataspatiumError("template_type must be one of %s, or null for %s" % (", ".join(self.TEMPLATE_TYPES), self.TEMPLATE_TYPES[0]))
        applicable = self.applicable_entity(op.get("applicable_entity"))
        description = op.get("description")
        if description is not None and not isinstance(description, str):
            raise DataspatiumError("description is a text or null")
        props = self.template_properties(op.get("properties"))
        found = [t for t in self.m.by_type("IfcPropertySetTemplate") if str(t.Name or "").lower() == name.lower()]
        t = found[0] if found else None
        if t is not None:
            sets = [p for rel in (getattr(t, "Defines", None) or ()) for p in (rel.RelatedPropertySets or ())]
            held = {str(q.Name).lower(): q for q in (t.HasPropertyTemplates or ())}
            for p in props:
                q = held.get(p["name"].lower())
                if q is None or not sets:
                    continue
                if str(q.PrimaryMeasureType or "") != p["measure"]:
                    raise DataspatiumError("%s.%s is %s, and %d property sets are made from the template: a property keeps its measure once sets hold it"
                                           % (name, q.Name, q.PrimaryMeasureType, len(sets)))
                old = [str(getattr(v, "wrappedValue", v)) for v in ((q.Enumerators.EnumerationValues or ()) if q.Enumerators else ())]
                if old and [v for v in old if v not in (p["values"] or ())]:
                    raise DataspatiumError("%s.%s: property sets are made from the template, so its values %s stay; values may be added"
                                           % (name, q.Name, ", ".join(v for v in old if v not in (p["values"] or ()))))
            t.Name = name
        else:
            t = self.root("IfcPropertySetTemplate", name)
        t.TemplateType = template_type
        t.ApplicableEntity = applicable
        if description is not None:
            t.Description = description.strip() or None
        held = {str(q.Name).lower(): q for q in (t.HasPropertyTemplates or ())}
        made = []
        for p in props:
            q = held.get(p["name"].lower())
            if q is None:
                q = self.root("IfcSimplePropertyTemplate", p["name"])
                made.append(q)
            q.Name = p["name"]
            if p["description"] is not None:
                q.Description = p["description"] or None
            q.PrimaryMeasureType = p["measure"]
            q.TemplateType = "P_ENUMERATEDVALUE" if p["values"] else "P_SINGLEVALUE"
            q.Enumerators = self.template_enumeration(name, p["name"], p["values"], q.Enumerators)
        t.HasPropertyTemplates = list(t.HasPropertyTemplates or ()) + made
        plib = self.project_library(op.get("library"), "the template")
        if not any(r.RelatingContext == plib for r in (getattr(t, "HasContext", None) or ())):
            ifcopenshell.api.project.assign_declaration(self.m, definitions=[t], relating_context=plib)
        if found:
            self._step_touched.add(t.id())
        else:
            self.register(t, ref=False)

    def applicable_entity(self, given):
        """define_pset_template's applicable_entity as IFC writes ApplicableEntity: the classes (with /PREDEFINEDTYPE, such as
        IfcDoor/GATE) joined by commas, each an entity of the file's schema under IfcObjectDefinition and its predefined type one of
        its enumeration; IfcObject for null."""
        if given is None:
            return "IfcObject"
        entries = [given] if isinstance(given, str) else given
        if not isinstance(entries, (list, tuple)) or not entries or len(entries) > 50:
            raise DataspatiumError("applicable_entity is a list of 1 to 50 classes, such as [\"IfcSpace\"] or [\"IfcDoor/GATE\"], or null for IfcObject")
        out = []
        for entry in entries:
            cls, _, pre = str(entry).strip().partition("/")
            decl = _ifc_declaration(self.schema_def(), cls)
            if decl is None or decl.as_entity() is None or not decl._is("IfcObjectDefinition"):
                raise DataspatiumError("%s is not an object or type class of %s" % (cls, self.schema_def().name()))
            if pre:
                items = _ifc_enum_items(decl)
                if items is None or pre.upper() not in items:
                    raise DataspatiumError("%s is not a PredefinedType of %s%s" % (pre, decl.name(), "; it takes " + ", ".join(items) if items else ""))
            out.append(decl.name() + ("/" + pre.upper() if pre else ""))
        text = ",".join(dict.fromkeys(out))
        if len(text) > self.IFC_TEXT:
            raise DataspatiumError("applicable_entity is at most %d characters joined" % self.IFC_TEXT)
        return text

    def value_measures(self):
        """The measures and simple values a property can hold in the file's schema (the leaves of IfcValue) that set_properties writes
        (texts, numbers and booleans), by their names in lower case."""
        def leaves(d):
            select = d.as_select_type()
            return [d] if select is None else [x for s in select.select_list() for x in leaves(s)]
        out = {}
        for d in leaves(self.schema_def().declaration_by_name("IfcValue")):
            if self.base_type(d.name()) in ("STRING", "DOUBLE", "INT", "BOOL", "LOGICAL"):
                out[d.name().lower()] = d.name()
        return out

    def template_properties(self, given):
        """define_pset_template's properties checked: [{name, description, measure, values}], the names unique, measure one of
        value_measures (null: IfcLabel), values (a list of values) only for IfcLabel."""
        if not isinstance(given, (list, tuple)) or not given or len(given) > self.MAX_TEMPLATE_PROPERTIES:
            raise DataspatiumError("properties is a list of 1 to %d {name, description, measure, values}" % self.MAX_TEMPLATE_PROPERTIES)
        measures = self.value_measures()
        out, names = [], set()
        for i, p in enumerate(given, 1):
            if not isinstance(p, dict) or set(p) - {"name", "description", "measure", "values"}:
                raise DataspatiumError("property %d is an object {name, description, measure, values}" % i)
            name = str(p.get("name") or "").strip()
            if not name or len(name) > self.IFC_TEXT or name.lower() in names:
                raise DataspatiumError("property %d needs a name of 1 to %d characters that no other property of the set has" % (i, self.IFC_TEXT))
            names.add(name.lower())
            given_measure = str(p.get("measure") or "IfcLabel").strip()
            measure = measures.get(given_measure.lower())
            if measure is None:
                import difflib
                near = difflib.get_close_matches(given_measure, sorted(measures.values()), 5, 0.6)
                raise DataspatiumError("%s: %s is not a measure a property takes in %s%s" % (name, given_measure, self.schema_def().name(), "; near: " + ", ".join(near) if near else ""))
            values = p.get("values")
            if values is not None:
                if measure != "IfcLabel":
                    raise DataspatiumError("%s: a list of values is of IfcLabel, not %s" % (name, measure))
                if not isinstance(values, (list, tuple)) or not values or len(values) > self.MAX_ENUMERATION:
                    raise DataspatiumError("%s: values is a list of 1 to %d texts, or null" % (name, self.MAX_ENUMERATION))
                values = [str(v).strip() for v in values]
                if any(not v or len(v) > self.IFC_TEXT for v in values) or len({v.lower() for v in values}) != len(values):
                    raise DataspatiumError("%s: the values are texts of 1 to %d characters, each once" % (name, self.IFC_TEXT))
            description = p.get("description")
            if description is not None and not isinstance(description, str):
                raise DataspatiumError("%s: description is a text or null" % name)
            out.append({"name": name, "description": description.strip() if description is not None else None, "measure": measure, "values": values})
        return out

    def template_enumeration(self, pset, prop, values, held):
        """The IfcPropertyEnumeration of a template's property: None without values; the one it holds with the values written anew;
        else a new one named <set>.<property>, unique in the file (IFC's rule UR1 on its Name)."""
        if not values:
            return None
        items = [self.m.create_entity("IfcLabel", v) for v in values]
        if held is not None:
            held.EnumerationValues = items
            return held
        name, n = "%s.%s" % (pset, prop), 1
        taken = {str(e.Name or "") for e in self.m.by_type("IfcPropertyEnumeration")}
        while name in taken:
            n += 1
            name = "%s.%s %d" % (pset, prop, n)
        return self.m.create_entity("IfcPropertyEnumeration", Name=name[:self.IFC_TEXT], EnumerationValues=items)

    def project_template(self, template):
        """Whether a template is one of the model's own (a project template), not one of IfcOpenShell's standard templates."""
        try:
            held = self.m.by_id(template.id())
        except Exception:
            return False
        return held is not None and held.is_a("IfcPropertySetTemplate") and getattr(held, "GlobalId", None) == getattr(template, "GlobalId", 1)

    def template_fits(self, template, e):
        """Refuse an element or a type that a project template does not apply to: its TemplateType (PSET_TYPEDRIVENONLY only types,
        PSET_OCCURRENCEDRIVEN only occurrences) and its ApplicableEntity (a class, or a class/PREDEFINEDTYPE), a type by the classes
        of its occurrences too, as IFC's implementer agreement on type-driven templates says."""
        import ifcopenshell.util.element as el
        import ifcopenshell.util.type
        kind = str(template.TemplateType or "")
        typed = e.is_a("IfcTypeObject")
        label = "%s %s" % (e.is_a(), self.element_label(e))
        if (kind == "PSET_TYPEDRIVENONLY" and not typed) or (kind == "PSET_OCCURRENCEDRIVEN" and typed):
            raise DataspatiumError("%s: the template %s is %s, so it %s" % (label, template.Name, kind, "goes on types only" if typed is False else "goes on occurrences only"))
        classes = [e.is_a()]
        if typed and "TYPE" in kind:
            try:
                classes += list(ifcopenshell.util.type.get_applicable_entities(e.is_a(), schema=getattr(self.m, "schema_identifier", None) or self.m.schema))
            except Exception:
                pass
        predefined = str(el.get_predefined_type(e) or "")
        for entry in str(template.ApplicableEntity or "IfcObject").split(","):
            cls, _, pre = entry.strip().partition("/")
            if pre and pre.upper() != predefined.upper():
                continue
            if any((_ifc_declaration(self.schema_def(), c) is not None and _ifc_declaration(self.schema_def(), c)._is(cls)) for c in classes if _ifc_declaration(self.schema_def(), cls) is not None):
                return True
        raise DataspatiumError("%s: the template %s applies to %s" % (label, template.Name, template.ApplicableEntity or "IfcObject"))

    def link_template(self, pset, template):
        """The property set related to the project template it is made from by an IfcRelDefinesByTemplate, one per template."""
        import ifcopenshell.guid
        if pset is None or any(r.RelatingTemplate == template for r in (getattr(pset, "IsDefinedBy", None) or ())):
            return
        rel = next(iter(getattr(template, "Defines", None) or ()), None)
        if rel is None:
            self.m.create_entity("IfcRelDefinesByTemplate", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedPropertySets=[pset], RelatingTemplate=template)
        else:
            rel.RelatedPropertySets = list(rel.RelatedPropertySets or ()) + [pset]

    # -- attributes of objects (1.30.0, catalogue 1.26.0)
    ATTRIBUTE_FIELDS = (("name", "Name"), ("description", "Description"), ("long_name", "LongName"), ("object_type", "ObjectType"), ("tag", "Tag"))

    def op_set_attributes(self, op):
        """The attributes of objects and types, each item its own (as the rows of a table brought back by GlobalId): name (Name),
        description (Description), long_name (LongName, which the spatial structure, such as a room, has), object_type (ObjectType)
        and tag (Tag), texts of at most 255 characters; "" clears one, null or a field left out keeps it. An attribute the object
        does not have is refused, and so is clearing the ObjectType that names a USERDEFINED PredefinedType. Tag is written as given;
        set_reference_designation checks a reference designation's form."""
        items = op.get("items")
        if not isinstance(items, (list, tuple)) or not items:
            raise DataspatiumError("items must be a list of {id, name, description, long_name, object_type, tag}")
        if len(items) > self.MAX_IDS:
            raise DataspatiumError("at most %d items in one step" % self.MAX_IDS)
        allowed = {"id"} | {k for k, _ in self.ATTRIBUTE_FIELDS}
        plan = []
        for i, item in enumerate(items, 1):
            if not isinstance(item, dict) or set(item) - allowed:
                raise DataspatiumError("item %d is an object of id and %s; other attributes are not set here" % (i, ", ".join(k for k, _ in self.ATTRIBUTE_FIELDS)))
            e = self.entity(item.get("id"))
            if not e.is_a("IfcRoot"):
                raise DataspatiumError("#%d is an %s, which has none of these attributes" % (e.id(), e.is_a()))
            label = "%s %s" % (e.is_a(), self.element_label(e))
            given = [(k, a, item[k]) for k, a in self.ATTRIBUTE_FIELDS if item.get(k) is not None]
            if not given:
                raise DataspatiumError("item %d gives no attribute to set" % i)
            names = {a.name() for a in self.schema_def().declaration_by_name(e.is_a()).all_attributes()}
            for key, attr, value in given:
                if not isinstance(value, str) or len(value.strip()) > self.IFC_TEXT:
                    raise DataspatiumError("%s: %s is a text of at most %d characters" % (label, key, self.IFC_TEXT))
                if attr not in names:
                    hint = "; give it a property with set_properties" if attr == "Tag" else ""
                    raise DataspatiumError("%s has no %s%s" % (label, attr, hint))
                text = value.strip() or None
                if attr == "ObjectType" and text is None and getattr(e, "PredefinedType", None) == "USERDEFINED":
                    raise DataspatiumError("%s: its ObjectType names its USERDEFINED PredefinedType, so it cannot be cleared" % label)
                plan.append((e, attr, text))
        for e, attr, text in plan:
            setattr(e, attr, text)
            if attr == "Name":
                for rec in self.created:
                    if rec["id"] == e.id():
                        rec["name"] = _ifc_text(text)
            self.touch(e)

    def op_set_classification(self, op):
        """A reference to a class of the system the person names, on the elements. A reference is reused only when its system, its
        code (Identification; ItemReference in IFC2X3) and its Location all match, and without a code its name too; otherwise it is
        made under that system's IfcClassification. (IfcOpenShell's add_reference reuses any reference with the same code in the
        file, whatever its system, and any reference without a code when none is given.) The system's own facts, when given (edition,
        source and dictionary_uri), go on its IfcClassification as Edition, Source and Location (IFC4) or Specification (IFC4.3); a
        system of the same name with another edition or address is another IfcClassification. Nothing is fetched: the facts come from
        the call. IFC2X3 requires Source and Edition, so an empty label stands for one not given, and its IfcClassification is not
        related to the project (IFC2X3 relates only references). With parents (1.7.0: the classes above it, from the top of the
        system down, each {code, name, uri}) the class hangs in the system's hierarchy: each parent is the system's reference of its
        code (of its name when it has none), found or made, under the one above it, and the class under the last; a reference found
        elsewhere in the system is hung where the call says. IFC2X3 hangs references only under the system, which a note says.
        With materials (1.8.0: the names of the model's materials) the class goes on every material of each name too, through an
        IfcExternalReferenceRelationship; ids may then be left out. IFC2X3 has no place for a material's class, which a note says.
        With profiles (1.22.0: the ProfileNames of the model's profiles) the class goes on every profile of each name the same way."""
        import ifcopenshell.api.classification
        import ifcopenshell.guid
        system = str(op.get("system") or "").strip()
        name = str(op.get("name") or "").strip()
        if not system or not name:
            raise DataspatiumError("system and name are required")
        if op.get("ids") is None and op.get("materials") is None and op.get("profiles") is None:
            raise DataspatiumError("give ids (elements, types or the spatial structure), materials (the names of the model's materials), profiles (the names of its profiles) or a mix")
        elements = self.classifiable(op) if op.get("ids") is not None else []
        materials = self.classified_materials(op)
        profiles = self.classified_profiles(op)
        if materials and self.m.schema == "IFC2X3":
            self.note_once("IFC2X3 has no place for a material's class, so %s was not put on %s" % (str(op.get("code") or "").strip() or name, ", ".join(sorted({str(x.Name) for x in materials}))))
            materials = []
        if profiles and self.m.schema == "IFC2X3":
            self.note_once("IFC2X3 has no place for a profile's class, so %s was not put on %s" % (str(op.get("code") or "").strip() or name, ", ".join(sorted({str(x.ProfileName) for x in profiles}))))
            profiles = []
        if self.m.schema == "IFC2X3" and not elements:
            return
        edition, source, address = (str(op.get(key) or "").strip() or None for key in ("edition", "source", "dictionary_uri"))
        address_attribute = {"IFC4": "Location", "IFC4X3": "Specification"}.get(self.m.schema)

        def same_system(c):
            here = getattr(c, address_attribute, None) if address_attribute else None
            return (str(c.Name or "") == system and not (edition and c.Edition and str(c.Edition) != edition)
                    and not (address and here and str(here) != address))
        classification = next((c for c in self.m.by_type("IfcClassification") if same_system(c)), None)
        if classification is None and self.m.schema == "IFC2X3":
            classification = self.m.create_entity("IfcClassification", Source=source or "", Edition=edition or "", Name=system)
        elif classification is None:
            classification = ifcopenshell.api.classification.add_classification(self.m, classification=system)
        if edition and not classification.Edition:
            classification.Edition = edition
        if source and not classification.Source:
            classification.Source = source
        if address and address_attribute and not getattr(classification, address_attribute, None):
            setattr(classification, address_attribute, address)
        code = str(op.get("code") or "").strip() or None
        uri = str(op.get("uri") or "").strip() or None
        code_attribute = "ItemReference" if self.m.schema == "IFC2X3" else "Identification"
        parents = self.class_parents(op.get("parents"))
        marks = [("code", c) if c else ("name", n) for c, n, _ in parents]
        if len(set(marks)) != len(marks) or (("code", code) if code else ("name", name)) in marks:
            raise DataspatiumError("each parent is another class: none may repeat another or the class itself")

        def system_of(ref):
            source = ref.ReferencedSource
            for _ in range(16):  # a reference may hang under another reference of the same system
                if source is None or not source.is_a("IfcClassificationReference"):
                    break
                source = source.ReferencedSource
            return source
        # Without a code a class is known by its name alone, so the name must match as well.
        ref = next((r for r in self.m.by_type("IfcClassificationReference") if system_of(r) == classification
                    and (getattr(r, code_attribute, None) or None) == code and (r.Location or None) == uri
                    and (code is not None or str(r.Name or "") == name)), None)
        if ref is None:
            ref = self.m.create_entity("IfcClassificationReference", Location=uri, Name=name, ReferencedSource=classification, **{code_attribute: code})
        if parents and self.m.schema == "IFC2X3":
            self.note_once("IFC2X3 hangs a class only under its system, so the classes above %s were left out" % (code or name))
        elif parents:
            above = classification
            for p_code, p_name, p_uri in parents:
                parent = next((r for r in self.m.by_type("IfcClassificationReference") if r != ref and system_of(r) == classification
                               and ((getattr(r, code_attribute, None) or None) == p_code if p_code else (not getattr(r, code_attribute, None) and str(r.Name or "") == p_name))), None)
                if parent is None:
                    parent = self.m.create_entity("IfcClassificationReference", Location=p_uri, Name=p_name, ReferencedSource=above, **{code_attribute: p_code})
                else:
                    parent.ReferencedSource = above
                    if p_name and not parent.Name:
                        parent.Name = p_name
                    if p_uri and not parent.Location:
                        parent.Location = p_uri
                above = parent
            ref.ReferencedSource = above
        if elements:
            rel = next((r for r in self.m.by_type("IfcRelAssociatesClassification") if r.RelatingClassification == ref), None)
            if rel is None:
                rel = self.m.create_entity("IfcRelAssociatesClassification", GlobalId=ifcopenshell.guid.new(), RelatedObjects=elements, RelatingClassification=ref)
                if self.owner is not None:
                    rel.OwnerHistory = self.owner
            else:
                rel.RelatedObjects = list(rel.RelatedObjects) + [e for e in elements if e not in rel.RelatedObjects]
        for e in elements:
            self.touch(e)
        resources = materials + profiles
        if resources:
            rel = next((r for r in self.m.by_type("IfcExternalReferenceRelationship") if r.RelatingReference == ref), None)
            if rel is None:
                self.m.create_entity("IfcExternalReferenceRelationship", RelatingReference=ref, RelatedResourceObjects=resources)
            else:
                rel.RelatedResourceObjects = list(rel.RelatedResourceObjects) + [x for x in resources if x not in rel.RelatedResourceObjects]
            for x in resources:
                self._step_touched.add(x.id())  # the material or the profile is what the step changed

    def op_remove_classification(self, op):
        """Take a class of a classification system off elements or types: the class with the code (its Identification; ItemReference
        in IFC2X3), else the class of the name, else every class of the system. Only what the element itself is associated with
        goes; a class its type gives stays with the type, which a note names. An IfcRelAssociatesClassification left without
        objects is removed, and so is a reference nothing else uses; the system (IfcClassification) stays, as the project's.
        With materials (1.8.0: the names of the model's materials) the class comes off every material of each name too, and an
        IfcExternalReferenceRelationship left without materials is removed; ids may then be left out. With profiles (1.22.0) the
        same goes for every profile of each ProfileName."""
        system = str(op.get("system") or "").strip()
        if not system:
            raise DataspatiumError("system is required")
        code = str(op.get("code") or "").strip() or None
        name = str(op.get("name") or "").strip() or None
        code_attribute = "ItemReference" if self.m.schema == "IFC2X3" else "Identification"

        def matches(ref):
            if not ref.is_a("IfcClassificationReference"):
                return False
            source = ref.ReferencedSource
            for _ in range(16):
                if source is None or not source.is_a("IfcClassificationReference"):
                    break
                source = source.ReferencedSource
            if source is None or str(source.Name or "") != system:
                return False
            if code is not None:
                return str(getattr(ref, code_attribute, None) or "") == code
            return name is None or str(ref.Name or "") == name

        def associated(e):
            return [r for r in (getattr(e, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesClassification") and matches(r.RelatingClassification)]
        if op.get("ids") is None and op.get("materials") is None and op.get("profiles") is None:
            raise DataspatiumError("give ids (elements, types or the spatial structure), materials (the names of the model's materials), profiles (the names of its profiles) or a mix")
        removed = typed = 0
        for mat in self.classified_materials(op) + self.classified_profiles(op):
            for rel in [r for r in self.resource_references(mat) if matches(r.RelatingReference)]:
                ref = rel.RelatingReference
                rel.RelatedResourceObjects = [x for x in rel.RelatedResourceObjects if x != mat]
                if not rel.RelatedResourceObjects:
                    self.m.remove(rel)
                    self.drop_class(ref)
                removed += 1
                self._step_touched.add(mat.id())
        for e in (self.classifiable(op) if op.get("ids") is not None else []):
            rels = associated(e)
            if not rels:
                import ifcopenshell.util.element as el
                t = el.get_type(e) if not e.is_a("IfcTypeObject") else None
                if t is not None and associated(t):
                    typed += 1
                    self.note_once("%s has the class of %s through its type %r; take it off the type" % (self.element_label(e), system, _ifc_text(t.Name) or ""))
                continue
            for rel in rels:
                ref = rel.RelatingClassification
                rel.RelatedObjects = [x for x in rel.RelatedObjects if x != e]
                if not rel.RelatedObjects:
                    self.m.remove(rel)
                    self.drop_class(ref)
                removed += 1
            self.touch(e)
        if not removed and not typed:
            what = "the class %s" % code if code else "the class %r" % name if name else "a class"
            given = [w for w, k in (("materials", "materials"), ("profiles", "profiles")) if op.get(k) is not None]
            raise DataspatiumError("none of the %s has %s of %s" % (" or ".join(["elements"] + given), what, system))

    def op_assign(self, op):
        """A storey, a material or both for elements. The spatial structure (site, building, storey, space, zone) and the project take
        neither, and a type takes a material alone, since IFC contains only occurrences in a storey. A stair's material also goes to its flights and landings (decision F84 a), the
        parts create_stair makes without refs, unless the change set gives a part a material of its own, before or after; so the app's
        IDS Avfallshantering (AH-01) takes the stair in the same change set, and other materials on the parts come by their GlobalIds."""
        import ifcopenshell.api.material
        storey = self.storey(op["storey"]) if op.get("storey") else None
        material = op.get("material")
        if storey is None and not material:
            raise DataspatiumError("give a storey, a material or both")
        category = self.material_category(op, material)
        own = self._own_material
        elements = self.elements(op)
        for e in elements:
            label = "%s #%d %r" % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "")
            if self.spatial(e):
                raise DataspatiumError("%s is part of the spatial structure: it is neither contained in a storey nor given a material (a space belongs to its storey through IfcRelAggregates)" % label)
            if storey is not None and not e.is_a("IfcProduct"):
                raise DataspatiumError("%s is not a product: only an occurrence is contained in a storey; give a type a material alone" % label)
        if material:
            own.update(e.id() for e in elements)
        for e in elements:
            if storey is not None:
                self.contain(e, storey)
            if material:
                mat = self.named_material(str(material), category)  # the file's material of the name, or a new one
                for target in [e] + [p for p in self.stair_parts(e) if p.id() not in own]:
                    try:
                        ifcopenshell.api.material.unassign_material(self.m, products=[target])
                    except Exception:
                        pass
                    ifcopenshell.api.material.assign_material(self.m, products=[target], type="IfcMaterial", material=mat)
                    if target is not e:
                        self.touch(target)
            self.touch(e)

    MAX_DENSITY = 30000.0  # kg/m³, above the densest metal
    RESOURCE_FIELDS = ("library", "version", "date", "library_uri", "code", "name", "uri")

    def op_set_material(self, op):
        """Facts of materials the model has, by their name: the category (IfcMaterial.Category, one of MATERIAL_CATEGORIES; it
        replaces the one a material has), the density (Pset_MaterialCommon.MassDensity, kg/m³, in the file's unit of mass density)
        and the resource of a library the material stands for, such as a building product of a climate database. The resource is an
        IfcLibraryReference (Identification its code, Name its name, Location its address) related to the materials through an
        IfcExternalReferenceRelationship, and it replaces a material's reference of the same library. IFC4 relates the reference to
        an IfcLibraryInformation with the library's name, version, date and address. IFC 4.3 discourages IfcLibraryInformation for
        the convention of an address that names the version: there the library's name is the reference's Description, and the
        IfcLibraryInformation is written only when the reference's address does not name the library's version. IFC2X3 has neither
        the category nor a place for a material's references, which a note says; its density goes to IfcExtendedMaterialProperties.
        Every material of the name takes the facts; nothing is fetched, the facts come from the call. Since 1.36.0 `rename` gives the
        materials a new name (refused when another material has it) and `description` their IfcMaterial.Description (an empty text
        clears it; IFC2X3 has none, which a note says), so that a specification another program wrote into the name can move into
        the description."""
        name = str(op.get("material") or "").strip()
        if not name:
            raise DataspatiumError("material (the name of one of the model's materials) is required")
        category = str(op.get("category") or "").strip().lower() or None
        if category is not None and category not in self.MATERIAL_CATEGORIES:
            raise DataspatiumError("category must be one of %s, or null" % ", ".join(self.MATERIAL_CATEGORIES))
        density = op.get("density")
        if density is not None:
            density = self.number_of("density", density, "kg/m³")
            if not 0 < density <= self.MAX_DENSITY:
                raise DataspatiumError("density is kg/m³ above 0 and at most %g, not %g" % (self.MAX_DENSITY, density))
        resource = self.resource_of(op.get("resource"))
        rename, description = op.get("rename"), op.get("description")  # catalogue 1.32.0
        for key, value in (("rename", rename), ("description", description)):
            if value is not None and (not isinstance(value, str) or len(value) > self.IFC_TEXT or (key == "rename" and not value.strip())):
                raise DataspatiumError("%s is a text of %s to %d characters, or null" % (key, "1" if key == "rename" else "0", self.IFC_TEXT))
        rename = rename.strip() if rename is not None else None
        if category is None and density is None and resource is None and rename is None and description is None:
            raise DataspatiumError("give a category, a density, a resource, a new name, a description or more of them")
        materials = [x for x in self.m.by_type("IfcMaterial") if str(x.Name or "") == name]
        if not materials:
            names = sorted({str(x.Name) for x in self.m.by_type("IfcMaterial") if x.Name})
            raise DataspatiumError("the model has no material named %r; its materials are %s" % (name, ", ".join(names[:30]) or "none"))
        if rename is not None and rename != name and any(str(x.Name or "") == rename for x in self.m.by_type("IfcMaterial")):
            raise DataspatiumError("the model has a material named %r already; a material's name names one material" % rename)
        if description is not None and self.m.schema == "IFC2X3":
            self.note_once("IFC2X3's IfcMaterial has no Description, so the description of %s was left out" % name)
            description = None
        if self.m.schema == "IFC2X3":
            left = [w for w, v in (("the category", category), ("the resource", resource)) if v is not None]
            if left:
                self.note_once("IFC2X3 has no place for a material's category or references, so %s of %s %s left out"
                               % (" and ".join(left), name, "were" if len(left) > 1 else "was"))
            category = resource = None
        if density is not None:
            template, pset = self.property_template("Pset_MaterialCommon")
            values = self.checked_properties(template, pset, {"MassDensity": density / self.density_scale()})
        for mat in materials:
            if category is not None:
                mat.Category = category
            if density is not None:
                self.put_properties(mat, template, pset, values)
            if resource is not None:
                self.refer(mat, resource)
            if description is not None:
                mat.Description = description.strip() or None
            if rename is not None:
                mat.Name = rename
            self._step_touched.add(mat.id())  # the material is what the step changed

    def resource_of(self, given):
        """set_material's resource checked: None, or {library, name} with the optional version, date (YYYY-MM-DD), library_uri, code
        and uri, each a text or None."""
        if given is None:
            return None
        if not isinstance(given, dict):
            raise DataspatiumError("resource is an object {library, version, date, library_uri, code, name, uri}, or null")
        unknown = sorted(k for k in given if k not in self.RESOURCE_FIELDS)
        if unknown:
            raise DataspatiumError("resource has no field %s; its fields are %s" % (", ".join(unknown), ", ".join(self.RESOURCE_FIELDS)))
        out = {k: (str(given.get(k)).strip() or None) if given.get(k) is not None else None for k in self.RESOURCE_FIELDS}
        if not out["library"] or not out["name"]:
            raise DataspatiumError("a resource needs the library's name (library) and its own name (name)")
        date = out["date"]
        if date is not None and not (len(date) == 10 and date[4] == "-" and date[7] == "-" and date.replace("-", "").isdigit()):
            raise DataspatiumError("resource.date is a date, YYYY-MM-DD, not %r" % date)
        return out

    def density_scale(self):
        """The file's unit of mass density in kg/m³: 1 without a MASSDENSITYUNIT in the project's units (IFC's SI unit), else the
        product of its SI units with their prefixes; a unit converted from another (IfcConversionBasedUnit) is an error."""
        import ifcopenshell.util.unit
        project = next(iter(self.m.by_type("IfcProject")), None)
        units = getattr(getattr(project, "UnitsInContext", None), "Units", None) or ()
        unit = next((u for u in units if u.is_a("IfcDerivedUnit") and str(u.UnitType) == "MASSDENSITYUNIT"), None)
        if unit is None:
            return 1.0
        scale = 1.0
        for part in unit.Elements or ():
            named = part.Unit
            if not named.is_a("IfcSIUnit"):
                raise DataspatiumError("the project's unit of mass density is not made of SI units; set_material writes kg/m³ only in such a unit")
            factor = ifcopenshell.util.unit.get_prefix_multiplier(named.Prefix) if named.Prefix else 1.0
            if str(named.Name) == "GRAM":
                factor /= 1000.0
            scale *= factor ** part.Exponent
        return scale

    @staticmethod
    def library_info(ref):
        """The IfcLibraryInformation a library reference is of, or None: its ReferencedLibrary in IFC4 and IFC 4.3, and in IFC2X3, where
        the reference has neither, the information that lists it in LibraryReference (the inverse ReferenceIntoLibrary)."""
        info = getattr(ref, "ReferencedLibrary", None)
        if info is None:
            info = next(iter(getattr(ref, "ReferenceIntoLibrary", None) or ()), None)
        return info if info is not None and info.is_a("IfcLibraryInformation") else None

    @staticmethod
    def library_code(ref):
        """A library reference's identity in its library: Identification, ItemReference in IFC2X3."""
        return getattr(ref, "Identification", None) or getattr(ref, "ItemReference", None) or None

    def library_of(self, ref):
        """The name of the library a reference is of: its IfcLibraryInformation's, else its Description (IFC 4.3's form)."""
        info = self.library_info(ref)
        return str(info.Name or "") if info is not None else str(getattr(ref, "Description", None) or "")

    def refer(self, mat, r):
        """A material's reference to a library's resource (op_set_material), made or reused, in place of its other reference of the
        same library."""
        ref = self.library_reference(r)
        for rel in list(getattr(mat, "HasExternalReferences", None) or ()):
            old = rel.RelatingReference
            if old == ref or not old.is_a("IfcLibraryReference") or self.library_of(old) != r["library"]:
                continue
            rel.RelatedResourceObjects = [x for x in rel.RelatedResourceObjects if x != mat]
            if not rel.RelatedResourceObjects:
                self.m.remove(rel)
            self.drop_unused(old)
        rel = next((x for x in self.m.by_type("IfcExternalReferenceRelationship") if x.RelatingReference == ref), None)
        if rel is None:
            self.m.create_entity("IfcExternalReferenceRelationship", RelatingReference=ref, RelatedResourceObjects=[mat])
        elif mat not in rel.RelatedResourceObjects:
            rel.RelatedResourceObjects = list(rel.RelatedResourceObjects) + [mat]

    def library_reference(self, r):
        """The IfcLibraryReference of a library's entry ({library, version, date, library_uri, uri, code, name}), made or the
        model's own of the same library, code, address (and name, without a code) reused; with an IfcLibraryInformation for the
        version when the address does not name it, and always in IFC4 and IFC2X3, where IfcLibraryReference has no Description to
        name the library in. IFC2X3's reference has only Location, ItemReference (the code) and Name, and its IfcLibraryInformation
        (without a Location: the library's address is then the reference's when the entry has none of its own) lists its references
        in LibraryReference, its date an IfcCalendarDate."""
        x2 = self.m.schema == "IFC2X3"
        uri = r["uri"] or r["library_uri"]
        info_needed = self.m.schema in ("IFC4", "IFC2X3") or bool((r["version"] and r["version"] not in (uri or "")) or (r["date"] and not uri))
        when = (r["date"] + "T00:00:00") if r["date"] else None
        info = None
        if info_needed:
            info = next((x for x in self.m.by_type("IfcLibraryInformation") if str(x.Name or "") == r["library"]
                         and (x.Version or None) == r["version"] and (x2 or (x.Location or None) == r["library_uri"])), None)
            if x2 and when:
                y, mo, d = (int(v) for v in r["date"].split("-"))
                when = self.m.create_entity("IfcCalendarDate", DayComponent=d, MonthComponent=mo, YearComponent=y) if info is None or not info.VersionDate else None
            if info is None:
                if x2:
                    info = self.m.create_entity("IfcLibraryInformation", Name=r["library"], Version=r["version"], VersionDate=when)
                else:
                    info = self.m.create_entity("IfcLibraryInformation", Name=r["library"], Version=r["version"], VersionDate=when, Location=r["library_uri"])
            elif when and not info.VersionDate:
                info.VersionDate = when
        description = None if info is not None else r["library"]

        def same(x):
            return (self.library_of(x) == r["library"] and self.library_info(x) == info
                    and self.library_code(x) == r["code"] and (x.Location or None) == uri
                    and (r["code"] is not None or str(x.Name or "") == r["name"]))
        ref = next((x for x in self.m.by_type("IfcLibraryReference") if same(x)), None)
        if ref is None and x2:
            ref = self.m.create_entity("IfcLibraryReference", Location=uri, ItemReference=r["code"], Name=r["name"])
            info.LibraryReference = list(info.LibraryReference or ()) + [ref]
        elif ref is None:
            ref = self.m.create_entity("IfcLibraryReference", Location=uri, Identification=r["code"], Name=r["name"],
                                       Description=description, ReferencedLibrary=info)
        return ref

    def drop_unused(self, ref):
        """A library reference nothing uses any more, and then its IfcLibraryInformation when nothing uses that either (in IFC2X3 the
        information's own list of its references is no use, and its date goes with it)."""
        info = self.library_info(ref)
        listed = info is not None and getattr(info, "LibraryReference", None) is not None
        if self.m.get_total_inverses(ref) > (1 if listed else 0):
            return
        if listed:
            info.LibraryReference = [x for x in info.LibraryReference if x != ref] or None
        self.m.remove(ref)
        if info is not None and not self.m.get_total_inverses(info):
            date = info.VersionDate if info.VersionDate is not None and not isinstance(info.VersionDate, str) else None
            self.m.remove(info)
            if date is not None and not self.m.get_total_inverses(date):
                self.m.remove(date)

    def stair_parts(self, e):
        """The flights (IfcStairFlight, IfcRampFlight) and landings (IfcSlab LANDING) a stair or a ramp aggregates; none for
        anything else."""
        if not (e.is_a("IfcStair") or e.is_a("IfcRamp")):
            return []
        out = []
        for rel in getattr(e, "IsDecomposedBy", None) or []:
            for part in rel.RelatedObjects or []:
                if part.is_a("IfcStairFlight") or part.is_a("IfcRampFlight") or (part.is_a("IfcSlab") and str(getattr(part, "PredefinedType", "") or "") == "LANDING"):
                    out.append(part)
        return out

    def op_transform_elements(self, op):
        """Move elements by dx, dy, dz metres in their storey's plane (an opening's: its host's; without a storey the world's), turned
        into the frame each placement is relative to. A door or a window moves with its opening and an opening with its doors and
        windows (IfcRelFillsElement, IfcRelVoidsElement), and what is placed in another moved element follows it instead of moving
        twice. The site, the building and the storeys (IfcSpatialStructureElement other than IfcSpace) are refused: the site's place
        and the storeys' heights are the whole project's and change only by agreement. A placement's point is moved itself when nothing
        else uses it, else replaced, so that no point is left unused (bSI rule IFC106) and nothing else moves along; a moved wall's
        joins are undone and made anew where it meets other walls (unjoin, join_walls), and the spaces along it are fitted to the
        rooms the walls now enclose or noted (fit_spaces). An opening that moves without its wall must stay within the wall's body
        (opening_outside)."""
        dx, dy, dz = _cs_num(op, "dx", 0.0), _cs_num(op, "dy", 0.0), _cs_num(op, "dz", 0.0)
        if not (dx or dy or dz):
            raise DataspatiumError("dx, dy and dz are all zero: nothing would move")
        d = (self.u(dx), self.u(dy), self.u(dz))
        self.relocate(self.relocating(op, "moved", "move"), lambda e, plane: self.shift(e, plane, d), "move")

    def relocating(self, op, done, verb):
        """The elements of op with what goes along with each (with_fillings), each once, for transform_elements and rotate_elements:
        the site, the building and the storeys refused, and an element without a local placement to follow."""
        moved = []
        for e in self.elements(op):
            if e.is_a("IfcSpatialStructureElement") and not e.is_a("IfcSpace"):
                raise DataspatiumError("%s #%d %r is not %s: the site's place and the storeys' heights are the whole project's and change only by agreement with the person; %s the elements on it instead"
                                       % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "", done, verb))
            for x in self.with_fillings(e):
                if all(x.id() != y.id() for y in moved):
                    moved.append(x)
        for e in moved:
            if not self.movable(e):
                raise DataspatiumError("element %d has no local placement to %s" % (e.id(), verb))
        return moved

    def relocate(self, moved, place, verb):
        """Move the elements of relocating by place(e, plane), each that is not placed in another of them, in the absolute matrix of
        its plane (plane_of): a wall's joins undone first (unjoin, draw_out), so that join_walls makes them anew, and its spaces fitted
        afterwards (moving_wall, fit_spaces). An opening that moves without its wall must stay within the wall's body."""
        for e in moved:
            if not any(y.id() != e.id() and self.placed_in(e, y) for y in moved):
                if e.is_a("IfcWall"):
                    self.moving_wall(e)
                    self.unjoin(e)
                    for end in (0, 1):
                        self.draw_out(e, end)
                place(e, self.plane_of(e))
            self.touch(e)
            for rel in getattr(e, "VoidsElements", None) or ():
                self.touch(rel.RelatingBuildingElement)  # the host's net quantities
        hosts = {e.id() for e in moved}
        for o in (e for e in moved if e.is_a("IfcOpeningElement")):
            for wall in (r.RelatingBuildingElement for r in (getattr(o, "VoidsElements", None) or ())):
                if wall.id() in hosts:
                    continue
                why = self.opening_outside(o, wall)
                if why:
                    raise DataspatiumError("opening #%d %r would %s; move it within the wall with edit_element (offset, sill), or %s the wall with it"
                                           % (o.id(), _ifc_text(o.Name) or "", why, verb))
                self.slid.update(r.RelatedBuildingElement.id() for r in (getattr(o, "HasFillings", None) or ()))

    # -- turning, mirroring and copying (1.11.0, phase 4 of modelling)
    def op_rotate_elements(self, op):
        """Turn elements by angle degrees, counter-clockwise seen from above, about the vertical line through about ([x, y] metres in
        their storey's plane), as transform_elements moves them: a door or a window turns with its opening and its wall, what is
        placed in another turned element follows it, the spatial structure is refused, a turned wall is joined anew and the spaces
        along it fitted, and an opening that turns without its wall must stay within it (relocate). The placement is turned, so the
        shape stays the element's own."""
        angle = _cs_num(op, "angle", unit="degrees")
        if not math.isfinite(angle) or abs(math.remainder(angle, 360.0)) < 1e-9:
            raise DataspatiumError("angle is a whole turn: nothing would turn")
        about = _cs_xy(op.get("about"), "about")
        a, c = math.radians(angle), (self.u(about[0]), self.u(about[1]))
        self.relocate(self.relocating(op, "turned", "turn"), lambda e, plane: self.turn(e, plane, c, a), "turn")

    def turn(self, e, plane, centre, angle):
        """Turn e's placement (movable) by angle (radians, counter-clockwise) about the vertical line through centre, a point (file
        units) of the plane whose absolute matrix is `plane`, relative to the placement it is relative to."""
        cos, sin = math.cos(angle), math.sin(angle)
        cx, cy = centre
        t = [[cos, sin, 0.0], [-sin, cos, 0.0], [0.0, 0.0, 1.0], [cx - cos * cx + sin * cy, cy - sin * cx - cos * cy, 0.0]]
        pl = e.ObjectPlacement
        world = _cs_compose(plane, _cs_compose(t, _cs_compose(_cs_invert(plane), _cs_placement(pl))))
        self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(pl.PlacementRelTo)), world))

    def op_mirror_elements(self, op):
        """Mirror elements in place in the vertical plane through the line from start to end ([x, y] metres in their storey's plane).
        A wall of create_wall's form runs from the mirror image of its end to that of its start, so that its layers lie on the
        mirrored side, with its openings, doors and windows where their mirror images lie along it (edit_wall); a slab of
        create_slab's form and a space of create_spaces's form get their outlines mirrored. Doors and windows keep their types, whose
        shapes are not mirrored, so a door opens to the side its type gives, which a note says. Any other element is turned so that
        it lies as its mirror image would, its own shape not mirrored, with a note. A door, a window or an opening goes with its
        wall, and the spatial structure is refused. Walls are joined anew and the spaces along them fitted."""
        a = _cs_xy(op.get("start"), "start")
        b = _cs_xy(op.get("end"), "end")
        if math.dist(a, b) < 0.01:
            raise DataspatiumError("start and end of the mirror line are the same point")
        group = []
        for e in self.elements(op):
            if e.is_a("IfcSpatialStructureElement") and not e.is_a("IfcSpace"):
                raise DataspatiumError("%s #%d %r is not mirrored: the site's place and the storeys' heights are the whole project's and change only by agreement with the person; mirror the elements on it instead"
                                       % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or ""))
            for x in self.with_fillings(e):
                if all(x.id() != y.id() for y in group):
                    group.append(x)
        self.mirror_group(group, a, b)

    def mirror_group(self, group, a, b):
        """mirror_elements' work on a group of elements with what goes along with them (with_fillings), across the line from a to b
        (metres in the plane of the group's storey)."""
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        c2, s2 = ux * ux - uy * uy, 2.0 * ux * uy

        def mirrored(p):  # a point of the storey's plane in metres
            dx, dy = p[0] - a[0], p[1] - a[1]
            return (round(a[0] + c2 * dx + s2 * dy, 9), round(a[1] + s2 * dx - c2 * dy, 9))
        ax, ay = self.u(a[0]), self.u(a[1])
        reflection = [[c2, s2, 0.0], [s2, -c2, 0.0], [0.0, 0.0, 1.0], [ax - c2 * ax - s2 * ay, ay - s2 * ax + c2 * ay, 0.0]]  # file units
        ids = {e.id() for e in group}
        carried = list(group) + [f.RelatedBuildingElement for e in group for r in (getattr(e, "HasOpenings", None) or ())
                                 for f in (getattr(r.RelatedOpeningElement, "HasFillings", None) or ())]
        fills = {e.id(): (e, _cs_placement(e.ObjectPlacement)) for e in carried if (e.is_a("IfcDoor") or e.is_a("IfcWindow")) and self.movable(e)}
        for e in group:
            if e.is_a("IfcOpeningElement") or e.is_a("IfcDoor") or e.is_a("IfcWindow"):
                opening = e if e.is_a("IfcOpeningElement") else next((r.RelatingOpeningElement for r in (getattr(e, "FillsVoids", None) or ())), None)
                host = next((r.RelatingBuildingElement for r in (getattr(opening, "VoidsElements", None) or ())), None) if opening is not None else None
                if host is not None and host.id() not in ids:
                    raise DataspatiumError("%s is mirrored with its wall: give wall #%d too, or move it along the wall with edit_element (offset)" % (self.element_label(e), host.id()))
        for e in group:
            if any(y.id() != e.id() and self.placed_in(e, y) for y in group) or e.is_a("IfcOpeningElement") or e.is_a("IfcDoor") or e.is_a("IfcWindow"):
                continue  # it goes with its wall, or with what it is placed in
            if e.is_a("IfcWall"):
                f = self.wall_frame(e, quads=True)
                self.edit_wall(e, {"start": mirrored(f["end"]), "end": mirrored(f["start"])}, mirror=True)
            elif self.edit_kind(e) == "slab":
                holes = self.slab_holes(e)
                if self.sloping_slab(e):  # catalogue 1.34.0: its exact mirror image, placed in its frame's and its shape mirrored
                    plane, pl = self.plane_of(e), e.ObjectPlacement
                    R = _cs_compose(plane, _cs_compose(reflection, _cs_invert(plane)))
                    self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(pl.PlacementRelTo)), _cs_compose(R, _cs_compose(_cs_placement(pl), self.MIRROR_X))))
                    self.mirror_shape(e, 0.0)
                else:
                    f = self.slab_frame(e)
                    self.edit_slab(e, {"outline": [mirrored(p) for p in reversed(f["outline"])]})
                for h in holes:  # its openings where their mirror images lie (1.33.0)
                    h["plan"] = [mirrored(p) for p in reversed(h["plan"])]
                self.refit_slab_holes(e, holes)
            elif e.is_a("IfcSpace") and self.space_body(e) is not None and self.space_storey(e) is not None:
                self.mirror_space(e, _cs_placement(self.space_storey(e).ObjectPlacement), reflection)
            else:
                if not self.movable(e):
                    raise DataspatiumError("element %d has no local placement to mirror" % e.id())
                self.mirror_placement(e, self.plane_of(e), reflection)
                self.note_once("%s is turned to lie as its mirror image would; its own shape is not mirrored" % self.element_label(e))
            self.touch(e)
        # Since 1.36.0 a door or window of a type that states its hand becomes its exact mirror image with the type of the other
        # hand (give_hand); any other keeps its type and its shape, which goes with its wall.
        for e, before in fills.values():
            plane = self.plane_of(e)
            if self.give_hand(e, _cs_compose(plane, _cs_compose(reflection, _cs_invert(plane))), before):
                self.touch(e)
            else:
                self.note_once("doors and windows without a type that states a hand keep their types and shapes, which are not mirrored: such a "
                               "mirrored door opens to the side its type gives")

    def mirror_placement(self, e, plane, reflection):
        """Place e (movable, upright in its plane) where `reflection` (a matrix of the plane whose absolute matrix is `plane`) takes
        it, turned so that its x axis lies along the mirror image of its x axis; the frame stays right-handed."""
        pl = e.ObjectPlacement
        local = _cs_compose(_cs_invert(plane), _cs_placement(pl))
        if abs(local[2][2] - 1.0) > 1e-6:
            raise DataspatiumError("%s does not stand upright in its storey, so it cannot be mirrored" % self.element_label(e))
        x = _cs_unit(_cs_turn(reflection, local[0])[:2] + [0.0])
        if x is None:
            raise DataspatiumError("%s does not stand upright in its storey, so it cannot be mirrored" % self.element_label(e))
        world = _cs_compose(plane, [x, [-x[1], x[0], 0.0], [0.0, 0.0, 1.0], _cs_at(reflection, local[3])])
        self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(pl.PlacementRelTo)), world))

    def mirror_space(self, space, storey, reflection):
        """Mirror a space of create_spaces's form (space_body) in its storey (absolute matrix `storey`): every corner of its profile
        taken through `reflection` in the profile's own plane, the order reversed so that the outline keeps its sense."""
        item, frame = self.space_body(space)
        m = _cs_compose(_cs_invert(frame), _cs_compose(storey, _cs_compose(reflection, _cs_compose(_cs_invert(storey), frame))))
        profile = self.own(item, "SweptArea")

        def turned(curve):
            pts = [[float(c) for c in p.Coordinates][:2] for p in curve.Points]
            if len(pts) > 3 and math.dist(pts[0], pts[-1]) < 1e-9:
                pts = pts[:-1]
            return self.closed([tuple(round(v, 9) for v in _cs_at(m, (x, y, 0.0))[:2]) for x, y in reversed(pts)])
        old = [profile.OuterCurve] + list(getattr(profile, "InnerCurves", None) or ())  # IfcArbitraryClosedProfileDef has none (1.35.0)
        profile.OuterCurve = turned(old[0])
        if len(old) > 1:
            profile.InnerCurves = [turned(c) for c in old[1:]]
        for c in old:
            self.drop(c)

    def op_copy_elements(self, op):
        """Copy elements (ids or refs) by dx, dy, dz metres in their storey's plane, as transform_elements would move them: each copy
        with new GlobalIds, its own placement, shape, property sets and material usage, the same type, storey, groups and classes
        (IfcOpenShell's copy_class, copy_product). A wall is copied with its openings, doors and windows, a whole (a roof, a stair,
        a curtain wall) with its parts, a door or window with its opening in the same wall, where it must stay within the wall; a
        space is copied too. Connections are not copied: walls are joined anew where they meet (join_walls) and spaces get their
        boundaries anew. The spatial structure, types and anything but a product are refused. Each element given gets a ref to its
        copy, in the order given; what is copied with it is listed as created too. Since 1.33.0 the copies can be turned by angle
        degrees, counter-clockwise seen from above, about the vertical line through about ([x, y] metres in the storey's plane), as
        rotate_elements turns, before they are moved by dx, dy, dz; a whole turn turns nothing."""
        dx, dy, dz = _cs_num(op, "dx", 0.0), _cs_num(op, "dy", 0.0), _cs_num(op, "dz", 0.0)
        angle = _cs_num(op, "angle", 0.0, unit="degrees")
        if not math.isfinite(angle):
            raise DataspatiumError("angle is not a number of degrees")
        turns = abs(math.remainder(angle, 360.0)) >= 1e-9
        if op.get("about") is not None:
            about = _cs_xy(op.get("about"), "about")
        elif turns:
            raise DataspatiumError("about is missing: the copies turn about the vertical line through a point [x, y] (metres) in the storey's plane")
        given, group = [], []
        for e in self.elements(op):
            if not e.is_a("IfcProduct") or (e.is_a("IfcSpatialStructureElement") and not e.is_a("IfcSpace")) or e.is_a("IfcSpatialZone") or e.is_a("IfcAnnotation") or e.is_a("IfcGrid"):
                raise DataspatiumError("%s #%d %r is not copied: copy_elements copies elements and spaces, not the site, the building, the storeys, grids or types"
                                       % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or ""))
            if all(e.id() != y.id() for y in given):
                given.append(e)
            for x in self.with_fillings(e):
                if all(x.id() != y.id() for y in group):
                    group.append(x)
        ids = {e.id() for e in group}
        # What is placed in another one copied, and a door or a window of an opening copied, is copied with it.
        tops = [e for e in group if not any(y.id() != e.id() and self.placed_in(e, y) for y in group)
                and not any(r.RelatingOpeningElement.id() in ids for r in (getattr(e, "FillsVoids", None) or ()))]
        for e in group:
            if not self.movable(e):
                raise DataspatiumError("element %d has no local placement to copy" % e.id())
        if not (dx or dy or dz or turns):
            self.note_once("the copies lie where the elements they were copied from lie: move or mirror them next")
        d = (self.u(dx), self.u(dy), self.u(dz))
        top, copies = int(self.m.get_max_id() or 0), {}
        for e in tops:
            self.copy_product(e, copies)
        self.owner_copies(top)
        if dx or dy or dz or turns:
            made = list(copies.values())
            for new in made:
                if not any(y.id() != new.id() and self.placed_in(new, y) for y in made):
                    if turns:
                        self.turn(new, self.plane_of(new), (self.u(about[0]), self.u(about[1])), math.radians(angle))
                    if dx or dy or dz:
                        self.shift(new, self.plane_of(new), d)
        for e in given:
            new = copies.get(e.id())
            if new is not None:
                self.register(new, self.space_storey(new) if new.is_a("IfcSpace") else self.container(new))
        known = {r["id"] for r in self.created}
        for x in self.m.by_type("IfcProduct"):
            if x.id() > top and x.id() not in known:
                self.register(x, self.container(x), ref=False)
        for new in copies.values():
            if new.is_a("IfcWall"):
                for end in (0, 1):
                    self.draw_out(new, end)  # its ends reach its axis's again, and join_walls joins it where it meets other walls
        for e in tops:
            new = copies[e.id()]
            if new.is_a("IfcOpeningElement"):
                for wall in (r.RelatingBuildingElement for r in (getattr(new, "VoidsElements", None) or ())):
                    why = self.opening_outside(new, wall)
                    if why:
                        raise DataspatiumError("the copy of opening #%d %r would %s; copy it to a place within the wall, or copy the wall with it"
                                               % (e.id(), _ifc_text(e.Name) or "", why))
                    self.touch(wall)  # the host's net quantities

    OWNER_CLASSES = ("IfcOwnerHistory", "IfcPersonAndOrganization", "IfcPerson", "IfcApplication", "IfcOrganization", "IfcActorRole", "IfcAddress")

    def owner_copies(self, top):
        """The owner histories made after the instance `top` that the core did not make: those copy_class and copy_deep copied with a
        copy's property and quantity sets (in every schema, with copies of their user and application), those IfcOpenShell's API
        made, and those a library's type brought along. What they own gets the change set's owner history instead (self.owner, none
        when the model has none), and they and the people, organisations and applications made with them that nothing uses any
        more are removed, so that the file keeps one IfcApplication (IfcApplication's UR1 and UR2) and no personal data comes in
        with a copy. Every step ends with it (apply_all), and the library steps call it themselves (1.34.0)."""
        made = [h for h in self.m.by_type("IfcOwnerHistory") if h.id() > top]
        if not made:
            return
        for h in made:
            for x in list(self.m.get_inverse(h)):
                if x.is_a("IfcRoot") and x.OwnerHistory == h:
                    x.OwnerHistory = self.owner
        for cls in self.OWNER_CLASSES:
            for e in [x for x in self.m.by_type(cls) if x.id() > top]:
                if not self.m.get_total_inverses(e):
                    self.m.remove(e)

    def copy_product(self, e, copies):
        """A copy of the product e (copy_class) with a copy of its shape (copy_deep, sharing the contexts and the types' maps), in
        copies by e's id: the openings it holds that are filled (copy_class copies the others), with their doors and windows, and the
        parts it aggregates, are copied with it and placed in the copy where they were placed in e. The connections copy_class gave
        the copy (space boundaries, coverings, path connections) are removed, so that the app makes them anew where they hold."""
        import ifcopenshell.guid
        import ifcopenshell.util.element as el
        top = int(self.m.get_max_id() or 0)
        new = self.copy_class(e)
        copies[e.id()] = new
        whole = next((r for r in (getattr(e, "Decomposes", None) or ()) if r.is_a("IfcRelAggregates")), None)
        if whole is not None and self.whole_of(new) is None and not getattr(new, "ContainedInStructure", None):
            whole.RelatedObjects = list(whole.RelatedObjects) + [new]  # a part's copy is a part of its whole, as copy_class makes it
        if getattr(e, "Representation", None) is not None:
            new.Representation = el.copy_deep(self.m, e.Representation, exclude=["IfcGeometricRepresentationContext", "IfcRepresentationMap"])
            self.share_profiles(e.Representation, new.Representation)
        for rel in list(self.m.get_inverse(new)):
            if rel.id() > top and rel.is_a("IfcRelConnects") and not any(rel.is_a(c) for c in ("IfcRelContainedInSpatialStructure", "IfcRelReferencedInSpatialStructure", "IfcRelFillsElement", "IfcRelVoidsElement")):
                self.m.remove(rel)
        here = getattr(e, "ObjectPlacement", None)

        def follow(x, nx):  # a copy placed in what x was placed in: the copy of e
            if here is not None and getattr(x, "ObjectPlacement", None) is not None and x.ObjectPlacement.is_a("IfcLocalPlacement") \
                    and x.ObjectPlacement.PlacementRelTo == here and nx.ObjectPlacement is not None:
                nx.ObjectPlacement.PlacementRelTo = new.ObjectPlacement
        for rel in list(getattr(e, "HasOpenings", None) or ()):
            o = rel.RelatedOpeningElement
            if not (o.is_a("IfcOpeningElement") and getattr(o, "HasFillings", None)):
                continue  # copy_class copied it
            no = self.copy_product(o, copies)
            for vr in getattr(no, "VoidsElements", None) or ():
                vr.RelatingBuildingElement = new
            follow(o, no)
        for fr in list(getattr(e, "HasFillings", None) or ()):  # an opening's doors and windows
            f = fr.RelatedBuildingElement
            nf = self.copy_product(f, copies)
            follow(f, nf)
            self.m.create_entity("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingOpeningElement=new, RelatedBuildingElement=nf)
        for rel in list(getattr(e, "IsDecomposedBy", None) or ()):
            if not rel.is_a("IfcRelAggregates"):
                continue
            parts = []
            for p in list(rel.RelatedObjects):
                if not p.is_a("IfcProduct"):
                    continue
                np_ = self.copy_product(p, copies)
                rel.RelatedObjects = [x for x in rel.RelatedObjects if x != np_]  # copy_class put it in e's whole too
                follow(p, np_)
                parts.append(np_)
            if parts:
                self.m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingObject=new, RelatedObjects=parts)
        return new

    def copy_class(self, e):
        """IfcOpenShell's copy_class of e, with the model's get_inverse giving its relationships in the order of their ids while it
        runs (1.35.0): copy_class copies them as it meets them, and a set's own order is not the same from one run to the next, so
        the copies' derived GlobalIds would not be either."""
        import ifcopenshell.api.root
        m = self.m
        inverse = m.get_inverse

        def ordered(*args, **kwargs):
            got = inverse(*args, **kwargs)
            return dict.fromkeys(sorted(got, key=lambda x: x.id())).keys() if isinstance(got, (set, frozenset)) else got
        m.get_inverse = ordered
        try:
            copy = ifcopenshell.api.root.copy_class(m, product=e)
        finally:
            del m.get_inverse
        self.unshare_drawings(copy)
        self.share_phases(e, copy)
        return copy

    def share_phases(self, e, copy):
        """A copy of a product is in the phases its original is in (1.39.0), as it has its status: copy_class copies no
        IfcRelAssignsToProcess."""
        for r in list(getattr(e, "HasAssignments", None) or ()):
            if r.is_a("IfcRelAssignsToProcess") and r.RelatingProcess.is_a("IfcTask") and copy not in r.RelatedObjects:
                r.RelatedObjects = list(r.RelatedObjects) + [copy]

    def unshare_drawings(self, copy):
        """A copy is no member of the drawings its original is a member of, and no label of theirs names it (1.37.0): a drawing shows
        the elements given to it, which copy_class would otherwise add to."""
        for r in list(self.m.get_inverse(copy)):
            if r.is_a("IfcRelAssignsToGroup") and str(r.RelatingGroup.ObjectType or "").upper() == self.DRAWING and copy in r.RelatedObjects:
                left = [o for o in r.RelatedObjects if o != copy]
                if left:
                    r.RelatedObjects = left
                else:
                    self.m.remove(r)
            elif r.is_a("IfcRelAssignsToProduct") and r.RelatingProduct == copy and r.RelatedObjects and all(self.of_drawing(o) for o in r.RelatedObjects):
                self.m.remove(r)

    def share_profiles(self, old, new):
        """A copied shape (1.31.0) swept from the original's profile where a material profile set holds that profile, as the body of an
        element with an IfcMaterialProfileSetUsage is (IFC 4.3), instead of the copy copy_deep made of it."""
        for ro, rn in zip(old.Representations, new.Representations):
            for io, inew in zip(ro.Items, rn.Items):
                if io.is_a("IfcSweptAreaSolid") and inew.is_a("IfcSweptAreaSolid") and inew.SweptArea != io.SweptArea \
                        and any(x.is_a("IfcMaterialProfile") for x in self.m.get_inverse(io.SweptArea)):
                    copied, inew.SweptArea = inew.SweptArea, io.SweptArea
                    self.drop(copied)

    # -- moving and changing in place: placements, points and items that only the element uses
    @staticmethod
    def movable(e):
        """Whether an element has a local placement of a 3D axis placement relative to one the app can follow."""
        pl = getattr(e, "ObjectPlacement", None)
        return (pl is not None and pl.is_a("IfcLocalPlacement") and pl.RelativePlacement is not None and pl.RelativePlacement.is_a("IfcAxis2Placement3D")
                and _cs_placement(pl.PlacementRelTo) is not None)

    @staticmethod
    def with_fillings(e):
        """An element with what moves along with it: a door or a window with its opening and the opening's other doors and windows, an
        opening with its doors and windows; any other element alone."""
        openings = [r.RelatingOpeningElement for r in (getattr(e, "FillsVoids", None) or ())]
        if e.is_a("IfcOpeningElement"):
            openings.append(e)
        if not openings:
            return [e]
        out = []
        for o in openings:
            for x in [o] + [r.RelatedBuildingElement for r in (getattr(o, "HasFillings", None) or ())]:
                if all(x.id() != y.id() for y in out):
                    out.append(x)
        return out

    @staticmethod
    def placed_in(e, other):
        """Whether the placement of e is relative, directly or through others, to the placement of the element `other`."""
        target = getattr(other, "ObjectPlacement", None)
        p = getattr(e, "ObjectPlacement", None)
        for _ in range(64):
            p = p.PlacementRelTo if p is not None and p.is_a("IfcLocalPlacement") else None
            if p is None or target is None:
                return False
            if p.id() == target.id():
                return True
        return False

    def plane_of(self, e):
        """The absolute matrix of the plane a displacement of e is given in: its storey's (its container's), for an opening its host's,
        else the world's."""
        c = self.container(e)
        if c is None:
            host = next((r.RelatingBuildingElement for r in (getattr(e, "VoidsElements", None) or ())), None)
            c = self.container(host) if host is not None else None
        m = _cs_placement(getattr(c, "ObjectPlacement", None)) if c is not None else None
        return m if m is not None else _cs_axes(None)

    def shift(self, e, plane, d):
        """Move e's placement (movable) by d, a displacement in file units in the frame of the absolute matrix `plane`, turned into the
        frame its placement is relative to."""
        pl = e.ObjectPlacement
        local = _cs_turn(_cs_invert(_cs_placement(pl.PlacementRelTo)), _cs_turn(plane, d))
        pos = self.own(pl, "RelativePlacement")
        c = ([float(v) for v in pos.Location.Coordinates] + [0.0, 0.0, 0.0])[:3]
        self.set_point(pos, "Location", [round(a + b, 9) for a, b in zip(c, local)])

    def own(self, owner, attribute):
        """The instance in owner's `attribute`, copied first when anything else uses it too, so that a change to it changes owner alone."""
        inst = getattr(owner, attribute)
        if inst is not None and self.m.get_total_inverses(inst) > 1:
            import ifcopenshell.util.element
            inst = ifcopenshell.util.element.copy(self.m, inst)
            setattr(owner, attribute, inst)
        return inst

    def set_point(self, owner, attribute, coords):
        """Set the IfcCartesianPoint in owner's `attribute` to coords (file units): the point itself when nothing else uses it, else a
        new one, so that no point is left unused (bSI rule IFC106) and nothing else moves with it."""
        p = getattr(owner, attribute)
        coords = [float(c) for c in coords]
        if p is not None and p.is_a("IfcCartesianPoint") and len(p.Coordinates) == len(coords) and self.m.get_total_inverses(p) == 1:
            p.Coordinates = coords
        else:
            setattr(owner, attribute, self.point(*coords))

    def set_direction(self, owner, attribute, ratios, default=None):
        """Set the IfcDirection in owner's `attribute` to ratios like set_point; an attribute left out stays out while the ratios are its
        default (None: it is always written)."""
        d = getattr(owner, attribute)
        ratios = [float(c) for c in ratios]
        now = [float(c) for c in d.DirectionRatios] if d is not None else (list(default) if default is not None else None)
        if now is not None and len(now) == len(ratios) and all(abs(a - b) < 1e-12 for a, b in zip(now, ratios)):
            return
        if d is not None and len(d.DirectionRatios) == len(ratios) and self.m.get_total_inverses(d) == 1:
            d.DirectionRatios = ratios
        else:
            setattr(owner, attribute, self.direction(*ratios))

    def drop(self, inst, keep=()):
        """Remove an instance that nothing uses any more, with what only it uses (remove_deep2), so that no resource is left without a
        rooted entity (bSI rule IFC106); what keep names stays, such as a representation context that drop_context looks at."""
        if inst is not None and self.m.get_total_inverses(inst) == 0:
            import ifcopenshell.util.element
            ifcopenshell.util.element.remove_deep2(self.m, inst, do_not_delete=set(keep))

    def replace_item(self, rep, old, new):
        """Put the representation item new in old's place in rep, with old's styles and presentation layers, and drop old."""
        rep.Items = [new if i.id() == old.id() else i for i in (rep.Items or ())]
        for r in list(self.m.get_inverse(old)):
            if r.is_a("IfcStyledItem"):
                r.Item = new
            elif r.is_a("IfcPresentationLayerAssignment"):
                r.AssignedItems = [new if i.id() == old.id() else i for i in (r.AssignedItems or ())]
        self.drop(old)

    # -- joins undone, for walls that change or move
    def path_joins(self, w):
        """A wall's IfcRelConnectsPathElements with other walls: (relationship, the wall's connection type, the other wall, its type)."""
        out = []
        for attribute, mine, theirs in (("ConnectedTo", "Relating", "Related"), ("ConnectedFrom", "Related", "Relating")):
            for rel in getattr(w, attribute, None) or ():
                other = getattr(rel, theirs + "Element", None) if rel.is_a("IfcRelConnectsPathElements") else None
                if other is not None and other.is_a("IfcWall"):
                    out.append((rel, getattr(rel, mine + "ConnectionType", None), other, getattr(rel, theirs + "ConnectionType", None)))
        return out

    def unjoin(self, wall):
        """Undo a wall's joins before its axis or thickness changes or it moves, so that join_walls makes them anew where the walls still
        meet (rejoin): every IfcRelConnectsPathElements between it and another wall goes, and where the other wall joined it with an end
        (ATSTART or ATEND), that end's other joins go as well and its body reaches its axis's end again (draw_out)."""
        todo, seen = [(wall, None)], set()
        while todo:
            w, end = todo.pop()
            if (w.id(), end) in seen:
                continue
            seen.add((w.id(), end))
            self.rejoin.add(w.id())
            for rel, mine, other, theirs in self.path_joins(w):
                if end is not None and mine != self.end_type(end):
                    continue
                self.m.remove(rel)
                if theirs in ("ATSTART", "ATEND"):
                    todo.append((other, 0 if theirs == "ATSTART" else 1))
            if end is not None:
                self.draw_out(w, end)

    def draw_out(self, w, end):
        """Let the end of a wall's body (0 on its axis's start's side, 1 on its end's) reach its axis's end again, as before a join cut
        it; nothing for a body of another form than create_wall's."""
        j = self.join_wall(w, False)
        if j is not None and j["box"] is not None and self.cut_end(j, end, j["a"] if end == 0 else j["b"]):
            self.touch(w)

    def moving_wall(self, wall):
        """Keep a wall's axis in the world's plan (metres) and its thickness as they were before the change set first moved or resized
        it, for fit_spaces."""
        if wall.id() not in self.moved:
            try:
                self.moved[wall.id()] = (_topo_axis(wall, self.scale), _topo_thickness(wall, self.scale))
            except Exception:
                self.moved[wall.id()] = (None, None)

    def opening_outside(self, opening, wall):
        """How an opening of create_opening's form (opening_box) reaches out of its wall's body of create_wall's form (wall_box): past
        its ends, above its top or below its base, or off its thickness; None when it lies within, or when either is of another form."""
        body, item = self.wall_box(wall), self.wall_box(opening)
        box = self.opening_box(opening, wall) if body is not None and item is not None else None
        if box is None:
            return None
        s, tol, p, q = self.scale, self.u(0.001), body.SweptArea, item.SweptArea
        cx, cy = [float(c) for c in p.Position.Location.Coordinates][:2]
        x0, x1, z0 = cx - float(p.XDim) / 2.0, cx + float(p.XDim) / 2.0, _cs_axes(body.Position)[3][2]
        rel = _cs_compose(_cs_invert(_cs_placement(wall.ObjectPlacement)), _cs_placement(opening.ObjectPlacement))
        oy = rel[3][1] + float(q.Position.Location.Coordinates[1])
        label = "wall #%d %r" % (wall.id(), _ifc_text(wall.Name) or "")
        if box[0] < x0 - tol or box[1] > x1 + tol:
            return "reach past the ends of %s (%.4g to %.4g m along it, whose body runs from %.4g to %.4g m)" % (label, box[0] * s, box[1] * s, x0 * s, x1 * s)
        if box[2] < z0 - tol or box[3] > z0 + float(body.Depth) + tol:
            return "reach above or below %s (%.4g to %.4g m up in a body from %.4g to %.4g m)" % (label, box[2] * s, box[3] * s, z0 * s, (z0 + float(body.Depth)) * s)
        low, high = oy - float(q.YDim) / 2.0 > cy - float(p.YDim) / 2.0 + tol, oy + float(q.YDim) / 2.0 < cy + float(p.YDim) / 2.0 - tol
        if self.is_recess(opening) and low and high:
            return "no longer reach a face of %s, %.4g m off its axis" % (label, (oy - cy) * s)
        if not self.is_recess(opening) and (low or high):
            return "no longer go through %s, %.4g m off its axis" % (label, (oy - cy) * s)
        return None

    def check_openings(self):
        """After the joins: a note for each opening of the walls whose joins the change set undid that a join's cut leaves reaching out
        of its wall's body (opening_outside)."""
        for i in sorted(self.rejoin):
            try:
                wall = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            for o in (r.RelatedOpeningElement for r in (getattr(wall, "HasOpenings", None) or ())):
                why = self.opening_outside(o, wall)
                if why:
                    self.note_once("opening %s would %s now that the wall is joined; move it with edit_element (offset, width), or ask the person"
                                   % (self.element_label(o), why))

    # -- the spaces along walls that moved (the room code of create_spaces, on the topology after the change set)
    def fit_spaces(self):
        """After the joins: the spaces along the walls the change set moved or resized in the plan (self.moved), per storey
        (fit_storey), and the spaces along the walls in which doors and windows moved (refill)."""
        storeys = {}
        for i, (axis, thickness) in sorted(self.moved.items()):
            try:
                w = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            new, now = _topo_axis(w, self.scale), _topo_thickness(w, self.scale)
            if not axis or not new:
                if getattr(w, "ProvidesBoundaries", None):
                    self.note_once("wall %s bounds spaces whose outlines stay as they were: the app cannot follow its axis" % self.element_label(w))
                continue
            shifted = len(axis) != len(new) or any(math.dist(a, b) > 1e-6 for a, b in zip(axis, new))
            resized = abs(float(now or 0.0) - float(thickness or 0.0)) > 1e-9
            s = self.container(w)
            if (shifted or resized) and s is not None and s.is_a("IfcBuildingStorey"):
                storeys.setdefault(s.id(), (s, {}))[1][w.id()] = (axis, new, resized)
        for s, walls in storeys.values():
            self.fit_storey(s, walls)
        done = {i for _, walls in storeys.values() for i in walls}
        for i in sorted(self.slid):
            try:
                f = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            self.refill(f, done)

    def fit_storey(self, s, walls):
        """The spaces of storey s along its walls that moved, walls {id: (old axis, new axis, resized)}: a space their old or new axis
        runs along, or that a boundary relates to one of them, is fitted to the room the walls now enclose, as create_spaces makes it
        (fit_space), when it is drawn as create_spaces draws it (space_body), no other such space overlaps the same room most, and
        its outline differs from the room only within the topology's tolerance of the walls' old and new axes; else it keeps its
        outline and quantities with a note saying why, and loses its boundaries to the moved walls that no longer run along it
        (loosen)."""
        from shapely.geometry import LineString, MultiPoint, Polygon
        from shapely.ops import unary_union
        spaces = [o for rel in (getattr(s, "IsDecomposedBy", None) or ()) for o in (rel.RelatedObjects or ()) if o.is_a("IfcSpace")]
        topo = next((t for t in _ifc_topology(self.m, storeys={_ifc_text(s.Name)}, shapes=True) if t["_storey"].id() == s.id()), None) if spaces else None
        if topo is None:
            return
        tol = topo["tolerance"]
        meets = 2.0 * tol + 0.01  # as in _topo_plan: a wall that only meets an edge runs at most 2 * tol along it
        lines = {i: (LineString(old), LineString(new)) for i, (old, new, _) in walls.items()}
        zone = unary_union([MultiPoint(list(old) + list(new)).convex_hull.buffer(tol) for old, new, _ in walls.values()])
        affected = []
        for p in spaces:
            outline = self.space_outline(p)
            bounded = {b.RelatedBuildingElement.id() for b in (getattr(p, "BoundedBy", None) or ()) if getattr(b, "RelatedBuildingElement", None) is not None}
            edge = outline.boundary.buffer(tol) if outline is not None else None
            if bounded & set(walls) or (edge is not None and any(self.runs_along(x, edge, meets) for pair in lines.values() for x in pair)):
                affected.append((p, outline))
        rooms = topo["rooms"]
        ctx = self.bound_context()
        best = {}
        for p, outline in affected:
            top = max(((outline.intersection(r["polygon"]).area, k) for k, r in enumerate(rooms)), default=(0.0, None)) if outline is not None else (0.0, None)
            best[p.id()] = top[1] if top[0] > 1e-6 else None
        for p, outline in affected:
            k, body = best[p.id()], self.space_body(p)
            others = [q for q, _ in affected if k is not None and q.id() != p.id() and best[q.id()] == k]
            why = None
            if body is None or outline is None:
                why = "it is not drawn as create_spaces draws it"
            elif k is None:
                why = "the walls no longer enclose a room there"
            elif others:
                why = "it now lies in one room with space %s" % ", ".join(self.element_label(q) for q in others)
            else:
                prism = self.prism_of(p)
                rooms[k]["inside"] = self.room_inside(rooms[k], s, ctx, prism[1], prism[2]) if prism is not None else rooms[k]["polygon"]
                # drawn to the walls' faces (1.33.0) or, as before, to their axes
                if all(outline.symmetric_difference(Polygon(x.exterior)).difference(zone).area > 1e-4 for x in (rooms[k]["inside"], rooms[k]["polygon"])):
                    why = "its outline does not follow the walls' faces where they stayed, as create_spaces draws it"
            if why is None:
                self.fit_space(p, body, outline, rooms[k], topo, any(walls[i][2] for i in rooms[k]["walls"] if i in walls))
            else:
                self.loosen(p, outline, walls, lines, tol, meets, why)

    @staticmethod
    def runs_along(line, zone, meets):
        """Whether a wall's axis (shapely) runs within zone, the buffer of a space's edge, for more than meets metres in one piece; a
        wall that crosses the edge, or only meets it, does not."""
        part = line.intersection(zone)
        return max([g.length for g in getattr(part, "geoms", [part])] or [0.0]) > meets

    def space_body(self, space):
        """(the extruded solid, the absolute matrix of its profile's plane) of a space drawn as create_spaces draws it: one
        IfcExtrudedAreaSolid of an arbitrary closed profile of polylines (holes too), extruded straight up in an upright frame; else
        None."""
        rep = getattr(space, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        if len(items) != 1 or not items[0].is_a("IfcExtrudedAreaSolid") or len(getattr(rep, "ShapeOfProduct", None) or ()) > 1:
            return None
        item, m = items[0], _cs_placement(getattr(space, "ObjectPlacement", None))
        p, d = item.SweptArea, _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
        curves = [getattr(p, "OuterCurve", None)] + list(getattr(p, "InnerCurves", None) or ())
        if not p.is_a("IfcArbitraryClosedProfileDef") or any(c is None or not c.is_a("IfcPolyline") for c in curves) or m is None or d is None:
            return None
        frame = _cs_compose(m, _cs_axes(item.Position))
        return (item, frame) if abs(d[2] - 1.0) < 1e-9 and abs(frame[2][2] - 1.0) < 1e-6 else None

    def room_profile(self, frame, poly, name=None):
        """A room's outline (shapely, metres in the world's plan) as an arbitrary closed profile, with its holes as voids, in the plane
        of the absolute matrix `frame`, as make_space draws it."""
        back = _cs_invert(frame)

        def curve(ring):
            return self.closed([_cs_at(back, (c[0] / self.scale, c[1] / self.scale, frame[3][2]))[:2] for c in ring.coords])
        if poly.interiors:
            return self.m.createIfcArbitraryProfileDefWithVoids("AREA", name, curve(poly.exterior), [curve(r) for r in poly.interiors])
        return self.m.createIfcArbitraryClosedProfileDef("AREA", name, curve(poly.exterior))

    @staticmethod
    def space_values(room, height):
        """Qto_SpaceBaseQuantities of a room `height` metres high, in metres, for space_quantities and write_qto: measured on its
        outline inside the walls' faces (room["inside"], room_inside; since 1.33.0, B-145), as IFC defines a space's quantities, so
        that the gross and the net floor area are the same (no columns or other elements inside are taken off)."""
        poly = room["inside"]
        return {"Height": ("length", height), "GrossPerimeter": ("length", poly.length), "GrossFloorArea": ("area", poly.area),
                "NetFloorArea": ("area", poly.area), "GrossVolume": ("volume", poly.area * height), "NetVolume": ("volume", poly.area * height)}

    def fit_space(self, space, body, outline, room, topo, resized):
        """A space fitted to its room: its profile drawn anew when its outline differs (with a note), its boundaries made anew when they
        differ (rebound), and its quantities when either changed or a wall along it changed its thickness; the space keeps its
        GlobalId, its height and everything else."""
        item, frame = body
        poly = room["inside"]
        from shapely.geometry import Polygon
        reshaped = outline.symmetric_difference(Polygon(poly.exterior)).area > 1e-4 or bool(poly.interiors) != bool(getattr(item.SweptArea, "InnerCurves", None))
        if reshaped:
            old = item.SweptArea
            item.SweptArea = self.room_profile(frame, poly, old.ProfileName)
            self.drop(old)
            self.notes.append("space %s was fitted to the room its walls now enclose: %.2f m² instead of %.2f m²" % (self.element_label(space), poly.area, outline.area))
        if self.rebound(space, room, topo, reshaped) or reshaped or resized:
            self.write_qto(space, "Qto_SpaceBaseQuantities", self.space_values(room, float(item.Depth) * self.scale))
            self.touch(space)

    @staticmethod
    def bounds_wall(b):
        """Whether a space boundary relates its space to a wall, a door or a window, as create_spaces makes them."""
        e = getattr(b, "RelatedBuildingElement", None) if b.is_a("IfcRelSpaceBoundary") else None
        return e is not None and (e.is_a("IfcWall") or e.is_a("IfcDoor") or e.is_a("IfcWindow"))

    def unbound(self, b):
        """Remove a space boundary with its connection geometry, when nothing else uses that (the one definition: the boundaries
        after a move and the faces of the space boundaries both use it)."""
        geometry = getattr(b, "ConnectionGeometry", None)
        self.m.remove(b)
        self.drop(geometry)

    def rebound(self, space, room, topo, force=False):
        """A fitted space's boundaries to walls, doors and windows as create_spaces makes them: to the room's walls (external where the
        topology finds the wall external) and to the doors and windows in them whose middle stands on the room's edge. Made anew when
        they differ from the space's (or with force), and then True."""
        external = {x["wall"] for x in topo["external"]}
        want = []
        for wall in (self.m.by_id(i) for i in room["walls"]):
            want.append((wall, wall.id() in external))
            for f in self.fillings(wall):
                mid = self.plan_point(f, float(getattr(f, "OverallWidth", None) or 0.0) / 2.0)
                if mid is not None and room["polygon"].boundary.distance(_topo_point(mid)) <= topo["tolerance"]:
                    want.append((f, wall.id() in external))
        have = [b for b in (getattr(space, "BoundedBy", None) or ()) if self.bounds_wall(b)]
        if not force and sorted((b.RelatedBuildingElement.id(), b.InternalOrExternalBoundary == "EXTERNAL") for b in have) == sorted((e.id(), x) for e, x in want):
            return False
        for b in have:
            self.unbound(b)
        for e, x in want:
            self.bound(space, e, x)
        return True

    def loosen(self, space, outline, walls, lines, tol, meets, why):
        """A space the moved walls no longer fit keeps its outline and quantities, with a note: its boundaries to the moved walls whose
        new axis no longer runs along its edge go, and those to the doors and windows in the moved walls whose middle no longer stands
        on it."""
        lost = []
        for b in ([b for b in (getattr(space, "BoundedBy", None) or ()) if self.bounds_wall(b)] if outline is not None else ()):
            e = b.RelatedBuildingElement
            host = e if e.is_a("IfcWall") else self.host_of(e)
            if host is None or host.id() not in walls:
                continue
            if e.is_a("IfcWall"):
                gone = not self.runs_along(lines[e.id()][1], outline.boundary.buffer(tol), meets)
            else:
                mid = self.plan_point(e, float(getattr(e, "OverallWidth", None) or 0.0) / 2.0)
                gone = mid is None or outline.boundary.distance(_topo_point(mid)) > tol
            if gone:
                lost.append(self.element_label(e))
                self.unbound(b)
        self.notes.append("space %s keeps its outline and quantities as they were, since %s%s; the person decides whether to move the walls so that they enclose it again, or to delete it and make it anew with create_spaces"
                          % (self.element_label(space), why, "; its boundaries to %s went, as they no longer run along it" % ", ".join(lost) if lost else ""))
        if lost:
            self.touch(space)

    def refill(self, f, done):
        """A door or window that moved along a wall the change set did not move (done: the walls fit_storey followed) bounds the wall's
        spaces whose edge its middle stands on, as create_opening gives it, and no others."""
        wall = self.host_of(f)
        if wall is None or wall.id() in done or not (f.is_a("IfcDoor") or f.is_a("IfcWindow")):
            return
        mid = self.plan_point(f, float(getattr(f, "OverallWidth", None) or 0.0) / 2.0)
        tol = self.wall_thickness(wall) * self.scale / 2.0 + 0.05
        have = {b.RelatingSpace.id(): b for b in (getattr(f, "ProvidesBoundaries", None) or ())}
        for b in list(getattr(wall, "ProvidesBoundaries", None) or ()):
            space = b.RelatingSpace
            outline = self.space_outline(space) if space is not None and space.is_a("IfcSpace") else None
            if outline is None:
                continue
            on = mid is not None and outline.boundary.distance(_topo_point(mid)) <= tol
            if on and space.id() not in have:
                have[space.id()] = self.bound(space, f, b.InternalOrExternalBoundary == "EXTERNAL")
                self.touch(space)
            elif not on and space.id() in have:
                self.unbound(have.pop(space.id()))
                self.touch(space)

    # -- edit_element (recommendation 7 of the Praxi study, 17 of the native IFC study)
    EDITS = {"wall": ("start", "end", "thickness", "height", "type"), "slab": ("outline", "thickness", "type"),
             "opening": ("offset", "width", "height", "sill"), "roof": ("pitch", "overhang", "base")}
    EDIT_FIELDS = ("name", "start", "end", "thickness", "height", "type", "outline", "offset", "width", "sill", "pitch", "overhang", "base")

    def op_edit_element(self, op):
        """Change an existing element in place and keep its GlobalId. The fields given (not null) must be name or those of the element's
        kind (EDITS): the measures go to edit_wall, edit_slab, edit_opening or edit_roof, which read the element's parameters from its
        representation and refuse one of another form with what to do instead. The element and what changed with it are in the changed
        list, so that finish gives them their base quantities."""
        e = self.entity(op.get("id"))
        fields = [k for k in self.EDIT_FIELDS if op.get(k) is not None and not (isinstance(op.get(k), str) and not op.get(k).strip())]
        if not fields:
            raise DataspatiumError("nothing to change: give the name or the measures to change, and null for the rest")
        kind = self.edit_kind(e)
        measures = [k for k in fields if k != "name"]
        wrong = [k for k in measures if k not in self.EDITS.get(kind, ())]
        if wrong:
            raise DataspatiumError(self.edit_refusal(e, kind, wrong))
        if "name" in fields and not e.is_a("IfcRoot"):
            raise DataspatiumError("%s #%d has no name to change" % (e.is_a(), e.id()))
        if measures:
            hosts = [e] if kind == "slab" else [p for p in self.parts_of(e) if p.is_a("IfcSlab")] if kind == "roof" else []
            holes = [(x, self.slab_holes(x)) for x in hosts if getattr(x, "HasOpenings", None)]
            getattr(self, "edit_" + kind)(e, op)
            for x, held in holes:  # openings in a slab or a roof's slabs stay where they lie in the plan (1.33.0)
                self.refit_slab_holes(x, held)
        if "name" in fields:
            e.Name = str(op["name"]).strip()[:255]
            for rec in self.created:
                if rec["id"] == e.id():
                    rec["name"] = _ifc_text(e.Name)
        self.touch(e)

    def edit_kind(self, e):
        """wall, slab, opening (also for a door or a window), roof, "roof slab" for a slab of a roof, or None (also for a dormer and its
        parts, which create_dormer fits to its roof)."""
        if self.dormer_of(e) is not None:
            return None
        if e.is_a("IfcWall"):
            return "wall"
        if e.is_a("IfcRoof"):
            return "roof"
        if e.is_a("IfcOpeningElement") or e.is_a("IfcDoor") or e.is_a("IfcWindow"):
            return "opening"
        if e.is_a("IfcSlab"):
            return "roof slab" if self.roof_of(e) is not None else "slab"
        return None

    @staticmethod
    def roof_of(slab):
        return next((r.RelatingObject for r in (getattr(slab, "Decomposes", None) or ()) if r.RelatingObject.is_a("IfcRoof")), None)

    def edit_refusal(self, e, kind, wrong):
        """Why edit_element does not take these fields for this element, and what the AI can do instead."""
        what = "%s #%d %r" % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "")
        if kind == "roof slab":
            roof = self.roof_of(e)
            return "%s is a slab of roof #%d %r: edit the roof with pitch, overhang or base; the slab itself takes only name" % (what, roof.id(), _ifc_text(roof.Name) or "")
        if kind is None:
            return ("%s takes only name in edit_element (%s are for walls, slabs, openings with their doors and windows, and roofs); move it with transform_elements, and delete it and create it anew only when the person asks"
                    % (what, ", ".join(wrong)))
        return "%s takes %s or name, not %s" % (what, ", ".join(self.EDITS[kind]), ", ".join(wrong))

    def cannot(self, e, why, tool):
        """The refusal of measures for an element that is not of the write tools' form."""
        return DataspatiumError("%s #%d %r cannot be changed in place: %s. edit_element can still change its name and transform_elements move it; delete it and draw it anew with %s only when the person asks"
                                % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "", why, tool))

    def layers_of(self, e):
        """(total thickness in metres, what gives it) of the material layers an element's own layer set usage or its type gives it;
        None without."""
        import ifcopenshell.util.element as el
        own = [r.RelatingMaterial.ForLayerSet for r in (getattr(e, "HasAssociations", None) or ())
               if r.is_a("IfcRelAssociatesMaterial") and r.RelatingMaterial.is_a("IfcMaterialLayerSetUsage")]
        t = el.get_type(e)
        layers = own[0] if own else (self.type_layers(t) if t is not None else None)
        if layers is None:
            return None
        total = round(sum(float(x.LayerThickness or 0.0) for x in (layers.MaterialLayers or ())) * self.scale, 9)
        return total, ("type %r" % _ifc_text(t.Name)) if t is not None else ("layer set %r" % _ifc_text(layers.LayerSetName))

    def edit_thickness(self, e, op, kind, current):
        """(thickness in metres, the new type or None) of an edited wall or slab: with a type (with_type) its layers', which a thickness
        given must equal, and the type unless the element has it already; else, when its layers fix it, its own, which a thickness given
        must equal; else the thickness given or the current one."""
        import ifcopenshell.util.element as el
        if op.get("type") not in (None, ""):
            typed, t = self.with_type({"type": op["type"], "thickness": op.get("thickness")}, kind)
            old = el.get_type(e)
            return typed["thickness"], (None if old is not None and old.id() == t.id() else t)
        fixed = self.layers_of(e)
        if fixed is not None and fixed[0] > 0:
            if op.get("thickness") is not None and abs(_cs_num(op, "thickness", positive=True) - fixed[0]) > 0.0005:
                raise DataspatiumError("the thickness of %s #%d comes from its %s (%g m); to change it give another %s type as type (define_type makes one)"
                                       % (e.is_a(), e.id(), fixed[1], fixed[0], kind))
            return current, None
        return (_cs_num(op, "thickness", positive=True) if op.get("thickness") is not None else current), None

    def untype(self, e):
        """Take an occurrence off its type before give_type gives it another: out of the type's IfcRelDefinesByType (which goes when it
        relates nothing more), and its own material association removed, with a layer set usage or a material that nothing else uses."""
        rels = list(getattr(e, "IsTypedBy", None) or ()) + [r for r in (getattr(e, "IsDefinedBy", None) or ()) if r.is_a("IfcRelDefinesByType")]
        for rel in {r.id(): r for r in rels}.values():
            rest = [o for o in (rel.RelatedObjects or ()) if o.id() != e.id()]
            if rest:
                rel.RelatedObjects = rest
            else:
                self.m.remove(rel)
        for rel in [r for r in (getattr(e, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesMaterial")]:
            material = rel.RelatingMaterial
            rest = [o for o in (rel.RelatedObjects or ()) if o.id() != e.id()]
            if rest:
                rel.RelatedObjects = rest
                continue
            self.m.remove(rel)
            if material is not None and (material.is_a("IfcMaterialLayerSetUsage") or material.is_a("IfcMaterial")) and self.m.get_total_inverses(material) == 0:
                self.m.remove(material)  # not deep: a layer set stays with its type

    def wall_frame(self, wall, quads=False):
        """A wall of create_wall's form as edit_element reads it: its storey and the storey's absolute matrix S, its placement relative
        to the storey (rel), its Axis (representation, item and two points along its x, file units), its body (wall_box), its start and
        end in the storey's plane (metres), the storey-plane height of its axis (z, file units), its body's centre off the axis (off,
        file units), its thickness and height (metres) and its body's base (file units); else the refusal of cannot. With quads also a
        wall as Bonsai draws it (wall_quad), for what reads its measures and does not change its body, or squares it first (square_wall):
        its body is then the extrusion, whose profile is no rectangle."""
        s = self.scale
        storey = self.container(wall)
        S = _cs_placement(storey.ObjectPlacement) if storey is not None else None
        W = _cs_placement(getattr(wall, "ObjectPlacement", None)) if self.movable(wall) else None
        rep = getattr(wall, "Representation", None)
        axis_rep, axis_item = next(((r, i) for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Axis" for i in (r.Items or ())), (None, None))
        line = _topo_curve(axis_item) if axis_item is not None else None
        box = self.wall_box(wall)
        quad = self.wall_quad(wall) if box is None and quads else None
        rel = _cs_compose(_cs_invert(S), W) if S is not None and W is not None else None
        why = None
        if rel is None:
            why = "it is in no storey, or its placement cannot be read"
        elif not line or len(line) != 2 or abs(line[0][1] - line[1][1]) > self.u(1e-6) or abs(line[1][0] - line[0][0]) < self.u(0.01):
            why = "it has no straight Axis of two points along its x"
        elif box is None and quad is None:
            why = "its body is not one extruded rectangle along its axis"
        elif len(getattr(rep, "ShapeOfProduct", None) or ()) > 1:
            why = "it shares its shape with other elements"
        elif abs(rel[2][2] - 1.0) > 1e-6:
            why = "it does not stand upright in its storey"
        if why:
            raise self.cannot(wall, why, "create_wall")
        a, b = _cs_at(rel, (line[0][0], line[0][1], 0.0)), _cs_at(rel, (line[1][0], line[1][1], 0.0))
        if box is not None:
            p = box.SweptArea
            middle, width = float(p.Position.Location.Coordinates[1]), float(p.YDim)
        else:
            box, _x0, _x1, y0, y1 = quad
            middle, width = (y0 + y1) / 2.0, y1 - y0
        return {"storey": storey, "S": S, "rel": rel, "axis_rep": axis_rep, "axis_item": axis_item, "line": line, "box": box,
                "start": (a[0] * s, a[1] * s), "end": (b[0] * s, b[1] * s), "z": a[2], "off": middle - line[0][1],
                "thickness": width * s, "height": float(box.Depth) * s, "base": _cs_axes(box.Position)[3][2]}

    def edit_wall(self, wall, op, mirror=False, fitted=False):
        """edit_element on a wall (wall_frame). start and end place it at the new start along the new axis and draw its Axis and body
        anew from start to end; thickness and height size its body. Its openings keep their place along it when its direction stays the
        same, else their offset from its start, get its new thickness and must stay within it. A new type types it with the layers
        centred as create_wall lays them; a typed wall takes its thickness from its layers. Its joins are undone and made anew at the
        end (unjoin, join_walls), its openings are checked against its body once it is joined (check_openings), and the spaces along
        it are fitted to the rooms the walls now enclose or noted (fit_spaces). With mirror (mirror_elements, whose start and end are
        the mirror images of the wall's end and start) its openings go where their mirror images lie along it. A wall that extend_walls
        fitted under a roof (wall_clips) is fitted under it again when it moves, and loses the roof's cut and its connection to the
        roof when it is given a height; fitted is extend_walls' own height, which keeps the connection."""
        s = self.scale
        self.square_wall(wall)
        f = self.wall_frame(wall)
        clips, explicit = self.wall_clips(wall), op.get("height") is not None
        roof = self.reached_roof(wall) if clips else None
        start = _cs_xy(op["start"], "start") if op.get("start") is not None else f["start"]
        end = _cs_xy(op["end"], "end") if op.get("end") is not None else f["end"]
        length = math.dist(start, end)
        if length < 0.01:
            raise DataspatiumError("start and end are the same point")
        thickness, typ = self.edit_thickness(wall, op, "wall", f["thickness"])
        height = _cs_num(op, "height", positive=True) if op.get("height") is not None else f["height"]
        moving = mirror or math.dist(start, f["start"]) > 1e-9 or math.dist(end, f["end"]) > 1e-9  # mirrored onto its own line, its openings still move
        resizing = abs(thickness - f["thickness"]) > 1e-9
        line = f["line"]
        u = ((end[0] - start[0]) / length, (end[1] - start[1]) / length)
        was = math.dist(f["start"], f["end"])
        same = was > 0 and ((f["end"][0] - f["start"][0]) * u[0] + (f["end"][1] - f["start"][1]) * u[1]) / was > 1.0 - 1e-9
        new_line = [(0.0, 0.0), (self.u(length), 0.0)] if moving else line
        lo, hi = min(new_line[0][0], new_line[1][0]), max(new_line[0][0], new_line[1][0])
        top, tol = f["base"] + self.u(height), self.u(0.001)
        plan, faces = [], {}
        for rel in getattr(wall, "HasOpenings", None) or ():
            o = rel.RelatedOpeningElement
            box, item, opl = self.opening_box(o, wall), self.wall_box(o), getattr(o, "ObjectPlacement", None)
            inside = self.movable(o) and opl.PlacementRelTo is not None and opl.PlacementRelTo.id() == wall.ObjectPlacement.id()
            label = "opening #%d %r" % (o.id(), _ifc_text(o.Name) or "")
            if box is None or item is None:  # of another form, as Bonsai draws one (1.42.0): it moves with the wall as it is
                box, item = (self.opening_extent(o, wall) if inside and (moving or resizing) else None), None
                if box is not None:
                    why = self.foreign_opening(o, wall, f, box, thickness if resizing else None, mirror and moving)
                    if why:
                        raise DataspatiumError("%s in wall #%d %s; change the wall otherwise, or ask the person what to do with the opening" % (label, wall.id(), why))
            if box is None or not inside:
                if moving or resizing:
                    raise DataspatiumError("%s in wall #%d is not placed in the wall, or its body cannot be read, so the wall's start, end and thickness cannot change with it; change its height or name, or ask the person what to do with the opening" % (label, wall.id()))
                continue
            ox, oy, oz = ([float(c) for c in opl.RelativePlacement.Location.Coordinates] + [0.0, 0.0, 0.0])[:3]
            if self.is_recess(o) and item is not None:  # the side of the wall's middle it is cut from, so it keeps its face and depth
                faces[o.id()] = 1.0 if oy + float(item.SweptArea.Position.Location.Coordinates[1]) > float(f["box"].SweptArea.Position.Location.Coordinates[1]) else -1.0
            nx, ny = ox, oy
            if moving and mirror:  # its box runs as far from the new start as it ran from the old end
                sense = 1.0 if line[1][0] >= line[0][0] else -1.0
                ends = sorted((sense * (line[1][0] - box[1]), sense * (line[1][0] - box[0])))
                nx, ny = ends[0] + ox - box[0], oy - line[0][1]
            elif moving and same:  # its place along the line stays
                q = _cs_at(f["rel"], (ox, oy, oz))
                nx, ny = (q[0] - self.u(start[0])) * u[0] + (q[1] - self.u(start[1])) * u[1], oy - line[0][1]
            elif moving:  # its offset from the start stays
                nx, ny = ox - line[0][0], oy - line[0][1]
            x0, x1 = nx + box[0] - ox, nx + box[1] - ox
            if x0 < lo - tol or x1 > hi + tol or box[3] > top + tol:
                raise DataspatiumError("%s would reach beyond wall #%d (%.3g to %.3g m along a wall of %.3g m, its top %.3g m up in a wall %.3g m high); %s"
                                       % (label, wall.id(), (x0 - lo) * s, (x1 - lo) * s, (hi - lo) * s, (box[3] - f["base"]) * s, height,
                                          "first move or resize it with edit_element (offset, width, height, sill), or ask the person whether to delete it" if item is not None
                                          else "its body is not create_opening's box, which edit_element moves; ask the person what to do with it"))
            plan.append((o, item, (nx, ny, oz), _cs_placement(opl), self.loose_fillings(o) if moving else []))
        refit = bool(clips) and (moving or explicit)
        if refit:
            self.unclip(wall)
        if moving or resizing:
            self.moving_wall(wall)
            self.unjoin(wall)
        if moving:
            self.place_wall(wall, f, start, u)
            self.set_axis(f, new_line)
        if moving or resizing:
            p = self.own(f["box"], "SweptArea")
            p.XDim = round(hi - lo, 9)
            p.YDim = round(self.u(thickness), 9)
            self.set_point(self.own(p, "Position"), "Location", (round((lo + hi) / 2.0, 9), round(new_line[0][1] + f["off"], 9)))
        f["box"].Depth = round(self.u(height), 9)
        for o, item, at, before, loose in plan:
            if moving:
                self.set_point(self.own(o.ObjectPlacement, "RelativePlacement"), "Location", [round(c, 9) for c in at])
                self.follow(o, before, loose)
            if resizing and item is not None and self.is_recess(o):  # as deep as it was, from the face it was cut from
                q = self.own(item, "SweptArea")
                c = [float(v) for v in q.Position.Location.Coordinates]
                c[1] += faces[o.id()] * (self.u(thickness) - self.u(f["thickness"])) / 2.0
                self.set_point(self.own(q, "Position"), "Location", [round(v, 9) for v in c])
            elif resizing and item is not None:  # one of another form reaches through the new thickness already (foreign_opening)
                q = self.own(item, "SweptArea")
                q.YDim = round(float(q.YDim) + self.u(thickness) - self.u(f["thickness"]), 9)
            if moving or resizing:
                self.touch(o)
        if typ is not None:
            self.untype(wall)
            self.give_type(wall, typ, "AXIS2", "POSITIVE", f["off"] * s - thickness / 2.0)
        self.touch(wall)
        if refit and roof is not None and explicit and not fitted:
            self.connect_to(wall, None)
            self.notes.append("wall #%d got a height of its own, so it no longer follows roof #%d; extend it to the roof again with extend_walls" % (wall.id(), roof.id()))
        elif refit and roof is not None and not explicit:
            try:
                self.fit_to_roof(wall, roof)
            except DataspatiumError as e:
                self.connect_to(wall, None)
                self.notes.append("wall #%d no longer fits under roof #%d (%s), so it keeps the height of its highest point without the roof's cut" % (wall.id(), roof.id(), e))

    def place_wall(self, wall, f, start, u):
        """Set a wall's placement at start (metres in its storey's plane, at the height its axis had) with its x along u, relative to the
        placement it was relative to."""
        pl = wall.ObjectPlacement
        target = [[u[0], u[1], 0.0], [-u[1], u[0], 0.0], [0.0, 0.0, 1.0], [self.u(start[0]), self.u(start[1]), f["z"]]]
        self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(pl.PlacementRelTo)), _cs_compose(f["S"], target)))

    def set_local(self, pl, local):
        """Write the matrix `local` (relative to the placement's PlacementRelTo, file units) into an IfcLocalPlacement's own axis
        placement: its point and directions in place when nothing else uses them, else new ones."""
        pos = self.own(pl, "RelativePlacement")
        self.set_point(pos, "Location", [round(c, 9) for c in local[3]])
        axis, ref = [round(c, 12) for c in local[2]], [round(c, 12) for c in local[0]]
        # Axis and RefDirection are both given or both left out (IfcAxis2Placement3D's rule AxisAndRefDirProvision).
        both = pos.Axis is not None or pos.RefDirection is not None or axis != [0.0, 0.0, 1.0] or ref != [1.0, 0.0, 0.0]
        self.set_direction(pos, "Axis", axis, None if both else (0.0, 0.0, 1.0))
        self.set_direction(pos, "RefDirection", ref, None if both else (1.0, 0.0, 0.0))

    def loose_fillings(self, opening):
        """The doors and windows of an opening that are not placed in it, with their absolute matrices, for follow; a refusal for one
        without a local placement to move."""
        out = []
        for x in [r.RelatedBuildingElement for r in (getattr(opening, "HasFillings", None) or ())]:
            if not self.placed_in(x, opening):
                if not self.movable(x):
                    raise self.cannot(x, "it is not placed in its opening and has no local placement to move with it", "create_opening")
                out.append((x, _cs_placement(x.ObjectPlacement)))
        return out

    def follow(self, opening, before, loose):
        """Move the doors and windows of loose_fillings as the opening moved from the absolute matrix `before`."""
        turn = _cs_compose(_cs_placement(opening.ObjectPlacement), _cs_invert(before))
        for x, m in loose:
            self.set_local(x.ObjectPlacement, _cs_compose(_cs_invert(_cs_placement(x.ObjectPlacement.PlacementRelTo)), _cs_compose(turn, m)))
            self.touch(x)

    def set_axis(self, f, line):
        """Draw a wall's Axis (wall_frame) anew as a polyline through two points of its own coordinates (file units)."""
        rep, item = f["axis_rep"], f["axis_item"]
        if not (item.is_a("IfcPolyline") and len(item.Points) == 2 and self.m.get_total_inverses(item) == 1):
            self.replace_item(rep, item, self.m.createIfcPolyline([self.point(*q) for q in line]))
            return
        pts = []
        for p, q in zip(item.Points, line):
            if len(p.Coordinates) == 2 and self.m.get_total_inverses(p) == 1:
                p.Coordinates = [round(float(c), 9) for c in q]
                pts.append(p)
            else:
                pts.append(self.point(*q))
        item.Points = pts

    def slab_frame(self, slab):
        """A slab of create_slab's form as edit_element reads it: its body (one outline of straight edges extruded straight up), the
        matrix M of the body's position in the storey's plane, its outline there (metres), its thickness (metres) and the height of its
        top in the slab's coordinates (file units); else the refusal of cannot."""
        s = self.scale
        storey = self.container(slab)
        S = _cs_placement(storey.ObjectPlacement) if storey is not None else None
        P = _cs_placement(getattr(slab, "ObjectPlacement", None))
        rep = getattr(slab, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        item = items[0] if len(items) == 1 and items[0].is_a("IfcExtrudedAreaSolid") else None
        profile = item.SweptArea if item is not None else None
        curve = profile.OuterCurve if profile is not None and profile.is_a() == "IfcArbitraryClosedProfileDef" else None
        why, M = None, None
        if S is None or P is None:
            why = "it is in no storey, or its placement cannot be read"
        elif curve is None or not curve.is_a("IfcPolyline"):
            why = "its body is not one outline of straight edges extruded"
        elif len(getattr(rep, "ShapeOfProduct", None) or ()) > 1:
            why = "it shares its shape with other elements"
        else:
            position = _cs_axes(item.Position)
            M = _cs_compose(_cs_compose(_cs_invert(S), P), position)
            d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
            if self.sloping_slab(slab):
                why = "its top slopes (create_slab's slope)"
            elif d is None or abs(d[2] - 1.0) > 1e-9 or abs(position[2][2] - 1.0) > 1e-9 or abs(M[2][2] - 1.0) > 1e-6:
                why = "it is not extruded straight up"
        if why:
            raise self.cannot(slab, why, "create_slab")
        pts = [[float(c) for c in p.Coordinates][:2] for p in curve.Points]
        if len(pts) > 3 and math.dist(pts[0], pts[-1]) < 1e-9:
            pts = pts[:-1]
        return {"item": item, "M": M, "outline": [(q[0] * s, q[1] * s) for q in (_cs_at(M, (x, y, 0.0)) for x, y in pts)],
                "thickness": float(item.Depth) * s, "top": _cs_axes(item.Position)[3][2] + float(item.Depth)}

    def sloping_slab(self, slab):
        """Whether a slab is of create_slab's sloping form (catalogue 1.34.0): one profile in a plane that slopes, neither level nor
        on edge, extruded straight up or down."""
        _, item = self.body_item(slab)
        P = _cs_placement(getattr(slab, "ObjectPlacement", None))
        if item is None or not item.is_a("IfcExtrudedAreaSolid") or P is None:
            return False
        W = _cs_compose(P, _cs_axes(item.Position))
        d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
        return d is not None and 0.05 < abs(W[2][2]) < 1.0 - 1e-6 and abs(abs(_cs_turn(W, d)[2]) - 1.0) < 1e-9

    def edit_slab(self, slab, op):
        """edit_element on a slab (slab_frame): outline (corners in metres in the storey's plane) draws its profile anew, closed on its
        first point (GEM111); thickness keeps its top where it is; a new type types it with the layers down from its top as create_slab
        lays them; a typed slab takes its thickness from its layers."""
        f = self.slab_frame(slab)
        thickness, typ = self.edit_thickness(slab, op, "slab", f["thickness"])
        item = f["item"]
        if op.get("outline") is not None:
            outline = op["outline"]
            if not isinstance(outline, (list, tuple)) or len(outline) < 3:
                raise DataspatiumError("outline must be at least three [x, y] points")
            back = _cs_invert(f["M"])
            local = [_cs_at(back, (self.u(x), self.u(y), f["M"][3][2]))[:2] for x, y in (_cs_xy(p, "outline") for p in outline)]
            profile = self.own(item, "SweptArea")
            old = profile.OuterCurve
            profile.OuterCurve = self.closed([(round(x, 9), round(y, 9)) for x, y in local])
            self.drop(old)
        if abs(thickness - f["thickness"]) > 1e-9:
            z = round(f["top"] - self.u(thickness), 9)
            if item.Position is None:
                item.Position = self.axis3(0, 0, z)
            else:
                pos = self.own(item, "Position")
                c = ([float(v) for v in pos.Location.Coordinates] + [0.0, 0.0, 0.0])[:3]
                self.set_point(pos, "Location", (c[0], c[1], z))
            item.Depth = round(self.u(thickness), 9)
        if typ is not None:
            self.untype(slab)
            self.give_type(slab, typ, "AXIS3", "NEGATIVE", 0.0)
        self.touch(slab)

    def opening_frame(self, e):
        """An opening of create_opening's form in a wall of create_wall's form, or the door or window in it, as edit_element reads it:
        the opening, its wall, its body (wall_box), its doors and windows, its offset from the wall's start, width, sill above the
        wall's base and height (metres), and the extent of the wall's body along it and up (bx0, bx1, bz0, bz1, metres); else the refusal
        of cannot."""
        s = self.scale
        opening = e if e.is_a("IfcOpeningElement") else next((r.RelatingOpeningElement for r in (getattr(e, "FillsVoids", None) or ())), None)
        if opening is None:
            raise self.cannot(e, "it fills no opening", "create_opening")
        wall = next((r.RelatingBuildingElement for r in (getattr(opening, "VoidsElements", None) or ())), None)
        box = self.opening_box(opening, wall) if wall is not None else None
        item, body = self.wall_box(opening), (self.wall_box(wall) if wall is not None else None)
        if wall is None or not wall.is_a("IfcWall") or box is None or item is None or body is None or not self.movable(opening):
            raise self.cannot(e, "it is not an opening of create_opening's form in a wall of create_wall's form", "create_opening")
        cx, half = float(body.SweptArea.Position.Location.Coordinates[0]), float(body.SweptArea.XDim) / 2.0
        bz = _cs_axes(body.Position)[3][2]
        return {"opening": opening, "wall": wall, "item": item, "fillings": [r.RelatedBuildingElement for r in (getattr(opening, "HasFillings", None) or ())],
                "offset": box[0] * s, "width": (box[1] - box[0]) * s, "sill": box[2] * s, "height": (box[3] - box[2]) * s,
                "bx0": (cx - half) * s, "bx1": (cx + half) * s, "bz0": bz * s, "bz1": (bz + float(body.Depth)) * s}

    def edit_opening(self, e, op):
        """edit_element on an opening (opening_frame) or the door or window in it: offset (metres from the wall's start, along it), sill
        (above the wall's base), width and height, the opening and its doors and windows together; the opening must stay within the
        wall's body. A door or window placed in the opening follows it (one placed elsewhere is moved as much), and their bodies,
        OverallWidth and OverallHeight take the new size; a door or window that moved bounds the spaces whose edge it then stands on
        (fit_spaces)."""
        f = self.opening_frame(e)
        opening, wall, item, fillings = f["opening"], f["wall"], f["item"], f["fillings"]
        offset, width, sill, height = f["offset"], f["width"], f["sill"], f["height"]
        new = {k: (_cs_num(op, k, positive=k in ("width", "height")) if op.get(k) is not None else v)
               for k, v in (("offset", offset), ("width", width), ("sill", sill), ("height", height))}
        bx0, bx1, bz0, bz1 = f["bx0"], f["bx1"], f["bz0"], f["bz1"]
        if new["offset"] < bx0 - 0.001 or new["offset"] + new["width"] > bx1 + 0.001 or new["sill"] < bz0 - 0.001 or new["sill"] + new["height"] > bz1 + 0.001:
            raise DataspatiumError("%s #%d would reach beyond wall #%d %r, whose body runs from %.3g to %.3g m from its start and from %.3g to %.3g m up; give an offset, width, sill and height within it"
                                   % (e.is_a(), e.id(), wall.id(), _ifc_text(wall.Name) or "", bx0, bx1, bz0, bz1))
        resize = abs(new["width"] - width) > 1e-9 or abs(new["height"] - height) > 1e-9
        boxes = [item]
        for x in fillings:
            b = self.wall_box(x)
            if resize and b is None:
                raise self.cannot(x, "its body is not the box create_opening draws, so its size cannot change", "create_opening")
            boxes.append(b)
        loose = self.loose_fillings(opening)
        d = (self.u(new["offset"] - offset), 0.0, self.u(new["sill"] - sill))
        if any(abs(c) > 1e-12 for c in d):
            before = _cs_placement(opening.ObjectPlacement)
            self.shift(opening, _cs_placement(wall.ObjectPlacement), d)
            self.follow(opening, before, loose)
            self.slid.update(x.id() for x in fillings)  # the spaces they bound (fit_spaces)
        if resize:
            for b in boxes:
                self.resize_box(b, self.u(new["width"]), self.u(new["height"]))
            for x in fillings:
                if hasattr(x, "OverallWidth"):
                    x.OverallWidth, x.OverallHeight = round(self.u(new["width"]), 9), round(self.u(new["height"]), 9)
        for x in [opening] + fillings + [wall]:
            self.touch(x)

    def resize_box(self, item, width, height):
        """A box of create_opening's form (wall_box) made width long along x from where it starts, and height high (file units)."""
        p = self.own(item, "SweptArea")
        cx, cy = [float(c) for c in p.Position.Location.Coordinates][:2]
        x0 = cx - float(p.XDim) / 2.0
        p.XDim = round(width, 9)
        self.set_point(self.own(p, "Position"), "Location", (round(x0 + width / 2.0, 9), cy))
        item.Depth = round(height, 9)

    def roof_frame(self, roof):
        """A roof of create_roof's form as edit_element reads it: its storey's absolute matrix S, its shape (PredefinedType, in IFC2X3
        ShapeType), its base above the storey and, from its slabs' faces, the pitch, the rectangle it covers (length and width), the
        overhang and the thickness (metres), the ridge, and per slab its body and the direction its face falls; else the refusal of
        cannot."""
        s = self.scale
        storey = self.container(roof)
        S = _cs_placement(storey.ObjectPlacement) if storey is not None else None
        R = _cs_placement(roof.ObjectPlacement) if self.movable(roof) else None
        shape = {v: k for k, v in self.ROOF_TYPES.items()}.get(str(getattr(roof, "ShapeType" if self.m.schema == "IFC2X3" else "PredefinedType", None) or ""))
        parts = [o for rel in (getattr(roof, "IsDecomposedBy", None) or ()) for o in (rel.RelatedObjects or ()) if o.is_a("IfcSlab")]
        why, faces = None, []
        rel = _cs_compose(_cs_invert(S), R) if S is not None and R is not None else None
        if rel is None or abs(rel[2][2] - 1.0) > 1e-6:
            why = "it is in no storey, or its placement cannot be read"
        elif shape is None:
            why = "its shape is none of create_roof's (gable, hip, shed, flat, gambrel, mansard)"
        elif shape in ("gambrel", "mansard"):
            why = "it has two pitches, so edit_element only lifts it (base)"
        elif not parts:
            why = "it has no roof slabs"
        for slab in parts if why is None else ():
            P = _cs_placement(getattr(slab, "ObjectPlacement", None))
            rep = getattr(slab, "Representation", None)
            bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
            items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
            item = items[0] if len(items) == 1 and items[0].is_a("IfcExtrudedAreaSolid") and items[0].SweptArea.is_a() == "IfcArbitraryClosedProfileDef" else None
            inner = _cs_compose(_cs_invert(R), P) if P is not None else None
            if item is None or inner is None or any(abs(inner[i][j] - (1.0 if i == j else 0.0)) > 1e-6 for i in range(3) for j in range(3)) or max(abs(c) for c in inner[3]) > self.u(1e-6):
                why = "its slab #%d is not one of create_roof's faces" % slab.id()
                break
            M = _cs_compose(inner, _cs_axes(item.Position))
            n, h = M[2], math.hypot(M[2][0], M[2][1])
            d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
            faces.append({"slab": slab, "rep": bodies[0], "item": item, "pitch": math.degrees(math.atan2(h, n[2])), "fall": (n[0] / h, n[1] / h) if h > 1e-9 else None,
                          "thickness": float(item.Depth) * abs(d[2]) * s if d is not None else 0.0, "corners": [_cs_at(M, (q[0], q[1], 0.0)) for q in _cs_profile_points(item.SweptArea)]})
        if why is None:
            xs, ys = [c[0] * s for x in faces for c in x["corners"]], [c[1] * s for x in faces for c in x["corners"]]
            overhang, pitch, thickness = -min(xs), faces[0]["pitch"], faces[0]["thickness"]
            plan = sum(abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(x["corners"], x["corners"][1:] + x["corners"][:1]))) / 2.0 for x in faces) * s * s
            box = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if abs(plan - box) > 1e-4 * max(1.0, box):
                why = "it follows an outline that is not a rectangle along x and y (catalogue 1.34.0), so edit_element only lifts it (base)"
            elif abs(overhang + min(ys)) > 0.001 or overhang < -0.001 or thickness <= 0 or any(abs(x["pitch"] - pitch) > 0.01 or abs(x["thickness"] - thickness) > 0.0005 for x in faces):
                why = "its faces are not of one pitch, overhang and thickness"
        if why is None:
            overhang = max(0.0, overhang)
            length, width = max(xs) - overhang, max(ys) - overhang
            falls = [x["fall"] for x in faces if x["fall"] is not None]
            ridge = None
            if shape == "gable":
                ridge = "x" if all(abs(fall[0]) < 1e-6 for fall in falls) else "y"
            elif shape == "shed" and falls and abs(falls[0][0]) > 0.5:
                ridge = "x"
            want = [fall for fall, _ in _cs_roof_faces(shape, length, width, overhang, ridge)]
            if len(want) != len(faces) or (shape != "flat" and any(sum(1 for x in faces if x["fall"] and x["fall"][0] * w[0] + x["fall"][1] * w[1] > 0.999) != 1 for w in want)):
                why = "its slabs are not the faces create_roof makes"
        if why:
            raise self.cannot(roof, why, "create_roof")
        return {"S": S, "shape": shape, "base": rel[3][2] * s, "pitch": 0.0 if shape == "flat" else pitch, "length": length, "width": width,
                "overhang": overhang, "thickness": thickness, "ridge": ridge, "faces": faces}

    def edit_roof(self, roof, op):
        """edit_element on a roof (roof_frame): base (the eaves' height above the storey) lifts it, and pitch and overhang make its faces
        anew over the same rectangle as create_roof does (roof_solid), each slab keeping its GlobalId, its type and its layers with a
        new body; a flat roof has no pitch."""
        if self.roof_shape(roof) in ("gambrel", "mansard") or self.roof_follows_outline(roof):
            return self.lift_roof(roof, op)
        if self.dormers(roof) and (op.get("pitch") is not None or op.get("overhang") is not None):
            raise DataspatiumError("roof #%d carries %d dormers, which would not follow new faces: edit_element only lifts it (base), dormers and all; for another pitch or overhang delete the dormers first"
                                   % (roof.id(), len(self.dormers(roof))))
        f = self.roof_frame(roof)
        flat = f["shape"] == "flat"
        if flat and op.get("pitch") is not None:
            raise DataspatiumError("roof #%d is flat and has no pitch; another shape is a new roof, which only the person can ask for" % roof.id())
        pitch = _cs_num(op, "pitch", unit="degrees") if op.get("pitch") is not None else f["pitch"]
        if not flat and not 0.0 < pitch <= 75.0:
            raise DataspatiumError("pitch must be more than 0 and at most 75 degrees")
        overhang = _cs_num(op, "overhang") if op.get("overhang") is not None else f["overhang"]
        if overhang < 0:
            raise DataspatiumError("overhang must be zero or more (metres)")
        base = _cs_num(op, "base") if op.get("base") is not None else f["base"]
        if abs(base - f["base"]) > 1e-9:
            self.shift(roof, f["S"], (0.0, 0.0, self.u(base - f["base"])))
        if abs(pitch - f["pitch"]) > 1e-9 or abs(overhang - f["overhang"]) > 1e-9:
            p = math.radians(pitch)
            for fall, corners in _cs_roof_faces(f["shape"], f["length"], f["width"], overhang, f["ridge"]):
                face = f["faces"][0] if flat else next(x for x in f["faces"] if x["fall"] and x["fall"][0] * fall[0] + x["fall"][1] * fall[1] > 0.999)
                self.replace_item(face["rep"], face["item"], self.roof_solid(fall, corners, f["length"], f["width"], p, f["thickness"]))
                self.touch(face["slab"])
        self.touch(roof)

    def roof_follows_outline(self, roof):
        """Whether a roof is of create_roof's form over an outline that is not a rectangle along x and y (catalogue 1.34.0): every
        slab placed in the roof unturned with one extruded face, which roof_frame does not read as a rectangle's faces."""
        slabs = [o for rel in (getattr(roof, "IsDecomposedBy", None) or ()) for o in (rel.RelatedObjects or ()) if o.is_a("IfcSlab")]
        R = _cs_placement(roof.ObjectPlacement) if self.movable(roof) else None
        if not slabs or R is None:
            return False
        for slab in slabs:
            P = _cs_placement(getattr(slab, "ObjectPlacement", None))
            inner = _cs_compose(_cs_invert(R), P) if P is not None else None
            _, item = self.body_item(slab)
            if item is None or not item.is_a("IfcExtrudedAreaSolid") or inner is None or any(abs(inner[i][j] - (1.0 if i == j else 0.0)) > 1e-6 for i in range(3) for j in range(3)):
                return False
        try:
            self.roof_frame(roof)
        except DataspatiumError:
            return True
        return False

    def roof_shape(self, roof):
        """A roof's shape among create_roof's, by its PredefinedType (ShapeType in IFC2X3), or None."""
        return {v: k for k, v in self.ROOF_TYPES.items()}.get(str(getattr(roof, "ShapeType" if self.m.schema == "IFC2X3" else "PredefinedType", None) or ""))

    def lift_roof(self, roof, op):
        """edit_element on a gambrel or mansard roof: base lifts it, with its storey's matrix and the eaves' height read from its
        placement; its pitches and overhang are not changed, since they are a new roof."""
        if op.get("pitch") is not None or op.get("overhang") is not None:
            raise DataspatiumError("edit_element only lifts a gambrel or mansard roof, and one over an outline that is not a rectangle along x and y (base); for other pitches or overhang, delete it and make it anew with create_roof")
        if op.get("base") is None:
            return
        storey = self.container(roof)
        S = _cs_placement(storey.ObjectPlacement) if storey is not None else None
        R = _cs_placement(roof.ObjectPlacement) if self.movable(roof) else None
        rel = _cs_compose(_cs_invert(S), R) if S is not None and R is not None else None
        if rel is None or abs(rel[2][2] - 1.0) > 1e-6:
            raise self.cannot(roof, "it is in no storey, or its placement cannot be read", "create_roof")
        base = _cs_num(op, "base")
        self.shift(roof, S, (0.0, 0.0, self.u(base - rel[3][2] * self.scale)))
        self.touch(roof)

    def roof_solid(self, fall, corners, length, width, pitch, thickness, inset=0.0, rise=0.0):
        """The body of one face of a roof over [0, length] x [0, width] in metres, as op_create_roof draws it: the face's outline in its
        own plane (Axis the normal, RefDirection along the eaves), extruded straight up by thickness / cos(pitch). An upper face of a
        gambrel or mansard roof rises from `rise` at the break, `inset` in from the eaves."""
        tan = math.tan(pitch)
        fx, fy = fall
        eaves = max(x * fx + y * fy for x, y in ((0.0, 0.0), (length, 0.0), (length, width), (0.0, width))) - inset
        pts = [(x, y, rise + (eaves - x * fx - y * fy) * tan) for x, y in corners]  # metres in the roof's placement
        return self.face_solid(pts, fall, pitch, thickness)

    def face_solid(self, pts, fall, pitch, thickness):
        """A roof face through 3D points (metres) in a plane that falls toward the horizontal direction fall at pitch (radians): the
        polygon in its own plane (Axis the normal, RefDirection along the eaves), extruded straight up by thickness / cos(pitch), so
        that it is thickness thick at right angles."""
        sin, cos = math.sin(pitch), math.cos(pitch)
        fx, fy = fall
        return self.plane_solid(pts, (fx * sin, fy * sin, cos), (-fy, fx, 0.0), thickness / cos, (0.0, sin, cos))

    def plane_solid(self, pts, normal, xdir, depth, direction=(0.0, 0.0, 1.0)):
        """An IfcExtrudedAreaSolid of a planar polygon through 3D points (metres, in the element's coordinates): the profile in the
        plane through the first point with Axis normal and RefDirection xdir (its y is normal x xdir), extruded depth metres along
        direction, given in the plane's axes (default: straight out of the plane, toward normal)."""
        ydir = _cs_cross(normal, xdir)
        o = pts[0]
        face = [[self.u(_cs_dot([q[k] - o[k] for k in range(3)], axis)) for axis in (xdir, ydir)] for q in pts]
        profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed(face))
        position = self.m.createIfcAxis2Placement3D(self.point(self.u(o[0]), self.u(o[1]), self.u(o[2])), self.direction(*normal), self.direction(*xdir))
        return self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(*direction), self.u(depth))

    def parameters(self, e):
        """What edit_element reads of an element, for the read tool get_parameters: its id, GlobalId, class, name and kind (wall, slab,
        opening, roof, or null when edit_element can change only its name), and its kind's measures in metres and degrees: a wall's start
        and end in its storey's plane, thickness, height and type; a slab's outline, thickness and type; an opening's (also for its door
        or window) wall, offset, width, height and sill; a roof's shape, pitch, overhang and base. A note says why an element of another
        form has no measures."""
        import ifcopenshell.util.element as el
        kind = self.edit_kind(e)
        out = {"id": e.id(), "guid": getattr(e, "GlobalId", None), "ifc_class": e.is_a(), "name": _ifc_text(getattr(e, "Name", None)), "kind": kind if kind in self.EDITS else None}
        t = el.get_type(e) if e.is_a("IfcObject") else None
        typed = _ifc_text(t.Name) if t is not None else None

        def r6(v):
            return round(float(v), 6)
        try:
            if kind == "wall":
                f = self.wall_frame(e, quads=True)
                out.update(start=[r6(v) for v in f["start"]], end=[r6(v) for v in f["end"]], thickness=r6(f["thickness"]), height=r6(f["height"]), type=typed)
            elif kind == "slab":
                f = self.slab_frame(e)
                out.update(outline=[[r6(v) for v in p] for p in f["outline"]], thickness=r6(f["thickness"]), type=typed)
            elif kind == "opening":
                f = self.opening_frame(e)
                out.update(wall=f["wall"].id(), offset=r6(f["offset"]), width=r6(f["width"]), height=r6(f["height"]), sill=r6(f["sill"]))
            elif kind == "roof":
                f = self.roof_frame(e)
                out.update(shape=f["shape"], pitch=r6(f["pitch"]), overhang=r6(f["overhang"]), base=r6(f["base"]))
            elif kind == "roof slab":
                out["note"] = self.edit_refusal(e, kind, ["pitch"])
            else:
                out["note"] = "edit_element changes only the name of a %s" % e.is_a()
        except DataspatiumError as exc:
            out.update(kind=None, note=str(exc))
        return out

    @staticmethod
    def parts_of(e):
        """The parts an element aggregates, and theirs in turn (a curtain wall's mullions, transoms and panels, a stair's flight and
        landing, a roof's slabs); none for a spatial element, whose spaces are not parts to delete with it."""
        if not e.is_a("IfcElement"):
            return []
        out = []
        for rel in getattr(e, "IsDecomposedBy", None) or ():
            for p in rel.RelatedObjects or ():
                if p.is_a("IfcElement"):
                    out += [p] + _ChangeSet.parts_of(p)
        return out

    @staticmethod
    def coverings_of(e):
        """The coverings that depend on a space or an element, with their parts: those a space contains (IFC4 and later, cover) and
        those IfcRelCoversSpaces or IfcRelCoversBldgElements relate to it (HasCoverings, as IFC2X3 writes them)."""
        out = [c for rel in (getattr(e, "HasCoverings", None) or ()) for c in (rel.RelatedCoverings or ())]
        if e.is_a("IfcSpace"):
            out += [c for rel in (getattr(e, "ContainsElements", None) or ()) for c in (rel.RelatedElements or ()) if c.is_a("IfcCovering")]
        return [x for c in out for x in [c] + _ChangeSet.parts_of(c)]

    def op_split_wall(self, op):
        """Split a wall of create_wall's form in two at `at` metres from its start (Bonsai's Split, PLAN 15 b). The wall keeps its
        GlobalId and runs from its start to the split; the new wall (the step's ref) runs on from there to the old end, a copy of it
        (copy_product: the same name, type, material usage, property sets, classes, groups and storey) without its openings. Each
        opening lies wholly on one side of the split: those beyond it move to the new wall with their doors and windows, keeping their
        place and GlobalIds (rehost), and one across it is refused. The two walls are joined anew where they meet."""
        import ifcopenshell.api.root
        wall = self.entity(op.get("id"))
        if self.edit_kind(wall) != "wall":
            raise DataspatiumError("%s #%d %r is not a wall: split_wall splits walls" % (wall.is_a(), wall.id(), _ifc_text(getattr(wall, "Name", None)) or ""))
        self.square_wall(wall)  # before it is copied, so that the copy is square too
        f = self.wall_frame(wall)
        length = math.dist(f["start"], f["end"])
        at = _cs_num(op, "at", positive=True)
        if at < self.MIN_WALL or at > length - self.MIN_WALL:
            raise DataspatiumError("at must leave at least %g m of wall #%d on each side: from %g to %.4g m along its %.4g m"
                                   % (self.MIN_WALL, wall.id(), self.MIN_WALL, length - self.MIN_WALL, length))
        u = ((f["end"][0] - f["start"][0]) / length, (f["end"][1] - f["start"][1]) / length)
        point = [f["start"][0] + u[0] * at, f["start"][1] + u[1] * at]
        line = f["line"]
        sense = 1.0 if line[1][0] >= line[0][0] else -1.0
        cut, tol = line[0][0] + sense * self.u(at), self.u(0.001)
        later = []
        for rel in list(getattr(wall, "HasOpenings", None) or ()):
            o = rel.RelatedOpeningElement
            label = "opening #%d %r" % (o.id(), _ifc_text(o.Name) or "")
            box = self.opening_box(o, wall)
            own = box is not None and self.wall_box(o) is not None
            box = box or self.opening_extent(o, wall)  # one of another form by the bounds of its corners (1.42.0)
            if box is None:
                raise DataspatiumError("%s in wall #%d is not a box along the wall, so which part it goes with cannot be told; ask the person what to do with it" % (label, wall.id()))
            a, b = sorted(((box[0] - cut) * sense, (box[1] - cut) * sense))
            if b <= tol:
                continue
            if a >= -tol:
                later.append(o)
                continue
            raise DataspatiumError("%s reaches across %.4g m along wall #%d, where it would be split: split it elsewhere, or %s"
                                   % (label, at, wall.id(), "move the opening first with edit_element (offset)" if own else "ask the person what to do with the opening"))
        roof = self.reached_roof(wall) if self.wall_clips(wall) else None
        new = self.copy_product(wall, {})
        for rel in list(getattr(new, "HasOpenings", None) or ()):  # the copy's openings: the wall's own move over instead
            o = rel.RelatedOpeningElement
            for fr in list(getattr(o, "HasFillings", None) or ()):
                ifcopenshell.api.root.remove_product(self.m, product=fr.RelatedBuildingElement)
            ifcopenshell.api.root.remove_product(self.m, product=o)
        for o in later:
            self.rehost(o, wall, new)
        self.edit_wall(wall, {"end": point})
        self.edit_wall(new, {"start": point})
        if roof is not None:  # the copy has no connection of its own, so it is fitted under the wall's roof here
            try:
                self.fit_to_roof(new, roof)
            except DataspatiumError as e:
                self.notes.append("the new wall #%d does not fit under roof #%d (%s), so it keeps the height of its highest point" % (new.id(), roof.id(), e))
        self.register(new, self.container(new))

    def op_merge_walls(self, op):
        """Merge two walls of create_wall's form into the first (Bonsai's Merge, PLAN 15 b): they lie on one line, run the same way,
        meet end to end and have the same storey, thickness, height, base, type and layers' side. The first keeps its GlobalId and
        reaches over both; the second's openings move to it with their doors and windows, keeping their place and GlobalIds
        (rehost), and the second is deleted with its own property sets, classes and groups. A wall that runs the other way is
        refused: mirror it first across its own axis (mirror_elements) so that its layers lie on the same side."""
        import ifcopenshell.api.root
        ids = op.get("ids")
        if not isinstance(ids, (list, tuple)) or len(ids) != 2:
            raise DataspatiumError("ids must be two walls: the one that stays, then the one merged into it")
        a, b = self.elements(op)
        if a.id() == b.id():
            raise DataspatiumError("ids must be two different walls")
        for w in (a, b):
            if self.edit_kind(w) != "wall":
                raise DataspatiumError("%s #%d %r is not a wall: merge_walls merges walls" % (w.is_a(), w.id(), _ifc_text(getattr(w, "Name", None)) or ""))
        fa, fb = self.wall_frame(a, quads=True), self.wall_frame(b, quads=True)
        la = math.dist(fa["start"], fa["end"])
        ua = ((fa["end"][0] - fa["start"][0]) / la, (fa["end"][1] - fa["start"][1]) / la)
        lb = math.dist(fb["start"], fb["end"])
        ub = ((fb["end"][0] - fb["start"][0]) / lb, (fb["end"][1] - fb["start"][1]) / lb)
        what = "walls #%d and #%d" % (a.id(), b.id())
        if fa["storey"] is not fb["storey"] and fa["storey"].id() != fb["storey"].id():
            raise DataspatiumError("%s are on different storeys" % what)
        roofed = self.wall_clips(a) and self.wall_clips(b) and self.reached_roof(a) is not None and self.reached_roof(a) == self.reached_roof(b)
        same = [("thickness", abs(fa["thickness"] - fb["thickness"]) <= 1e-6), ("height", roofed or abs(fa["height"] - fb["height"]) <= 1e-6),
                ("base", abs(fa["base"] - fb["base"]) * self.scale <= 1e-6 and abs(fa["z"] - fb["z"]) * self.scale <= 1e-6),
                ("type", self.type_of(a) == self.type_of(b)), ("layers' side", abs(fa["off"] - fb["off"]) * self.scale <= 1e-6)]
        differ = [k for k, ok in same if not ok]
        if differ:
            raise DataspatiumError("%s differ in %s: change one with edit_element first" % (what, ", ".join(differ)))
        dot = ua[0] * ub[0] + ua[1] * ub[1]
        off = max(abs((p[0] - fa["start"][0]) * ua[1] - (p[1] - fa["start"][1]) * ua[0]) for p in (fb["start"], fb["end"]))
        if abs(dot) < 1.0 - 1e-6 or off > 0.001:
            raise DataspatiumError("%s do not lie on one line" % what)
        if dot < 0:
            raise DataspatiumError("wall #%d runs the other way from wall #%d: mirror it first across its own axis with mirror_elements (start and end on its axis), so that its layers lie on the same side" % (b.id(), a.id()))
        t0 = (fb["start"][0] - fa["start"][0]) * ua[0] + (fb["start"][1] - fa["start"][1]) * ua[1]
        t1 = t0 + lb
        if not (abs(t0 - la) <= 0.001 or abs(t1) <= 0.001):
            raise DataspatiumError("%s do not meet end to end: %.4g m lie between them, or they overlap" % (what, max(t0 - la, -t1)))
        lo, hi = min(0.0, t0), max(la, t1)
        start = [fa["start"][0] + ua[0] * lo, fa["start"][1] + ua[1] * lo]
        end = [fa["start"][0] + ua[0] * hi, fa["start"][1] + ua[1] * hi]
        for rel in list(getattr(b, "HasOpenings", None) or ()):
            self.rehost(rel.RelatedOpeningElement, b, a)
        rec = self.record(b, self.container(b))
        rec["with"] = a.id()
        self.deleted.append(rec)
        self.changed.pop(b.id(), None)
        self.unbounded.update(x.RelatingSpace.id() for x in (getattr(b, "ProvidesBoundaries", None) or ()) if x.RelatingSpace is not None)
        self.moving_wall(b)
        self.unjoin(b)
        ifcopenshell.api.root.remove_product(self.m, product=b)
        self.edit_wall(a, {"start": start, "end": end})

    WALL_SIDES = ("left", "centre", "right")

    def wall_line(self, f):
        """A wall frame's start (metres), unit direction u from start to end, left normal n, length (metres) and the offset of its
        body's centre from its axis along n (metres), read in the storey's plane whichever way its Axis runs."""
        s = self.scale
        length = math.dist(f["start"], f["end"])
        u = ((f["end"][0] - f["start"][0]) / length, (f["end"][1] - f["start"][1]) / length)
        n = (-u[1], u[0])
        line = f["line"]
        c = _cs_at(f["rel"], (line[0][0], line[0][1] + f["off"], 0.0))
        off = (c[0] * s - f["start"][0]) * n[0] + (c[1] * s - f["start"][1]) * n[1]
        return f["start"], u, n, length, off

    def op_align_walls(self, op):
        """Align walls with a reference wall (Bonsai's Align exterior, centre and interior, PLAN 15 b): each wall of ids, parallel to
        the wall `to` and on its storey, moves across its own axis so that its face on side (left or right of `to` seen from its
        start toward its end) lies on that face of `to`, or with centre its body's centre on that of `to`. Each keeps its length,
        GlobalId, openings and place along its line, and its joins are made anew (edit_wall)."""
        side = op.get("side")
        if side not in self.WALL_SIDES:
            raise DataspatiumError("side must be left, centre or right: the face of the wall to, seen from its start toward its end")
        ref = self.entity(op.get("to"))
        walls = self.elements(op)
        for w in [ref] + walls:
            if self.edit_kind(w) != "wall":
                raise DataspatiumError("%s #%d %r is not a wall: align_walls aligns walls" % (w.is_a(), w.id(), _ifc_text(getattr(w, "Name", None)) or ""))
        if any(w.id() == ref.id() for w in walls):
            raise DataspatiumError("ids must not hold the wall to, which the others are aligned with")
        if len({w.id() for w in walls}) != len(walls):
            raise DataspatiumError("ids must not name a wall twice")
        fr = self.wall_frame(ref, quads=True)
        a, u, n, _l, off = self.wall_line(fr)
        sign = {"left": 1.0, "centre": 0.0, "right": -1.0}[side]
        target = a[0] * n[0] + a[1] * n[1] + off + sign * fr["thickness"] / 2.0
        moves = []
        for w in walls:
            f = self.wall_frame(w, quads=True)
            if f["storey"].id() != fr["storey"].id():
                raise DataspatiumError("wall #%d is on another storey than wall #%d" % (w.id(), ref.id()))
            b, v, m, _lw, offw = self.wall_line(f)
            if abs(u[0] * v[1] - u[1] * v[0]) > 1e-6:
                raise DataspatiumError("wall #%d is not parallel to wall #%d" % (w.id(), ref.id()))
            centre = b[0] * n[0] + b[1] * n[1] + offw * (m[0] * n[0] + m[1] * n[1])
            shift = target - (centre + sign * f["thickness"] / 2.0)
            if abs(shift) > 1e-9:
                moves.append((w, f, shift))
        for w, f, shift in moves:
            d = (n[0] * shift, n[1] * shift)
            self.edit_wall(w, {"start": [f["start"][0] + d[0], f["start"][1] + d[1]], "end": [f["end"][0] + d[0], f["end"][1] + d[1]]})

    def op_extend_walls(self, op):
        """Extend walls up to the underside of a slab or a roof above them (Bonsai's extend to slab or roof, PLAN 15 b): each wall of
        ids, of create_wall's form and standing under the slab or roof `to`, gets the height that takes its top to the slab's underside,
        or to the highest point of the roof's underside over it, its openings staying where they are and within it (edit_wall), and an
        IfcRelConnectsElements from the wall to the slab or roof, which replaces one the wall had to another slab or roof. Under a roof
        (an IfcRoof of create_roof's form, or one of its roof slabs, which stands for the roof) the wall's body is clipped along the
        underside of each face that comes below its top, as IFC clips a body: an IfcBooleanClippingResult with an IfcHalfSpaceSolid
        (fit_to_roof)."""
        slab = self.entity(op.get("to"))
        kind = self.edit_kind(slab)
        if kind in ("roof", "roof slab"):
            roof = slab if kind == "roof" else self.roof_of(slab)
            faces = self.roof_faces(roof)
            walls = self.elements(op)
            if len({w.id() for w in walls}) != len(walls):
                raise DataspatiumError("ids must not name a wall twice")
            for w in walls:
                if self.edit_kind(w) != "wall":
                    raise DataspatiumError("%s #%d %r is not a wall: extend_walls extends walls" % (w.is_a(), w.id(), _ifc_text(getattr(w, "Name", None)) or ""))
                self.square_wall(w)  # put back should a wall not fit (unsquare)
                self.roof_fit(w, roof, faces)  # every wall is checked before any changes
            for w in walls:
                self.fit_to_roof(w, roof, faces)
            return
        if kind != "slab":
            raise DataspatiumError("%s #%d %r is not a slab: extend_walls extends walls to a slab" % (slab.is_a(), slab.id(), _ifc_text(getattr(slab, "Name", None)) or ""))
        g = self.slab_frame(slab)
        P = _cs_placement(slab.ObjectPlacement)
        walls = self.elements(op)
        if len({w.id() for w in walls}) != len(walls):
            raise DataspatiumError("ids must not name a wall twice")
        plan = []
        for w in walls:
            if self.edit_kind(w) != "wall":
                raise DataspatiumError("%s #%d %r is not a wall: extend_walls extends walls" % (w.is_a(), w.id(), _ifc_text(getattr(w, "Name", None)) or ""))
            f = self.wall_frame(w, quads=True)
            B = _cs_compose(_cs_compose(_cs_invert(f["S"]), P), _cs_axes(g["item"].Position))  # the slab's body in the wall's storey
            under = B[3][2]
            T = _cs_compose(_cs_invert(f["S"]), _cs_placement(self.container(slab).ObjectPlacement))
            outline = [(q[0] * self.scale, q[1] * self.scale) for q in (_cs_at(T, (x / self.scale, y / self.scale, 0.0)) for x, y in g["outline"])]
            mid = ((f["start"][0] + f["end"][0]) / 2.0, (f["start"][1] + f["end"][1]) / 2.0)
            if not _cs_in_or_near(outline, mid, f["thickness"] / 2.0 + 0.001):
                raise DataspatiumError("wall #%d does not stand under slab #%d" % (w.id(), slab.id()))
            height = (under - f["z"] - f["base"]) * self.scale
            if height < self.MIN_WALL:
                raise DataspatiumError("slab #%d does not lie above wall #%d: its underside is %.4g m above the wall's base" % (slab.id(), w.id(), height))
            plan.append((w, height))
        for w, height in plan:
            self.edit_wall(w, {"height": height}, fitted=True)
            self.connect_to(w, slab)

    def connect_to(self, wall, target):
        """Connect a wall to the slab or roof it reaches (extend_walls) with an IfcRelConnectsElements from the wall, in place of one it
        had to another slab or roof; with target None only the old one goes."""
        import ifcopenshell.guid
        for r in list(getattr(wall, "ConnectedTo", None) or ()):
            if r.is_a() == "IfcRelConnectsElements" and r.RelatedElement is not None and (r.RelatedElement.is_a("IfcSlab") or r.RelatedElement.is_a("IfcRoof")):
                self.m.remove(r)
        if target is not None:
            self.m.create_entity("IfcRelConnectsElements", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingElement=wall, RelatedElement=target)
        self.touch(wall)

    def reached_roof(self, wall):
        """The roof a wall is connected to by extend_walls (connect_to), or None."""
        return next((r.RelatedElement for r in (getattr(wall, "ConnectedTo", None) or ())
                     if r.is_a() == "IfcRelConnectsElements" and r.RelatedElement is not None and r.RelatedElement.is_a("IfcRoof")), None)

    @staticmethod
    def body_item(element):
        """An element's Body representation and its one item, or (None, None)."""
        rep = getattr(element, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        return (bodies[0], items[0]) if len(items) == 1 else (None, None)

    def wall_clips(self, wall):
        """The planes along which extend_walls clipped a wall under a roof, as (point, normal) in the wall's own coordinates (file
        units, _cs_clip_chain); [] for a wall that is not clipped so."""
        rep, item = self.body_item(wall)
        return (_cs_clip_chain(item)[1] or []) if item is not None and item.is_a("IfcBooleanClippingResult") else []

    def unclip(self, wall):
        """Take the roof's clipping off a wall (wall_clips): its body is its box again, as create_wall draws it."""
        rep, item = self.body_item(wall)
        inner, planes = _cs_clip_chain(item) if item is not None else (None, None)
        if planes:
            self.replace_item(rep, item, inner)
            rep.RepresentationType = "SweptSolid"

    def roof_faces(self, roof):
        """The faces of a roof of create_roof's form, its own roof slabs (not a dormer's): for each the matrix of its underside's plane
        (its body's position, absolute, file units; the Axis is the normal and points up) and its outline in plan, absolute (x, y);
        a refusal for a roof whose faces have another form."""
        faces = []
        for slab in [o for r in (getattr(roof, "IsDecomposedBy", None) or ()) for o in r.RelatedObjects if o.is_a("IfcSlab")]:
            rep, item = self.body_item(slab)
            curve = getattr(getattr(item, "SweptArea", None), "OuterCurve", None) if item is not None and item.is_a("IfcExtrudedAreaSolid") else None
            A = _cs_compose(_cs_placement(slab.ObjectPlacement), _cs_axes(item.Position)) if curve is not None and curve.is_a("IfcPolyline") and self.movable(slab) else None
            if A is None or A[2][2] < 0.05:
                raise DataspatiumError("slab #%d %r of roof #%d is not a face of create_roof's form (one outline in its own sloping plane, extruded), so the walls cannot be fitted under it; change their height with edit_element"
                                       % (slab.id(), _ifc_text(slab.Name) or "", roof.id()))
            outline = [_cs_at(A, ([float(c) for c in q.Coordinates] + [0.0, 0.0])[:2] + [0.0]) for q in curve.Points]
            faces.append((A, [(v[0], v[1]) for v in outline]))
        if not faces:
            raise DataspatiumError("roof #%d %r has no roof slabs, so it has no underside to extend walls to" % (roof.id(), _ifc_text(roof.Name) or ""))
        return faces

    def roof_fit(self, wall, roof, faces):
        """How a wall of create_wall's form fits under a roof's faces (roof_faces): its height in metres, up to the highest point of the
        roof's underside over its footprint, and the faces' planes in its own coordinates (point, normal, x direction; file units) that
        come below that height and so clip it; a refusal for a wall that does not stand under the roof, that the roof comes down to, or
        whose openings would reach above the roof's underside."""
        from itertools import combinations
        s = self.scale
        f = self.wall_frame(wall)
        W = _cs_placement(wall.ObjectPlacement)
        planes = [(L[3], L[2], L[0]) for L in (_cs_compose(_cs_invert(W), A) for A, _ in faces)]
        p = f["box"].SweptArea
        cx, cy = [float(c) for c in p.Position.Location.Coordinates][:2]
        x0, x1, y0, y1 = cx - float(p.XDim) / 2.0, cx + float(p.XDim) / 2.0, cy - float(p.YDim) / 2.0, cy + float(p.YDim) / 2.0
        z0 = f["base"]
        mid = _cs_at(W, ((x0 + x1) / 2.0, cy, z0))
        if not any(_cs_in_or_near(outline, (mid[0], mid[1]), self.u(f["thickness"] / 2.0 + 0.001)) for _, outline in faces):
            raise DataspatiumError("wall #%d does not stand under roof #%d" % (wall.id(), roof.id()))

        def under(x, y):
            return min(_cs_plane_z(q, n, x, y) for q, n, _ in planes)
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        points = list(corners)
        for i in range(4):  # where two faces' planes cross the footprint's edges
            a, b = corners[i], corners[(i + 1) % 4]
            for (qa, na, _), (qb, nb, _) in combinations(planes, 2):
                d0 = _cs_plane_z(qa, na, *a) - _cs_plane_z(qb, nb, *a)
                d1 = _cs_plane_z(qa, na, *b) - _cs_plane_z(qb, nb, *b)
                if d0 * d1 < 0:
                    t = d0 / (d0 - d1)
                    points.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        grads = [(-n[0] / n[2], -n[1] / n[2], _cs_plane_z(q, n, 0.0, 0.0)) for q, n, _ in planes]
        for (ga, gb, gc) in combinations(grads, 3):  # where three faces meet over the footprint, as at the top of a hipped roof
            a11, a12, b1 = ga[0] - gb[0], ga[1] - gb[1], gb[2] - ga[2]
            a21, a22, b2 = ga[0] - gc[0], ga[1] - gc[1], gc[2] - ga[2]
            det = a11 * a22 - a12 * a21
            if abs(det) > 1e-12:
                x, y = (b1 * a22 - a12 * b2) / det, (a11 * b2 - a21 * b1) / det
                if x0 <= x <= x1 and y0 <= y <= y1:
                    points.append((x, y))
        top = max(under(x, y) for x, y in points)
        low = min(under(x, y) for x, y in corners)
        if (low - z0) * s < self.MIN_WALL:
            raise DataspatiumError("roof #%d comes down to %.4g m above the base of wall #%d: the wall must stand wholly under the roof" % (roof.id(), (low - z0) * s, wall.id()))
        tol = self.u(0.001)
        for rel in getattr(wall, "HasOpenings", None) or ():
            o = rel.RelatedOpeningElement
            box = self.opening_box(o, wall)
            if box is not None and box[3] > min(under(x, y) for x in (box[0], box[1]) for y in (y0, y1)) + tol:
                raise DataspatiumError("opening #%d %r in wall #%d would reach above the underside of roof #%d; lower it first with edit_element (height, sill), or ask the person what to do with it"
                                       % (o.id(), _ifc_text(o.Name) or "", wall.id(), roof.id()))
        cuts = [(q, n, xd) for q, n, xd in planes if min(_cs_plane_z(q, n, x, y) for x, y in corners) < top - self.u(1e-6)]
        return (top - z0) * s, cuts

    def fit_to_roof(self, wall, roof, faces=None):
        """Fit a wall under a roof (roof_fit): its height up to the roof's underside, its body clipped along the faces that come below
        that (an IfcBooleanClippingResult DIFFERENCE with an IfcHalfSpaceSolid on each face's plane, the representation's type
        Clipping) and its IfcRelConnectsElements to the roof (connect_to)."""
        height, cuts = self.roof_fit(wall, roof, faces if faces is not None else self.roof_faces(roof))
        self.edit_wall(wall, {"height": round(height, 9)}, fitted=True)
        rep, item = self.body_item(wall)
        outer = item
        for q, n, xd in cuts:
            plane = self.m.createIfcPlane(self.m.createIfcAxis2Placement3D(self.point(*[round(c, 9) for c in q]), self.direction(*[round(c, 12) for c in n]),
                                                                           self.direction(*[round(c, 12) for c in xd])))
            outer = self.m.createIfcBooleanClippingResult("DIFFERENCE", outer, self.m.createIfcHalfSpaceSolid(plane, False))
        if outer is not item:
            self.replace_item(rep, item, outer)
            rep.RepresentationType = "Clipping"
        self.connect_to(wall, roof)

    def op_create_footings(self, op):
        """A strip footing under each wall of ids (Bonsai's footing along walls, PLAN 15 b): an IfcFooting STRIP_FOOTING in the wall's
        storey, width wide and depth deep, centred under the wall's body with its top at the wall's base, named name or Footing.
        With type (an IfcFootingType whose profile is a rectangle, define_type's) its width and depth are the profile's, it takes the
        type, its body is the profile swept along it with an IfcMaterialProfileSetUsage and an Axis through the profile's centre, as
        IFC4.3 asks of a profiled element (IFC4 and later). Footings of this step whose walls meet are joined as walls are (join_walls):
        at an L the footing of the longer (then older) wall reaches half the other's width past the corner and the other
        stops half the first's width short of it, at a T the abutting footing stops at the other's side, and each joint gets an
        IfcRelConnectsPathElements. Answers one ref per wall, in order."""
        typ = self.element_type(op, "IfcFooting")
        profile, profiles = None, None
        if typ is not None:
            profiles = self.type_material(typ, "IfcMaterialProfileSet") if self.m.schema != "IFC2X3" else None
            items = list(profiles.MaterialProfiles or ()) if profiles is not None else []
            profile = items[0].Profile if len(items) == 1 else None
            if profile is None or not profile.is_a("IfcRectangleProfileDef"):
                raise DataspatiumError("type %r has no rectangular profile, which gives the footings their width and depth; give define_type a footing type with profile rectangle, or leave type null"
                                       % _ifc_text(typ.Name))
            sizes = {"width": float(profile.XDim) * self.scale, "depth": float(profile.YDim) * self.scale}
            for key, value in sizes.items():
                if op.get(key) is not None and abs(_cs_num(op, key, positive=True) - value) > 0.0005:
                    raise DataspatiumError("%s %g m differs from the %g m of the profile of type %r; leave %s null" % (key, _cs_num(op, key), value, _ifc_text(typ.Name), key))
            width, depth = sizes["width"], sizes["depth"]
        else:
            width = _cs_num(op, "width", positive=True)
            depth = _cs_num(op, "depth", positive=True)
        walls = self.elements(op)
        if len({w.id() for w in walls}) != len(walls):
            raise DataspatiumError("ids must not name a wall twice")
        runs = []
        for w in walls:
            if self.edit_kind(w) != "wall":
                raise DataspatiumError("%s #%d %r is not a wall: create_footings puts footings under walls" % (w.is_a(), w.id(), _ifc_text(getattr(w, "Name", None)) or ""))
            f = self.wall_frame(w)
            a, u, _n, length, off = self.wall_line(f)
            runs.append({"wall": w, "f": f, "a": a, "u": u, "length": length, "off": off, "cut": [0.0, 0.0], "joints": []})
        self.footing_joints(runs, width)
        made = []
        for r in runs:
            f, a, u = r["f"], r["a"], r["u"]
            lo, hi = -r["cut"][0], r["length"] + r["cut"][1]
            storey = f["storey"]
            footing = self.root("IfcFooting", op.get("name") or "Footing")
            footing.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(a[0]), self.u(a[1]), f["z"], u[0], u[1])
            if profile is None:
                footing.Representation = self.box(self.u(hi - lo), self.u(width), self.u(depth), self.u(lo), self.u(r["off"] - width / 2.0), f["base"] - self.u(depth))
            else:
                centre = (self.u(lo), self.u(r["off"]), f["base"] - self.u(depth / 2.0))
                position = self.m.createIfcAxis2Placement3D(self.point(*centre), self.direction(1, 0, 0), self.direction(0, 1, 0))
                solid = self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), self.u(hi - lo))
                footing.Representation = self.shape(solid)
                end = (self.u(hi), centre[1], centre[2])
                line = self.m.createIfcPolyline([self.point(*centre), self.point(*end)])
                footing.Representation.Representations = list(footing.Representation.Representations) + [self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve3D", [line])]
            if typ is None:
                self.predefined(footing, "STRIP_FOOTING")
            else:
                self.element_predefined(footing, typ, "STRIP_FOOTING" if str(getattr(typ, "PredefinedType", "") or "") in ("", "NOTDEFINED") else None)
            self.contain(footing, storey)
            self.register(footing, storey)
            if typ is not None:
                self.relate_type(footing, typ)
                self.associate(footing, self.m.create_entity("IfcMaterialProfileSetUsage", ForProfileSet=profiles, CardinalPoint=5))
            made.append(footing)
        import ifcopenshell.guid
        for i, r in enumerate(runs):
            for j, mine, theirs in r["joints"]:
                self.m.create_entity("IfcRelConnectsPathElements", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingElement=made[i],
                                     RelatedElement=made[j], RelatingConnectionType=mine, RelatedConnectionType=theirs, RelatingPriorities=[], RelatedPriorities=[])

    FOOTING_REACH = 0.001

    def footing_joints(self, runs, width):
        """Where the walls of create_footings meet, by their axes in the storey's plane: an end at another's end (not in line) is an L,
        an end on another's axis between its ends a T. Sets each run's cut (metres added at its start and end, negative to stop
        short) and joints (other run, this one's and the other's connection type), the relating run holding the joint: at an L the
        wall that is longer, then older; at a T the abutting one."""
        tol = self.FOOTING_REACH
        def ends(r):
            a, u, l = r["a"], r["u"], r["length"]
            return ((0, a), (1, (a[0] + u[0] * l, a[1] + u[1] * l)))
        for i, r in enumerate(runs):
            for j, q in enumerate(runs):
                if i >= j or r["f"]["storey"].id() != q["f"]["storey"].id():
                    continue
                if abs(r["u"][0] * q["u"][1] - r["u"][1] * q["u"][0]) < 1e-6:
                    continue  # in line or parallel: no corner
                for k, p in ends(r):
                    for m, s in ends(q):
                        if math.dist(p, s) <= tol:
                            main, other = (r, q) if (r["length"], -r["wall"].id()) >= (q["length"], -q["wall"].id()) else (q, r)
                            mk, ok = (k, m) if main is r else (m, k)
                            main["cut"][mk] += width / 2.0
                            other["cut"][ok] -= width / 2.0
                            mi, oi = (i, j) if main is r else (j, i)
                            main["joints"].append((oi, ("ATSTART", "ATEND")[mk], ("ATSTART", "ATEND")[ok]))
                for (abut, ai), (through, ti) in (((r, i), (q, j)), ((q, j), (r, i))):
                    for k, p in ends(abut):
                        d = (p[0] - through["a"][0], p[1] - through["a"][1])
                        along = d[0] * through["u"][0] + d[1] * through["u"][1]
                        across = abs(d[0] * through["u"][1] - d[1] * through["u"][0])
                        if across <= tol and tol < along < through["length"] - tol:
                            abut["cut"][k] -= width / 2.0
                            abut["joints"].append((ti, ("ATSTART", "ATEND")[k], "ATPATH"))

    @staticmethod
    def type_of(e):
        """The id of an element's type, or None."""
        return next((r.RelatingType.id() for r in (getattr(e, "IsTypedBy", None) or ()) if r.RelatingType is not None), None)

    def rehost(self, opening, old, new):
        """Move an opening with its doors and windows from the wall old to the wall new, keeping its place in the world and its
        GlobalId: its IfcRelVoidsElement names new, and its placement, and a door's or window's placed in old, are written relative
        to new's."""
        target = new.ObjectPlacement
        inv = _cs_invert(_cs_placement(target))
        for x in [opening] + [fr.RelatedBuildingElement for fr in (getattr(opening, "HasFillings", None) or ())]:
            pl = getattr(x, "ObjectPlacement", None)
            if pl is None or not pl.is_a("IfcLocalPlacement") or pl.PlacementRelTo is None or pl.PlacementRelTo.id() != old.ObjectPlacement.id():
                continue
            world = _cs_placement(pl)
            pl.PlacementRelTo = target
            self.set_local(pl, _cs_compose(inv, world))
            self.touch(x)
        for r in (getattr(opening, "VoidsElements", None) or ()):
            r.RelatingBuildingElement = new
        self.touch(opening)

    # -- assemblies and rows (1.31.0, catalogue 1.27.0; phase K3 of the course rebuild)
    MAX_ARRAY = 200  # the most elements in a row of array_elements, the original included

    @staticmethod
    def whole_of(e):
        """The element e is a part of (IfcRelAggregates), or None."""
        return next((r.RelatingObject for r in (getattr(e, "Decomposes", None) or ()) if r.is_a("IfcRelAggregates")), None)

    def reparent(self, e, target):
        """e's placement made relative to the placement `target`, keeping where e lies in the world."""
        pl = e.ObjectPlacement
        if pl.PlacementRelTo is not None and pl.PlacementRelTo.id() == target.id():
            return
        world = _cs_placement(pl)
        pl.PlacementRelTo = target
        self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(target)), world))

    def assembly_parts(self, parts, storey, assembly=None):
        """The elements that can be parts of an assembly in the storey, each once: elements of that storey that are parts of no whole,
        neither an opening nor a door or window in one, and not the assembly or a whole it is a part of."""
        done = []
        for e in parts:
            label = "%s #%d %r" % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "")
            if not e.is_a("IfcElement") or e.is_a("IfcFeatureElement") or getattr(e, "FillsVoids", None):
                raise DataspatiumError("%s is not made a part: an assembly has elements as parts, not openings, nor the doors and windows that fill them (they go with their wall)" % label)
            if assembly is not None and (e.id() == assembly.id() or any(w.id() == e.id() for w in self.wholes(assembly))):
                raise DataspatiumError("%s is the assembly or a whole it is a part of, so it cannot be a part of it" % label)
            whole = self.whole_of(e)
            if whole is not None:
                raise DataspatiumError("%s is a part of the %s %r already%s" % (label, whole.is_a(), _ifc_text(whole.Name) or "",
                                       "; take it out with remove_assembly first" if whole.is_a("IfcElementAssembly") else ", which keeps its parts"))
            c = self.container(e)
            if c is None or storey is None or c.id() != storey.id():
                raise DataspatiumError("%s lies in %s, not in %s, where the assembly stands; an assembly's parts share its storey" % (
                    label, _ifc_text(getattr(c, "Name", None)) or "no storey", _ifc_text(getattr(storey, "Name", None)) or "no storey"))
            if not self.movable(e):
                raise DataspatiumError("%s has no local placement to place in the assembly" % label)
            if all(e.id() != x.id() for x in done):
                done.append(e)
        return done

    def join_assembly(self, assembly, parts):
        """Make elements parts of an assembly (assembly_parts): taken out of their storey, which they stand in through the assembly
        (IFC: a part of an aggregate is not contained itself), aggregated by its IfcRelAggregates in the order given, and their
        placements made relative to the assembly's, keeping where they lie (one placed in another part's stays so)."""
        import ifcopenshell.guid
        done = self.assembly_parts(parts, self.container(assembly), assembly)
        for e in done:
            for r in list(getattr(e, "ContainedInStructure", None) or ()):
                rest = [x for x in r.RelatedElements if x.id() != e.id()]
                if rest:
                    r.RelatedElements = rest
                else:
                    self.m.remove(r)
        ids = {e.id() for e in done}
        for e in done:
            if not any(y.id() in ids and y.id() != e.id() and e.ObjectPlacement.PlacementRelTo == y.ObjectPlacement for y in done):
                self.reparent(e, assembly.ObjectPlacement)
            self.touch(e)
        rel = next((r for r in (getattr(assembly, "IsDecomposedBy", None) or ()) if r.is_a("IfcRelAggregates")), None)
        if rel is None:
            self.m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingObject=assembly, RelatedObjects=done)
        else:
            rel.RelatedObjects = list(rel.RelatedObjects) + done

    def wholes(self, e):
        """The wholes e is a part of, the nearest first."""
        out = []
        w = self.whole_of(e)
        while w is not None and len(out) < 64:
            out.append(w)
            w = self.whole_of(w)
        return out

    def assembly_of(self, ref):
        """The IfcElementAssembly a step names (a ref, id or GlobalId)."""
        a = self.entity(ref)
        if not a.is_a("IfcElementAssembly"):
            raise DataspatiumError("%s #%d %r is not an assembly (IfcElementAssembly); make one with create_assembly" % (a.is_a(), a.id(), _ifc_text(getattr(a, "Name", None)) or ""))
        return a

    def assembly_type(self, name, value, object_type):
        """The model's IfcElementAssemblyType of the name, else a new one with the predefined type (null: NOTDEFINED); IFC2X3 has none."""
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("IFC2X3 has no IfcElementAssemblyType; leave type_name null")
        t = next((t for t in self.m.by_type("IfcElementAssemblyType") if str(t.Name or "") == name), None)
        if t is not None:
            return t
        t = self.root("IfcElementAssemblyType", name)
        if value == "USERDEFINED":
            t.ElementType = object_type
        try:
            self.predefined(t, value or "NOTDEFINED")
        except DataspatiumError:
            self.m.remove(t)
            raise
        self.register(t, None, ref=False)
        return t

    def op_create_assembly(self, op):
        """An IfcElementAssembly with a ref whose parts are the elements given (join_assembly): contained in their storey and placed in
        it at the first part's origin, with the storey's axes, without a body of its own. predefined_type is a value of
        IfcElementAssemblyTypeEnum (null: NOTDEFINED; USERDEFINED names object_type); type_name types it with the model's
        IfcElementAssemblyType of that name, or a new one, so that assemblies that are alike, such as copies of a floor's joists,
        share their type (IFC4 and later)."""
        parts = self.elements(op)
        storey = self.container(parts[0])
        if storey is None:
            raise DataspatiumError("%s #%d lies in no storey; an assembly is made of elements contained in one" % (parts[0].is_a(), parts[0].id()))
        s, w = _cs_placement(storey.ObjectPlacement), _cs_placement(getattr(parts[0], "ObjectPlacement", None))
        if s is None or w is None or parts[0].ObjectPlacement is None:
            raise DataspatiumError("the placement of %s #%d or of its storey cannot be read, so the assembly cannot be placed" % (parts[0].is_a(), parts[0].id()))
        at = _cs_at(_cs_invert(s), w[3])
        self.assembly_parts(parts, storey)
        value = str(op.get("predefined_type") or "").strip().upper() or None
        object_type = str(op.get("object_type") or "").strip()[:255]
        e = self.root("IfcElementAssembly", str(op.get("name") or "").strip()[:255] or "Assembly")
        if object_type:
            e.ObjectType = object_type
        name = str(op.get("type_name") or "").strip()[:255]
        try:
            typ = self.assembly_type(name, value, object_type) if name else None
            self.element_predefined(e, typ, value)
        except DataspatiumError:
            self.m.remove(e)  # a refused step leaves no assembly behind
            raise
        e.ObjectPlacement = self.placement(storey.ObjectPlacement, *[round(c, 9) + 0.0 for c in at])
        self.contain(e, storey)
        self.register(e, storey)
        if typ is not None:
            self.relate_type(e, typ)
        self.join_assembly(e, parts)

    def op_remove_assembly(self, op):
        """Assemblies dissolved: their parts contained in the assembly's storey again, their placements made relative to the storey's,
        keeping where they lie, and the assembly removed with its IfcRelAggregates (its type stays, for purge_unused). An assembly
        that is a part of a whole, or that an opening voids, is refused."""
        import ifcopenshell.api.root
        import ifcopenshell.guid
        for a in [self.assembly_of(x.id()) for x in self.elements(op)]:
            label = "assembly #%d %r" % (a.id(), _ifc_text(a.Name) or "")
            storey = self.container(a)
            if self.whole_of(a) is not None or storey is None:
                raise DataspatiumError("%s is %s, so its parts would have no storey of their own; dissolve the whole first" % (label, "a part of a whole" if self.whole_of(a) is not None else "in no storey"))
            if getattr(a, "HasOpenings", None):
                raise DataspatiumError("%s has openings or recesses of its own; delete them, or give them to its parts, first" % label)
            parts = [p for r in (getattr(a, "IsDecomposedBy", None) or ()) if r.is_a("IfcRelAggregates") for p in r.RelatedObjects]
            for p in parts:
                if getattr(p, "ObjectPlacement", None) is not None and p.ObjectPlacement.is_a("IfcLocalPlacement") and p.ObjectPlacement.PlacementRelTo == a.ObjectPlacement:
                    self.reparent(p, storey.ObjectPlacement)
            for r in [r for r in (getattr(a, "IsDecomposedBy", None) or ()) if r.is_a("IfcRelAggregates")]:
                self.m.remove(r)
            if parts:
                rel = next(iter(getattr(storey, "ContainsElements", None) or ()), None)
                if rel is None:
                    self.m.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingStructure=storey, RelatedElements=parts)
                else:
                    rel.RelatedElements = list(rel.RelatedElements) + parts
            for p in parts:
                self.touch(p)
            self.deleted.append(self.record(a, storey))
            self.changed.pop(a.id(), None)
            ifcopenshell.api.root.remove_product(self.m, product=a)

    def op_array_elements(self, op):
        """A row of `count` elements along a line: each element given and count - 1 copies of it, the k-th moved k times (dx, dy, dz)
        metres in its storey's plane, made as copy_elements makes them: ordinary elements with their own GlobalIds and the same
        type, material usage, storey or whole, classes and groups. Nothing records the row (no property set of the core's own), so
        each copy can be changed on its own. With assembly the elements given are made its parts first (join_assembly), so their
        copies are too; copies of a part of any whole are parts of it. Each copy gets a ref: the first copies of the elements given
        first, then the second ones, and so on."""
        count = op.get("count")
        if isinstance(count, bool) or not isinstance(count, (int, float)) or count != int(count) or not 2 <= count <= self.MAX_ARRAY:
            raise DataspatiumError("count is the elements in the row, the original included: a whole number from 2 to %d" % self.MAX_ARRAY)
        count = int(count)
        step = [_cs_num(op, k, 0.0) for k in ("dx", "dy", "dz")]
        if math.hypot(*step) < 0.001:
            raise DataspatiumError("the step dx, dy, dz is 0, so the copies would lie on the elements; give the distance from one to the next")
        given = self.elements(op)
        if (count - 1) * len(given) > self.MAX_IDS:
            raise DataspatiumError("at most %d copies in one step; this row makes %d" % (self.MAX_IDS, (count - 1) * len(given)))
        if op.get("assembly") not in (None, ""):
            a = self.assembly_of(op.get("assembly"))
            self.join_assembly(a, [e for e in given if self.whole_of(e) is None or self.whole_of(e).id() != a.id()])
            self.touch(a)
        for k in range(1, count):
            self.op_copy_elements({"ids": [e.id() for e in given], "dx": k * step[0], "dy": k * step[1], "dz": k * step[2]})

    # -- coverings of rooms and walls (1.32.0, catalogue 1.28.0; phase K4 of the course rebuild: rooms and coverings)
    COVERING_KINDS = ("FLOORING", "CEILING", "CLADDING", "INSULATION", "MEMBRANE")
    SLAB_COVERINGS = ("INSULATION", "MEMBRANE")  # on a slab's top or underside (1.33.0)
    MIN_COVERING_PIECE = 0.01  # m²: a piece of a room's outline between walls smaller than this, or under 1 cm wide, gets no covering

    def op_create_coverings(self, op):
        """A covering (IfcCovering) for each space or wall of ids, with a ref each in their order: FLOORING on a space's floor and
        CEILING under its ceiling, each from the space's own outline less the footprints of its storey's walls (covering_space), or
        CLADDING on a wall's outer face, with holes where its openings go through (covering_wall), or since 1.33.0 INSULATION or
        MEMBRANE on a slab's top or underside, a roof's slab too, with holes where its openings go through (covering_slab). Its thickness is that of its type's
        layers (an IfcCoveringType, define_type's covering) or `thickness`; its PredefinedType is predefined_type, or its type's.
        The covering covers its host as cover writes it: in IFC4 and later contained in the space (the deprecated IfcRelCoversSpaces
        and IfcRelCoversBldgElements are not written, rule IFC102) or aggregated by the wall it clads, and in IFC2X3 contained in the
        storey with IfcRelCoversSpaces or IfcRelCoversBldgElements. A typed covering gets the type's layers as an
        IfcMaterialLayerSetUsage with its first layer at the exposed face, and every covering Qto_CoveringBaseQuantities. Every host is
        read before anything is made, so a refused step leaves nothing behind."""
        hosts = self.elements(op)
        if len({e.id() for e in hosts}) != len(hosts):
            raise DataspatiumError("ids must not name a space or a wall twice")
        typ = self.element_type(op, "IfcCovering")
        own = str(getattr(typ, "PredefinedType", None) or "") if typ is not None else ""
        kind = str(op.get("predefined_type") or "").strip().upper() or (own if own in self.COVERING_KINDS else "")
        if kind not in self.COVERING_KINDS:
            raise DataspatiumError("predefined_type must be FLOORING, CEILING or CLADDING (or INSULATION or MEMBRANE on a slab)%s"
                                   % ((", since type %r is %s" % (_ifc_text(typ.Name), own or "NOTDEFINED")) if typ is not None and not op.get("predefined_type") else ""))
        if own not in ("", "NOTDEFINED", kind):
            raise DataspatiumError("type %r is a covering of %s, not %s; give a type of %s or NOTDEFINED, or leave predefined_type null" % (_ifc_text(typ.Name), own, kind, kind))
        layers = self.type_layers(typ) if typ is not None else None
        total = round(sum(float(x.LayerThickness or 0.0) for x in (layers.MaterialLayers if layers is not None else ())) * self.scale, 9)
        if total > 0:
            if op.get("thickness") is not None and abs(_cs_num(op, "thickness", positive=True) - total) > 0.0005:
                raise DataspatiumError("thickness %g m differs from the %g m of the layers of type %r; leave thickness null" % (_cs_num(op, "thickness"), total, _ifc_text(typ.Name)))
            thickness = total
        else:
            if op.get("thickness") is None:
                raise DataspatiumError("thickness is required (metres) without a covering type with material layers")
            thickness = _cs_num(op, "thickness", positive=True)
        if thickness > self.MAX_LAYERS_THICKNESS:
            raise DataspatiumError("thickness is at most %g m" % self.MAX_LAYERS_THICKNESS)
        height = None if op.get("height") is None else _cs_num(op, "height", positive=True)
        if height is not None and kind in ("FLOORING",) + self.SLAB_COVERINGS:
            raise DataspatiumError("%s; height is for CEILING (its underside above the floor) and CLADDING"
                                   % ("a flooring lies on the space's floor" if kind == "FLOORING" else "%s lies on the slab's face" % kind))
        if height is not None and height > self.MAX_DEPTH:
            raise DataspatiumError("height is at most %g m" % self.MAX_DEPTH)
        side = op.get("side")
        if side is not None and kind in self.SLAB_COVERINGS and side not in ("top", "bottom"):
            raise DataspatiumError("side is top or bottom for %s: the face of the slab it lies on (null: top)" % kind)
        if side is not None and kind not in self.SLAB_COVERINGS and (kind != "CLADDING" or side not in ("left", "right")):
            raise DataspatiumError("side is left or right, for CLADDING only: the face of the wall seen from its start toward its end; null takes its outer face"
                                   " (top or bottom for INSULATION and MEMBRANE on a slab)")
        levels = {k: None if op.get(k) is None else _cs_num(op, k) for k in ("base", "top")}  # metres above the storey (1.33.0)
        if any(v is not None for v in levels.values()):
            if kind != "CLADDING":
                raise DataspatiumError("base and top are for CLADDING only: the levels, metres above the wall's storey, between which it covers the wall")
            if levels["top"] is not None and height is not None:
                raise DataspatiumError("give top or height, not both: top is the cladding's upper edge above the storey, height its height from its base")
            if any(not math.isfinite(v) or abs(v) > self.MAX_DEPTH for v in levels.values() if v is not None):
                raise DataspatiumError("base and top are at most %g m from the storey" % self.MAX_DEPTH)
            if None not in levels.values() and levels["top"] - levels["base"] < 0.01:
                raise DataspatiumError("top must lie at least 0.01 m above base")
        name = str(op.get("name") or "").strip()[:255] or (_ifc_text(typ.Name) if typ is not None and typ.Name else kind.capitalize())
        for e in hosts:
            if (self.edit_kind(e) != "wall") if kind == "CLADDING" else not e.is_a("IfcSlab") if kind in self.SLAB_COVERINGS else not e.is_a("IfcSpace"):
                break  # refused below, before anything is joined
        else:
            self.join_now()
        ctx, sides = self.bound_context(), {}
        plans = [self.covering_wall(e, thickness, height, side, sides, levels) if kind == "CLADDING" else
                 self.covering_slab(e, thickness, side or "top") if kind in self.SLAB_COVERINGS else self.covering_space(e, kind, thickness, height, ctx)
                 for e in hosts]
        for plan in plans:
            self.make_covering(plan, kind, typ, layers, thickness, name)

    @staticmethod
    def polygons(geometry):
        """The polygons of a shapely geometry (a polygon, or the polygons of a collection)."""
        if geometry.is_empty:
            return []
        if geometry.geom_type == "Polygon":
            return [geometry]
        return [g for part in getattr(geometry, "geoms", ()) for g in _ChangeSet.polygons(part)]

    def covering_pieces(self, geometry, unit=1.0):
        """The pieces of an outline that get a covering: those of at least MIN_COVERING_PIECE and 1 cm wide, largest first; `unit` is
        metres per unit of the geometry."""
        tol = 1e-6 / unit  # opened by a micrometre, so that the rounding of a difference leaves no spike of no width
        geometry = geometry.buffer(-tol, join_style=2).buffer(tol, join_style=2).simplify(tol, preserve_topology=True)
        out = [p for p in self.polygons(geometry) if p.area * unit * unit >= self.MIN_COVERING_PIECE and not p.buffer(-0.005 / unit).is_empty]
        return sorted(out, key=lambda p: -p.area)

    def covering_space(self, space, kind, thickness, height, ctx):
        """What create_coverings makes on a space, before anything is made: the outline in the world's plan (metres), the space's
        outline (prism_of) less the footprints of the walls of its storey that stand at its height (their bodies, or the band the
        topology reads), so that the covering reaches the walls' faces; a flooring's underside at the space's floor, a ceiling's at
        `height` above it or else under the lowest slab above that covers at least half of it (the space's top without one)."""
        from shapely.ops import unary_union
        label = "%s #%d %r" % (space.is_a(), space.id(), _ifc_text(getattr(space, "Name", None)) or "")
        if not space.is_a("IfcSpace"):
            raise DataspatiumError("%s is not a space: FLOORING and CEILING cover spaces (IfcSpace), CLADDING covers walls" % label)
        storey = self.space_storey(space)
        if storey is None:
            raise DataspatiumError("%s lies in no storey, so its covering would have none" % label)
        got = self.prism_of(space)
        if got is None:
            raise DataspatiumError("%s has no body of one outline extruded straight up, so it has no outline to cover; make it with create_spaces" % label)
        outline, bottom, top = got
        feet = self.wall_feet(ctx, storey, bottom, top)
        pieces = self.covering_pieces(outline.difference(feet) if feet is not None else outline)
        if not pieces:
            raise DataspatiumError("nothing of %s's outline lies inside its walls' faces, so there is nothing to cover" % label)
        note = None
        if kind == "FLOORING":
            z0 = bottom
        else:
            net = unary_union(pieces)
            under = [s["z0"] for s in self.ctx_slabs(ctx) if s["z0"] > bottom + 0.1 and s["foot"].intersection(net).area >= net.area / 2.0]
            level = min(under) if under else top
            z0 = bottom + height if height is not None else level - thickness
            if z0 <= bottom + 1e-6:
                raise DataspatiumError("the ceiling of %s would lie on its floor: the room is %g m high under %s and the ceiling %g m thick; give height"
                                       % (label, round(level - bottom, 3), "the slab above" if under else "its top", thickness))
            if height is not None and z0 + thickness > level + 0.0005:
                note = "the ceiling of %s reaches %g m above its floor, past %s at %g m" % (label, round(height + thickness, 3), "the slab above" if under else "the space's top", round(level - bottom, 3))
        parent = space if self.m.schema != "IFC2X3" else storey
        P = _cs_placement(getattr(parent, "ObjectPlacement", None))
        if P is None or abs(P[2][2] - 1.0) > 1e-6:
            raise DataspatiumError("the placement of %s does not stand upright in the world, so the covering cannot be placed in it" % ("space %s" % label if parent is space else "its storey"))
        return {"host": space, "storey": storey, "parent": parent, "P": P, "pieces": pieces, "z0": z0, "note": note}

    def wall_feet(self, ctx, storey, bottom, top):
        """The footprints (world's plan, metres) of the walls of a storey that stand between the heights bottom and top (metres in the
        world): their bodies (prism_of), or the band the topology reads, as one shapely geometry closed over the rounding where they
        meet; None without any. A room separation line has no footprint. Kept in ctx for the step's other rooms."""
        from shapely.ops import unary_union
        key = (storey.id(), round(bottom, 6), round(top, 6))
        if key in ctx.setdefault("feet", {}):
            return ctx["feet"][key]
        feet = []
        for w in self.ctx_walls(ctx, storey):
            if w["w"] <= 0:
                continue
            prism = self.prism_of(w["e"])
            z0, z1 = (prism[1], prism[2]) if prism is not None else (w["z"] or (bottom, top))
            if z0 < top - 1e-6 and z1 > bottom + 1e-6:
                feet.append(prism[0] if prism is not None else w["band"])
        ctx["feet"][key] = unary_union([x.buffer(1e-6, join_style=2) for x in feet]).buffer(-1e-6, join_style=2) if feet else None  # walls that meet as one
        return ctx["feet"][key]

    def room_inside(self, room, storey, ctx, bottom, top):
        """The outline of a room's space (B-145, 1.33.0): the room the topology reads from the walls' axes (room["polygon"]) less the
        footprints of the storey's walls that stand between bottom and top (wall_feet), so that the space reaches the walls' inner
        faces and does not overlap them, as IFC defines a space's floor area; the largest piece, counter-clockwise. The room's own
        polygon when nothing of it is left inside the walls (a room the walls' bodies fill)."""
        from shapely.geometry.polygon import orient
        poly = room["polygon"]
        feet = self.wall_feet(ctx, storey, bottom, top)
        if feet is None:
            return poly
        tol = 1e-6  # opened by a micrometre, so that the rounding of a difference leaves no spike of no width
        rest = poly.difference(feet).buffer(-tol, join_style=2).buffer(tol, join_style=2).simplify(tol, preserve_topology=True)
        pieces = [g for g in self.polygons(rest) if g.area > TOPOLOGY_MIN_ROOM / 10.0]
        if not pieces:
            return poly
        return orient(max(pieces, key=lambda g: g.area), sign=1.0)

    def covering_slab(self, slab, thickness, side):
        """What create_coverings makes on a slab (INSULATION or MEMBRANE, 1.33.0), before anything is made: its slab's profile in the
        profile's plane (slab_plane, a roof's sloped slab too) less the openings through it (create_slab_opening's; recesses stay
        covered), laid on its top or its underside (side), `thickness` metres thick at right angles to it. A slab whose body is not
        one extruded profile with straight edges, or is clipped (an IfcBooleanResult), is refused."""
        from shapely.ops import unary_union
        label = "%s #%d %r" % (slab.is_a(), slab.id(), _ifc_text(getattr(slab, "Name", None)) or "")
        if not slab.is_a("IfcSlab"):
            raise DataspatiumError("%s is not a slab: INSULATION and MEMBRANE cover slabs and roof slabs (IfcSlab), CLADDING covers walls, FLOORING and CEILING cover spaces" % label)
        f = self.slab_plane(slab, refuse=False)
        rep = getattr(slab, "Representation", None)
        if f is None or any(i.is_a("IfcBooleanResult") for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body" for i in (r.Items or ())):
            raise DataspatiumError("%s is not one extruded profile with straight edges, as create_slab and create_roof draw it, so the app cannot lay a covering on its face" % label)
        n = 1.0 if f["world"][2][2] > 0 else -1.0  # the profile plane's normal up or down
        low, high = sorted(n * v for v in f["faces"])  # its faces, heights along the normal turned up
        t = self.u(thickness)
        tol, holes = self.u(0.001), []
        for rel in getattr(slab, "HasOpenings", None) or ():
            got = self.slab_hole(rel.RelatedOpeningElement, slab, f)
            if got is not None and min(n * got[1], n * got[2]) <= low + tol and max(n * got[1], n * got[2]) >= high - tol:
                holes.append(got[0])
        outline = f["outline"]
        sx, sy, sz = f["sweep"]
        if abs(n * (high if side == "top" else low) - sz) < tol and abs(sz) > tol:
            from shapely.affinity import translate
            outline = translate(outline, sx, sy)  # the extruded face: the profile moved along the extrusion, as a plumb-cut roof slab's top
        pieces = self.covering_pieces(outline.difference(unary_union(holes)) if holes else outline, self.scale)
        if not pieces:
            raise DataspatiumError("nothing of %s's %s is left to cover" % (label, side))
        return {"host": slab, "storey": f["storey"], "f": f, "n": n, "z0": high if side == "top" else low - t, "pieces": pieces,
                "gross": outline.area, "side": side, "external": False, "note": None}

    def covering_wall(self, wall, thickness, height, side, sides, levels=None):
        """What create_coverings makes on a wall of create_wall's form (wall_frame), before anything is made: the cladding's outline in
        the wall's own vertical plane (x along it, z up, file units), from end to end of its body and from its base up its height (or
        `height`), or between the levels base and top (metres above the storey, which must lie within the wall's body), less the openings through it (create_opening's boxes; recesses are left whole) and clipped under the roof planes a
        wall that extend_walls fitted under a roof has, at the cladding's middle; on `side` of the wall, or on its outer face as the
        topology of its storey finds it (outer_side)."""
        from shapely.geometry import Polygon, box
        label = "%s #%d %r" % (wall.is_a(), wall.id(), _ifc_text(getattr(wall, "Name", None)) or "")
        if self.edit_kind(wall) != "wall":
            raise DataspatiumError("%s is not a wall: CLADDING covers walls (IfcWall), FLOORING and CEILING cover spaces" % label)
        f = self.wall_frame(wall)
        p, depth = f["box"].SweptArea, float(f["box"].Depth)
        cx, cy = (float(c) for c in p.Position.Location.Coordinates[:2])
        x0, x1 = cx - float(p.XDim) / 2.0, cx + float(p.XDim) / 2.0
        low, high = f["base"], f["base"] + depth
        lift = f["rel"][3][2]  # the wall's placement above its storey
        base, top = (levels or {}).get("base"), (levels or {}).get("top")
        zb = self.u(base) - lift if base is not None else low
        zt = self.u(top) - lift if top is not None else (zb + self.u(height) if height is not None else high)
        if (base is not None or top is not None) and (zb < low - self.u(0.0005) or zt > high + self.u(0.0005) or zt - zb < self.u(0.01)):
            raise DataspatiumError("the cladding of %s from %g to %g m above storey %r would not lie on the wall, whose body goes from %g to %g m"
                                   % (label, round((zb + lift) * self.scale, 4), round((zt + lift) * self.scale, 4), _ifc_text(f["storey"].Name),
                                      round((low + lift) * self.scale, 4), round((high + lift) * self.scale, 4)))
        external = side is None
        side = side or self.outer_side(wall, f, sides, label)
        t = self.u(thickness)
        face = cy - float(p.YDim) / 2.0 if side == "right" else cy + float(p.YDim) / 2.0
        middle = face - t / 2.0 if side == "right" else face + t / 2.0
        x0, x1 = self.cladding_run(wall, f, x0, x1, face, -1.0 if side == "right" else 1.0, t, sides)
        whole = box(x0, zb, x1, zt)
        for q, n in self.wall_clips(wall):
            low = zb - (zt - zb) - 1.0
            a, b = x0 - 1.0, x1 + 1.0
            whole = whole.intersection(Polygon([(a, low), (b, low), (b, _cs_plane_z(q, n, b, middle)), (a, _cs_plane_z(q, n, a, middle))]))
        net, unread = whole, 0
        for v in (getattr(wall, "HasOpenings", None) or ()):
            o = v.RelatedOpeningElement
            if self.is_recess(o):
                continue
            b = self.opening_box(o, wall)
            if b is None:
                unread += 1
                continue
            net = net.difference(box(b[0], b[2], b[1], b[3]))
        pieces = self.covering_pieces(net, self.scale)
        if not pieces:
            raise DataspatiumError("nothing of %s's %s face is left to clad" % (label, side))
        note = ("the cladding of %s covers %d opening%s whose body is not create_opening's box" % (label, unread, "" if unread == 1 else "s")) if unread else None
        return {"host": wall, "storey": f["storey"], "f": f, "pieces": pieces, "gross": whole.area, "side": side, "face": face, "external": external, "note": note}

    def cladding_run(self, wall, f, x0, x1, face, out, t, cache):
        """From where to where along a wall (its x, file units) its cladding runs: along the stretch of its face where the walls of
        its storey (their bodies' footprints) lie behind the face and none in front of it, so that it also covers the end faces of
        the walls joined to it at a corner, and past the corner at the wall's end by the cladding's thickness where the face turns
        away, so that walls drawn one after another clad each outer corner once. `out` is +1 when the face looks toward the wall's
        +y (left), -1 toward -y (right)."""
        from shapely.affinity import affine_transform, translate
        from shapely.geometry import LineString, Point
        from shapely.ops import linemerge, unary_union
        storey, s = f["storey"], self.scale
        key = ("feet", storey.id())
        if key not in cache:
            feet = [self.prism_of(w) for w in _storey_walls(storey)]
            # closed over the rounding between walls that meet, so that the walls of a corner read as one outline
            cache[key] = unary_union([x[0].buffer(1e-6, join_style=2) for x in feet if x is not None]).buffer(-1e-6, join_style=2)
        W = _cs_placement(wall.ObjectPlacement)
        if cache[key].is_empty or W is None:
            return x0, x1
        inv = _cs_invert(W)
        o, ex, ey = (_cs_at(inv, (x / s, y / s, 0.0)) for x, y in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))
        feet = affine_transform(cache[key], [ex[0] - o[0], ey[0] - o[0], ex[1] - o[1], ey[1] - o[1], o[0], o[1]])  # into the wall's own plan
        eps, reach = self.u(0.001), (x1 - x0) + self.u(1000.0)
        inner = face - out * eps

        def covered(y):
            return feet.intersection(LineString([(x0 - reach, y), (x1 + reach, y)]))
        # What stands in front, brought onto the line behind the face (2 eps away) before it is taken off, so that a face set back in
        # line with its neighbours' bodies, or running on along an inner wall, stops where they stand in front (1.33.0).
        run = covered(inner).difference(translate(covered(face + out * eps), yoff=-2.0 * out * eps).buffer(eps / 2.0, cap_style=2))
        if run.geom_type == "MultiLineString":
            run = linemerge(run)  # the pieces that meet, such as the end face of a wall joined at a corner and the face itself, as one
        own = LineString([(x0, inner), (x1, inner)])
        parts = [g for g in getattr(run, "geoms", [run]) if g.geom_type == "LineString" and not g.is_empty]
        mine = max(parts, key=lambda g: g.intersection(own).length, default=None)
        if mine is None or mine.intersection(own).length <= eps:
            return x0, x1
        lo, hi = min(c[0] for c in mine.coords), max(c[0] for c in mine.coords)
        line = f["line"]
        forward = line[1][0] >= line[0][0]
        if not feet.contains(Point((hi + eps) if forward else (lo - eps), inner)):
            hi, lo = (hi + t, lo) if forward else (hi, lo - t)
        return lo, hi

    def outer_side(self, wall, f, sides, label):
        """The side (left or right, seen from the wall's start toward its end) on which a wall's outer face lies: the side away from the
        rooms its storey's topology finds, for a wall that topology finds external; a refusal that asks for side otherwise."""
        from shapely.geometry import Point
        from shapely.ops import unary_union
        storey = f["storey"]
        if storey.id() not in sides:
            try:
                rec = next((r for r in _ifc_topology(self.m, storeys={_ifc_text(storey.Name)}, shapes=True) if r["_storey"].id() == storey.id()), None)
            except DataspatiumError:
                rec = None
            rooms = [r["polygon"] for r in rec["rooms"]] if rec else []
            sides[storey.id()] = (unary_union(rooms) if rooms else None, {x["wall"] for x in rec["external"]} if rec else set())
        rooms, external = sides[storey.id()]
        if rooms is None:
            raise DataspatiumError("the walls of storey %r enclose no room, so the outer face of %s is not known; give side, left or right seen from its start toward its end" % (_ifc_text(storey.Name), label))
        if wall.id() not in external:
            raise DataspatiumError("%s is not an outer wall of the rooms of storey %r; give side, left or right seen from its start toward its end, for the face to clad" % (label, _ifc_text(storey.Name)))
        a, u, n, length, off = self.wall_line(f)
        d = f["thickness"] / 2.0 + 0.05
        inside = []
        for k in (1.0, -1.0):
            x, y = a[0] + u[0] * length / 2.0 + n[0] * (off + k * d), a[1] + u[1] * length / 2.0 + n[1] * (off + k * d)
            w = _cs_at(f["S"], (x / self.scale, y / self.scale, 0.0))
            inside.append(rooms.contains(Point(w[0] * self.scale, w[1] * self.scale)))
        if inside == [True, False]:
            return "right"
        if inside == [False, True]:
            return "left"
        raise DataspatiumError("the rooms of storey %r lie on %s side of %s, so its outer face is not known; give side, left or right seen from its start toward its end"
                               % (_ifc_text(storey.Name), "both" if all(inside) else "neither", label))

    def matrix_placement(self, parent, m):
        """An IfcLocalPlacement relative to `parent` (a placement) with the axes and origin of the matrix m (file units)."""
        r = [[round(c, 9) + 0.0 for c in v] for v in m]
        return self.m.createIfcLocalPlacement(parent, self.m.createIfcAxis2Placement3D(self.point(*r[3]), self.direction(*r[2]), self.direction(*r[0])))

    def covering_profile(self, poly, at):
        """An IfcArbitraryClosedProfileDef of a shapely polygon (IfcArbitraryProfileDefWithVoids with its holes), each point mapped by
        `at` to the profile's plane in file units."""
        from shapely.geometry.polygon import orient
        poly = orient(poly, sign=1.0)

        def curve(ring):
            return self.closed([tuple(round(c, 9) + 0.0 for c in at(x, y)) for x, y in ring.coords])
        if poly.interiors:
            return self.m.createIfcArbitraryProfileDefWithVoids("AREA", None, curve(poly.exterior), [curve(r) for r in poly.interiors])
        return self.m.createIfcArbitraryClosedProfileDef("AREA", None, curve(poly.exterior))

    def make_covering(self, plan, kind, typ, layers, thickness, name):
        """A covering of create_coverings from its plan (covering_space, covering_wall): the IfcCovering with its body of one swept
        solid per piece, its place, its type and layer usage, how it covers its host (cover) and its base quantities."""
        from shapely.geometry import Polygon
        e = self.root("IfcCovering", name)
        self.element_predefined(e, typ, kind)
        t, s = self.u(thickness), self.scale
        if kind == "CLADDING":
            f, wall = plan["f"], plan["host"]
            # In the wall's own coordinates: placed as the wall is, relative to it as its part (IFC4 and later) or in its storey.
            e.ObjectPlacement = (self.m.createIfcLocalPlacement(wall.ObjectPlacement, self.axis3(0, 0, 0)) if self.m.schema != "IFC2X3"
                                 else self.matrix_placement(f["storey"].ObjectPlacement, f["rel"]))
            start = plan["face"] if plan["side"] == "right" else plan["face"] + t  # extruded toward the wall's right, so the profile's y is up
            position = self.m.createIfcAxis2Placement3D(self.point(0.0, round(start, 9) + 0.0, 0.0), self.direction(0, -1, 0), self.direction(1, 0, 0))
            items = [self.m.createIfcExtrudedAreaSolid(self.covering_profile(p, lambda x, z: (x, z)), position, self.direction(0, 0, 1), t) for p in plan["pieces"]]
            outer = plan["face"] - t if plan["side"] == "right" else plan["face"] + t
            usage = ("AXIS2", "POSITIVE" if plan["side"] == "right" else "NEGATIVE", outer)
            gross, net = plan["gross"] * s * s, sum(p.area for p in plan["pieces"]) * s * s
        elif kind in self.SLAB_COVERINGS:
            from shapely.affinity import scale as stretch
            f, slab, n = plan["f"], plan["host"], plan["n"]
            # Its frame: the slab's profile plane turned so that its z points up, at the covering's underside, in the slab's
            # coordinates; placed in the slab as its part (IFC4 and later) or in its storey (IFC2X3).
            frame = _cs_compose(f["plane"], [[1.0, 0.0, 0.0], [0.0, n, 0.0], [0.0, 0.0, n], [0.0, 0.0, n * plan["z0"]]])
            e.ObjectPlacement = (self.matrix_placement(slab.ObjectPlacement, frame) if self.m.schema != "IFC2X3"
                                 else self.matrix_placement(f["storey"].ObjectPlacement, _cs_compose(_cs_invert(f["S"]), _cs_compose(_cs_placement(slab.ObjectPlacement), frame))))
            items = [self.m.createIfcExtrudedAreaSolid(self.covering_profile(stretch(p, 1.0, n, origin=(0, 0)), lambda x, y: (x, y)), self.axis3(0, 0, 0), self.direction(0, 0, 1), t)
                     for p in plan["pieces"]]
            # The exposed face first: the top of what lies on the slab, the underside of what lies under it.
            usage = ("AXIS3", "NEGATIVE", t) if plan["side"] == "top" else ("AXIS3", "POSITIVE", 0.0)
            gross, net = plan["gross"] * s * s, sum(p.area for p in plan["pieces"]) * s * s
        else:
            P = plan["P"]
            back = _cs_invert(P)
            z = (plan["z0"] / s) - P[3][2]
            e.ObjectPlacement = self.placement(plan["parent"].ObjectPlacement, 0.0, 0.0, round(z, 9) + 0.0)

            def at(x, y):
                return _cs_at(back, (x / s, y / s, P[3][2]))[:2]
            items = [self.m.createIfcExtrudedAreaSolid(self.covering_profile(p, at), self.axis3(0, 0, 0), self.direction(0, 0, 1), t) for p in plan["pieces"]]
            # The exposed face first: a flooring's top, a ceiling's underside (define_type's covering lists its layers from it inward).
            usage = ("AXIS3", "NEGATIVE", t) if kind == "FLOORING" else ("AXIS3", "POSITIVE", 0.0)
            gross = sum(Polygon(p.exterior).area for p in plan["pieces"])
            net = sum(p.area for p in plan["pieces"])
        rep = self.m.createIfcShapeRepresentation(self.body(), "Body", "SweptSolid", items)
        e.Representation = self.m.createIfcProductDefinitionShape(None, None, [rep])
        self.contain(e, plan["storey"])
        self.cover_host(plan["host"], e)
        self.register(e, plan["storey"])
        if typ is not None:
            self.relate_type(e, typ)
            if layers is not None:
                self.associate(e, self.m.create_entity("IfcMaterialLayerSetUsage", ForLayerSet=layers, LayerSetDirection=usage[0], DirectionSense=usage[1],
                                                       OffsetFromReferenceLine=round(usage[2], 9) + 0.0))
        self.write_qto(e, "Qto_CoveringBaseQuantities", {"Width": ("length", thickness), "GrossArea": ("area", gross), "NetArea": ("area", net)})
        if kind == "CLADDING" and plan["external"] and self.m.schema != "IFC2X3":
            import ifcopenshell.api.pset
            pset = ifcopenshell.api.pset.add_pset(self.m, product=e, name="Pset_CoveringCommon")
            ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={"IsExternal": True})
        if plan["note"]:
            self.notes.append(plan["note"])

    def op_delete_elements(self, op):
        """Delete elements; the doors and windows in an element's openings go with it, and so do the parts of a whole (parts_of) and,
        since 1.32.0, the coverings of a space or an element (coverings_of), so nothing is left hanging in the air. What goes is all
        read first and removed after, so that nothing removed is read again (IfcOpenShell 0.9.1 refuses that; 1.34.0)."""
        import ifcopenshell.api.root
        if op.get("confirm") is not True:
            raise DataspatiumError("deleting needs confirm: true, which the person gives")
        targets = self.elements(op)
        for e in targets:
            if self.is_drawing(e):  # since 1.37.0: its group, labels and documents go with it there
                raise DataspatiumError("#%d %r is a drawing: remove it with remove_drawing" % (e.id(), _ifc_text(e.Name) or ""))
            if e.is_a("IfcTask") or e.is_a("IfcWorkControl"):  # since 1.39.0: its time, sequences and assignments go with it there
                raise DataspatiumError("#%d %r is a phase or its schedule: remove a phase with remove_phase" % (e.id(), _ifc_text(e.Name) or ""))
        ids = {e.id() for e in targets}
        left, holders, going = [], {}, []  # ids of placements and IFC2X3 covering relationships the deleted products used, for afterwards
        for e in targets:
            eid = e.id()
            fillings = []
            for rel in (getattr(e, "HasOpenings", None) or ()):
                opening = rel.RelatedOpeningElement
                for f in (getattr(opening, "HasFillings", None) or ()):
                    if f.RelatedBuildingElement.id() not in ids:
                        fillings.append(f.RelatedBuildingElement)
            ids |= {f.id() for f in fillings}
            parts = list({p.id(): p for p in self.parts_of(e) + self.coverings_of(e) if p.id() not in ids}.values())
            ids |= {p.id() for p in parts}
            for f in fillings + parts + [e]:
                fid = f.id()
                rec = self.record(f, self.container(f))
                if fid != eid:
                    rec["with"] = eid
                self.deleted.append(rec)
                self.changed.pop(fid, None)
                self.unbounded.update(b.RelatingSpace.id() for b in (getattr(f, "ProvidesBoundaries", None) or ()) if b.RelatingSpace is not None)
                for v in getattr(f, "VoidsElements", None) or ():
                    if v.RelatingBuildingElement.id() not in ids:
                        self.touch(v.RelatingBuildingElement)  # the host's net quantities without the opening (1.33.0)
                left += [x.id() for x in [getattr(f, "ObjectPlacement", None)] + list(self.m.get_inverse(f))
                         if x is not None and (x.is_a("IfcObjectPlacement") or x.is_a("IfcRelCoversBldgElements") or x.is_a("IfcRelCoversSpaces"))]
                holder = self.container(f)
                if holder is not None and holder.is_a("IfcBuilding"):
                    holders[holder.id()] = (holder, eid)
                going.append(fid)
        for fid in going:
            try:
                f = self.m.by_id(fid)
            except RuntimeError:
                continue  # removed with a product before it (an opening with its wall)
            ifcopenshell.api.root.remove_product(self.m, product=f)  # with its space boundaries (IfcOpenShell's remove_boundary)
        for rel in list(self.m.by_type("IfcRelAssignsToProcess")):  # 1.39.0: a phase's assignment left without elements goes
            if not rel.RelatedObjects:
                self.remove_relation(rel)
        for hid, (holder, eid) in holders.items():  # 1.34.0: the building of create_existing_building goes with its volume
            if hid not in ids and not any(r.RelatedElements for r in holder.ContainsElements or ()) and not holder.IsDecomposedBy:
                rec = self.record(holder, self.container(holder))
                rec["with"] = eid
                self.deleted.append(rec)
                self.changed.pop(hid, None)
                left.append(holder.ObjectPlacement.id() if holder.ObjectPlacement is not None else 0)
                ifcopenshell.api.root.remove_product(self.m, product=holder)
        self.sweep_left([i for i in left if i])

    def sweep_left(self, ids):
        """After delete_elements (1.33.0): a placement a deleted product had that nothing uses any more (one that a deleted opening
        or covering was placed relative to when IfcOpenShell removed the product), and an IFC2X3 IfcRelCoversBldgElements or
        IfcRelCoversSpaces left without its element, space or coverings, go, so that the file holds no orphan."""
        for i in dict.fromkeys(ids):
            try:
                x = self.m.by_id(i)
            except Exception:
                continue  # removed with its product
            if x.is_a("IfcObjectPlacement"):
                self.drop(x)
            elif not x.RelatedCoverings or getattr(x, "RelatingBuildingElement" if x.is_a("IfcRelCoversBldgElements") else
                                                   ("RelatedSpace" if self.m.schema == "IFC2X3" else "RelatingSpace"), None) is None:
                self.m.remove(x)

    def op_set_site(self, op):
        """The model's place on earth: the site's WGS 84 position (compound plane angles, every part signed), its height above the sea
        and its name, and with a crs the map conversion of the model context to that projected CRS (IFC4 and IFC4X3; IFC2X3 has none,
        which the report notes). The site goes into the changed list; a CRS or conversion that had to be made into the created list."""
        latitude = _cs_num(op, "latitude", unit="degrees")
        longitude = _cs_num(op, "longitude", unit="degrees")
        if not -90.0 <= latitude <= 90.0:
            raise DataspatiumError("latitude must be between -90 and 90 degrees")
        if not -180.0 <= longitude <= 180.0:
            raise DataspatiumError("longitude must be between -180 and 180 degrees")
        elevation = None if op.get("elevation") is None else _cs_num(op, "elevation")
        crs = str(op.get("crs") or "").strip().upper() or None
        eastings = northings = None
        if crs is not None:
            if not (crs.startswith("EPSG:") and crs[5:].isdigit()):
                raise DataspatiumError("crs must be an EPSG code such as EPSG:3006")
            eastings = _cs_num(op, "eastings")
            northings = _cs_num(op, "northings")
        elif op.get("eastings") is not None or op.get("northings") is not None:
            raise DataspatiumError("eastings and northings need a crs such as EPSG:3006")
        rotation = _cs_num(op, "rotation", 0.0, unit="degrees")
        site_name = str(op.get("site_name") or "").strip()[:255] or None
        site = self.site(site_name)
        site.RefLatitude = _cs_angle(latitude)
        site.RefLongitude = _cs_angle(longitude)
        if elevation is not None:
            site.RefElevation = self.u(elevation)
            self.building_height(elevation)
        if site_name:
            site.Name = site_name
        self.touch(site)
        if crs is None:
            return
        if self.m.schema == "IFC2X3":
            self.notes.append("the map conversion to %s was skipped: IFC2X3 has no IfcMapConversion; the site's latitude, longitude and elevation were set" % crs)
            return
        self.map_conversion(crs, eastings, northings, 0.0 if elevation is None else elevation, rotation, op.get("vertical_datum"))

    def building_height(self, elevation):
        """The buildings' height above the sea in IfcBuilding.ElevationOfRefHeight (the model origin's elevation plus the building's
        placement), as the Swedish guidance asks, in IFC4 and IFC2X3. IFC4X3 deprecates the attribute (bSI rule IFC102, decision
        B-60.2): there the height is the map conversion's OrthogonalHeight alone."""
        if self.m.schema == "IFC4X3":
            return
        for building in self.m.by_type("IfcBuilding"):
            frame = _cs_placement(building.ObjectPlacement)
            building.ElevationOfRefHeight = self.u(elevation) + (frame[3][2] if frame is not None else 0.0)
            self.touch(building)

    def parent_contexts(self):
        """The representation contexts that are not sub-contexts (Model, Plan …), the model context made when the file has none."""
        found = [c for c in self.m.by_type("IfcGeometricRepresentationContext") if not c.is_a("IfcGeometricRepresentationSubContext")]
        return found or [self.model_context()]

    def metre(self):
        """An IfcSIUnit for the metre, the MapUnit of a projected CRS: the project's length unit when that is the metre, else one the
        file has, else a new one (bSI rule GRF005: the CRS in metres, the conversion's Scale from the file's unit)."""
        def plain(u):
            return u is not None and u.is_a("IfcSIUnit") and u.UnitType == "LENGTHUNIT" and u.Name == "METRE" and not u.Prefix
        unit = self.length_unit()
        if plain(unit):
            return unit
        return next((u for u in self.m.by_type("IfcSIUnit") if plain(u)), None) or self.m.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")

    def map_conversion(self, crs, eastings, northings, height, rotation, vertical=None):
        """One IfcProjectedCRS named by the EPSG code, with its datum, projection and zone, a Description in plain words and the
        VerticalDatum when the code does not give the height system (RH 2000 by default for SWEREF 99), and one IfcMapConversion to it
        from every parent representation context, all with the same values (bSI rule GRF001), made or updated, never doubled. The
        MapUnit is the metre and the conversion's Scale the file's length unit in metres (GRF005), so the eastings, northings and
        height, which come in metres, are written as they are. The height is the model origin's height above the vertical datum,
        which in IFC4X3 also carries the building's height (IfcBuilding.ElevationOfRefHeight is deprecated there)."""
        contexts = self.parent_contexts()
        conversions = list(self.m.by_type("IfcMapConversion"))
        target = next((c.TargetCRS for c in conversions if c.TargetCRS is not None and c.TargetCRS.is_a("IfcProjectedCRS")), None)
        if target is None:
            found = self.m.by_type("IfcProjectedCRS")
            target = found[0] if found else None
        code = int(crs[5:])
        datum, projection, zone = _cs_crs_facts(crs)
        if datum is None and self.m.schema == "IFC4":
            datum = ""  # IFC4 requires a datum; an empty identifier says the app does not know this code's
            self.notes.append("the geodetic datum of %s is not known to the app; IFC4 requires one, so it is written empty" % crs)
        vertical = _cs_crs_vertical(code, vertical)
        values = {"Name": crs, "Description": _cs_crs_description(code, vertical), "GeodeticDatum": datum, "VerticalDatum": vertical,
                  "MapProjection": projection, "MapZone": zone, "MapUnit": self.metre()}
        if target is None:
            target = self.m.create_entity("IfcProjectedCRS", **values)
            self.register(target, ref=False)
        else:
            for key, value in values.items():
                setattr(target, key, value)
            self.touch(target)
        angle = math.radians(rotation)
        for context in contexts:
            conversion = next((c for c in conversions if c.SourceCRS is not None and c.SourceCRS.id() == context.id()), None)
            values = {"SourceCRS": context, "TargetCRS": target, "Eastings": float(eastings), "Northings": float(northings), "OrthogonalHeight": float(height),
                      "XAxisAbscissa": math.cos(angle), "XAxisOrdinate": math.sin(angle), "Scale": float(self.scale)}
            if conversion is None:
                conversion = self.m.create_entity("IfcMapConversion", **values)
                self.register(conversion, ref=False)
            else:
                for key, value in values.items():
                    setattr(conversion, key, value)
                self.touch(conversion)

    # -- the terrain (1.34.0, phase K5 of the course rebuild: the course's sections 126, 127 and 135)
    MAX_TERRAIN_POINTS = 100000
    MAX_TERRAIN_TRIANGLES = 200000
    MAX_TERRAIN_STEP = 100.0  # metres between a grid's points
    MAX_TERRAIN_SLOPE = 10.0  # cut_terrain's slope, rise over run (1.35.0)
    MAX_KEEP = 100  # cut_terrain's keep, outlines

    def op_create_terrain(self, op):
        """The ground of the site (the course's sections 126 and 127): an IfcGeographicElement TERRAIN with a ref, contained in the
        IfcSite and placed so that its coordinates are the project's (terrain_frame), its 'Body' a triangulated surface of the heights
        given (terrain_input): an IfcTriangulatedIrregularNetwork in IFC 4.3, IFC's own for a terrain, every triangle counter-clockwise
        seen from above and flagged 0, and an IfcTriangulatedFaceSet, not closed, in IFC4. IFC2X3 has neither the class nor the
        geometry and is refused, with what IFC2X3 would take instead."""
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("IFC2X3 has no IfcGeographicElement and no triangulated face set: its terrain is the IfcSite's own "
                                   "'Facetation' surface model, which the core does not write; use IFC4 or IFC 4.3")
        points, triangles = self.terrain_input(op)
        site = self.site()
        e = self.root("IfcGeographicElement", op.get("name") or "Terrain")
        self.predefined(e, "TERRAIN")
        e.ObjectPlacement = self.terrain_frame(site)
        e.Representation = self.m.createIfcProductDefinitionShape(None, None, [self.terrain_representation(points, triangles)])
        self.contain(e, site)
        self.register(e, site)

    def terrain_frame(self, site):
        """A placement relative to the site's whose coordinates are the project's (project_placement)."""
        return self.project_placement(site.ObjectPlacement, 0.0, 0.0, 0.0)

    def project_placement(self, parent, x, y, z, angle=0.0):
        """A placement relative to `parent` whose origin lies at (x, y, z) metres in the project's coordinates, its x axis turned angle
        degrees counter-clockwise from the project's: the parent's own placement turned back, so that it lies there however the
        parent is placed."""
        frame = _cs_placement(parent)
        if frame is None:
            raise DataspatiumError("the placement of the site cannot be followed; place it with an IfcLocalPlacement")
        a = math.radians(angle)
        m = [[math.cos(a), math.sin(a), 0.0], [-math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0], [self.u(x), self.u(y), self.u(z)]]
        return self.matrix_placement(parent, _cs_compose(_cs_invert(frame), m))

    def terrain_input(self, op):
        """create_terrain's heights as ([(x, y, z)] in file units, [(i, j, k)] counter-clockwise seen from above, from 0), every point
        used: a grid {origin: [x, y], step, rows}, its first row at the origin and each next one step further along y, each row's
        heights step apart along x, a null where the grid has no height, each square of four heights two triangles (a triangle with a
        null corner left out); or points [[x, y, z]] with triangles [[i, j, k]] of their indices from 0. Everything is checked before
        anything is made: the limits, the numbers, and that no triangle stands on edge seen from above."""
        grid, points, triangles = op.get("grid"), op.get("points"), op.get("triangles")
        if grid is not None and (points is not None or triangles is not None):
            raise DataspatiumError("give a grid, or points with triangles, not both")
        if grid is not None:
            return self.terrain_grid(grid)
        if points is None or triangles is None:
            raise DataspatiumError("give a grid {origin, step, rows}, or points [[x, y, z]] with triangles [[i, j, k]]")
        if not isinstance(points, (list, tuple)) or not isinstance(triangles, (list, tuple)) or len(points) < 3 or not triangles:
            raise DataspatiumError("points must be at least three [x, y, z] and triangles at least one [i, j, k]")
        if len(points) > self.MAX_TERRAIN_POINTS or len(triangles) > self.MAX_TERRAIN_TRIANGLES:
            raise DataspatiumError("a terrain has at most %d points and %d triangles" % (self.MAX_TERRAIN_POINTS, self.MAX_TERRAIN_TRIANGLES))
        pts = []
        for p in points:
            if not isinstance(p, (list, tuple)) or len(p) != 3 or not all(_terrain_number(v) for v in p):
                raise DataspatiumError("each point must be [x, y, z] in metres")
            pts.append(tuple(self.u(v) for v in p))
        tris = []
        for t in triangles:
            if (not isinstance(t, (list, tuple)) or len(t) != 3 or not all(isinstance(i, int) and not isinstance(i, bool) for i in t)
                    or not all(0 <= i < len(pts) for i in t)):
                raise DataspatiumError("each triangle must be [i, j, k], three indices of points from 0 to %d" % (len(pts) - 1))
            tris.append(tuple(t))
        return self.terrain_used(pts, tris)

    def terrain_grid(self, grid):
        """terrain_input's grid as points and triangles."""
        if not isinstance(grid, dict):
            raise DataspatiumError("grid must be {origin: [x, y], step, rows}")
        x0, y0 = _cs_xy(grid.get("origin"), "grid's origin")
        step = _cs_num(grid, "step", positive=True)
        if step > self.MAX_TERRAIN_STEP:
            raise DataspatiumError("a grid's step is at most %g m" % self.MAX_TERRAIN_STEP)
        rows = grid.get("rows")
        if not isinstance(rows, (list, tuple)) or len(rows) < 2 or not all(isinstance(r, (list, tuple)) for r in rows):
            raise DataspatiumError("rows must be at least two rows of heights")
        n = len(rows[0])
        if n < 2 or any(len(r) != n for r in rows):
            raise DataspatiumError("every row must have as many heights, at least two")
        if len(rows) * n > self.MAX_TERRAIN_POINTS:
            raise DataspatiumError("a terrain has at most %d points; this grid has %d" % (self.MAX_TERRAIN_POINTS, len(rows) * n))
        index, pts = {}, []
        for i, row in enumerate(rows):
            for j, z in enumerate(row):
                if z is None:
                    continue
                if not _terrain_number(z):
                    raise DataspatiumError("a height must be a number of metres, or null where the grid has none")
                index[i, j] = len(pts)
                pts.append((self.u(x0 + j * step), self.u(y0 + i * step), self.u(z)))
        tris = []
        for i in range(len(rows) - 1):
            for j in range(n - 1):
                for a, b, c in (((i, j), (i, j + 1), (i + 1, j + 1)), ((i, j), (i + 1, j + 1), (i + 1, j))):
                    if a in index and b in index and c in index:
                        tris.append((index[a], index[b], index[c]))
        if len(tris) > self.MAX_TERRAIN_TRIANGLES:
            raise DataspatiumError("a terrain has at most %d triangles; this grid makes %d" % (self.MAX_TERRAIN_TRIANGLES, len(tris)))
        return self.terrain_used(pts, tris)

    def terrain_used(self, pts, tris):
        """The points the triangles use, renumbered in their order, and the triangles counter-clockwise seen from above; a triangle that
        stands on edge seen from above, or none at all, is refused."""
        if not tris:
            raise DataspatiumError("the heights make no triangle: a grid needs a square of four heights, or three of a triangle")
        tiny = self.u(1e-4) ** 2
        renumber, out_pts, out_tris = {}, [], []
        for t in tris:
            a, b, c = (pts[i] for i in t)
            area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(area) < tiny:
                raise DataspatiumError("triangle %s stands on edge seen from above (its points lie on a line or coincide)" % list(t))
            if area < 0:
                t = (t[0], t[2], t[1])
            for i in t:
                if i not in renumber:
                    renumber[i] = len(out_pts)
                    out_pts.append(pts[i])
            out_tris.append(tuple(renumber[i] for i in t))
        return out_pts, out_tris

    def terrain_representation(self, points, triangles):
        """The 'Body' Tessellation of a terrain (terrain_item)."""
        return self.m.createIfcShapeRepresentation(self.body(), "Body", "Tessellation", [self.terrain_item(points, triangles)])

    def terrain_item(self, points, triangles, flags=None):
        """A terrain's surface: an IfcTriangulatedIrregularNetwork (IFC 4.3, with flags, 0 for every triangle without) or an
        IfcTriangulatedFaceSet (IFC4) of points in file units and triangles from 0, not closed."""
        coords = self.m.createIfcCartesianPointList3D([[round(c, 9) + 0.0 for c in p] for p in points])
        index = [[i + 1 for i in t] for t in triangles]
        if self.m.schema == "IFC4X3":
            item = self.m.create_entity("IfcTriangulatedIrregularNetwork", Coordinates=coords, Closed=False, CoordIndex=index,
                                        Flags=list(flags) if flags is not None else [0] * len(index))
        else:
            item = self.m.create_entity("IfcTriangulatedFaceSet", Coordinates=coords, Closed=False, CoordIndex=index)
        return item

    def terrain_of(self, e):
        """A terrain cut_terrain changes: an IfcGeographicElement TERRAIN whose 'Body' is one triangulated face set, as
        (representation, item, points, triangles, flags) in file units, triangles from 0; anything else is refused."""
        import ifcopenshell.util.element as el
        if not e.is_a("IfcGeographicElement") or str(el.get_predefined_type(e) or "") != "TERRAIN":
            raise DataspatiumError("id must name a terrain (IfcGeographicElement TERRAIN), not %s #%d" % (e.is_a(), e.id()))
        rep = getattr(e, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        if len(items) != 1 or not items[0].is_a("IfcTriangulatedFaceSet") or getattr(items[0], "PnIndex", None):
            raise DataspatiumError("terrain #%d has no body of one triangulated face set, as create_terrain makes it; it cannot be cut" % e.id())
        item = items[0]
        points = [tuple(float(c) for c in p) for p in item.Coordinates.CoordList]
        triangles = [tuple(int(i) - 1 for i in t) for t in item.CoordIndex]
        flags = list(getattr(item, "Flags", None) or [0] * len(triangles)) if item.is_a("IfcTriangulatedIrregularNetwork") else [0] * len(triangles)
        return bodies[0], item, points, triangles, flags

    def op_cut_terrain(self, op):
        """The ground under a building's footprint (the course's section 135), in place, keeping the terrain's GlobalId: the triangles
        the outline crosses are split along it (terrain_split), and the ground inside is either taken away (level null) or laid flat
        at `level`, metres in the project's height. Taken away, the triangles inside are flagged -2 in IFC 4.3, the flag of a void,
        which IFC's IfcTriangulatedIrregularNetwork gives the ground under a building, and are left out in IFC4. Laid flat, the points
        inside and on the outline are moved to the level, and the triangles outside reach down or up to it from the ground. Since 1.35.0
        slope or margin, with a level, shapes a band of ground round the outline instead (terrain_band), within an outline `within` and
        leaving the ground inside the outlines of `keep` as it is, such as the pads earlier cuts laid flat. Last, a triangle thinner seen
        from above than create_terrain takes is taken out of the surface (terrain_tidy)."""
        e = self.entity(op.get("id"))
        rep, item, points, triangles, flags = self.terrain_of(e)
        frame = _cs_placement(e.ObjectPlacement)
        if frame is None or abs(frame[2][2] - 1.0) > 1e-9:
            raise DataspatiumError("terrain #%d is not placed upright; its outline cannot be read in the project's plan" % e.id())
        outline = op.get("outline")
        if not isinstance(outline, (list, tuple)) or len(outline) < 3:
            raise DataspatiumError("outline must be at least three [x, y] points")
        if len(outline) > self.MAX_OUTLINE:
            raise DataspatiumError("an outline has at most %d corners" % self.MAX_OUTLINE)
        back = _cs_invert(frame)
        local = [tuple(_cs_at(back, [self.u(x), self.u(y), 0.0])[:2]) for x, y in (_cs_xy(p, "outline") for p in outline)]
        level = op.get("level")
        if level is not None:
            if not _terrain_number(level):
                raise DataspatiumError("level must be a number of metres, or null to take the ground away")
            level = _cs_at(back, [0.0, 0.0, self.u(level)])[2]
        slope, margin = op.get("slope"), op.get("margin")  # catalogue 1.31.0: the ground round the level
        if slope is not None and margin is not None:
            raise DataspatiumError("give slope or margin, not both")
        if (slope is not None or margin is not None) and level is None:
            raise DataspatiumError("slope and margin shape the ground round a level: give level too")
        for key, value, most in (("slope", slope, self.MAX_TERRAIN_SLOPE), ("margin", margin, self.MAX_DEPTH)):
            if value is not None and (not _terrain_number(value) or value <= 0 or value > most):
                raise DataspatiumError("%s must be a number greater than 0 and at most %g" % (key, most))
        within, keep = op.get("within"), op.get("keep")
        if (within is not None or keep is not None) and slope is None and margin is None:
            raise DataspatiumError("within and keep bound the band that slope or margin shapes: give one of them too")

        def ring(given, what):
            if not isinstance(given, (list, tuple)) or len(given) < 3:
                raise DataspatiumError("%s must be a closed outline of at least three [x, y] points" % what)
            if len(given) > self.MAX_OUTLINE:
                raise DataspatiumError("an outline has at most %d corners" % self.MAX_OUTLINE)
            return [tuple(_cs_at(back, [self.u(x), self.u(y), 0.0])[:2]) for x, y in (_cs_xy(p, what) for p in given)]
        within = ring(within, "within") if within is not None else None
        if keep is not None and (not isinstance(keep, (list, tuple)) or len(keep) > self.MAX_KEEP):
            raise DataspatiumError("keep must be a list of at most %d outlines, each at least three [x, y] points" % self.MAX_KEEP)
        keep = [ring(k, "each outline of keep") for k in (keep or ())]
        points, triangles, flags, inside = self.terrain_split(points, triangles, flags, local)
        if not inside:
            raise DataspatiumError("the outline covers none of terrain #%d" % e.id())
        if level is None and self.m.schema == "IFC4X3":
            flags = [-2 if k in inside else f for k, f in enumerate(flags)]
        elif level is None:
            keep = [k for k in range(len(triangles)) if k not in inside]
            triangles, flags = [triangles[k] for k in keep], [flags[k] for k in keep]
            if not triangles:
                raise DataspatiumError("the outline covers all of terrain #%d; delete it instead" % e.id())
        else:
            flat = {i for k in inside for i in triangles[k]}
            if slope is not None or margin is not None:
                points, triangles, flags = self.terrain_band(points, triangles, flags, local, flat, level, slope,
                                                             self.u(margin) if margin is not None else None, within, keep)
            points = [(p[0], p[1], level) if i in flat else p for i, p in enumerate(points)]
        triangles, flags = self.terrain_tidy(points, triangles, flags)
        points, triangles = self.terrain_compact(points, triangles)
        self.replace_item(rep, item, self.terrain_item(points, triangles, flags))
        self.touch(e)

    @staticmethod
    def terrain_compact(points, triangles):
        """The points the triangles use, renumbered in their order."""
        renumber, out = {}, []
        for t in triangles:
            for i in t:
                if i not in renumber:
                    renumber[i] = len(out)
                    out.append(points[i])
        return out, [tuple(renumber[i] for i in t) for t in triangles]

    def terrain_split(self, points, triangles, flags, outline):
        """The triangles split along an outline (in the terrain's plane, file units): each triangle the outline's area crosses becomes
        triangles of its pieces inside and outside it (_terrain_ears), the new points on the triangle's own plane, so that the surface
        keeps its shape; a triangle the outline only touches stays, but one with a new point on its edge is fanned from its centre to
        it, so that the surface stays closed between its triangles. Returns (points, triangles, flags, the indices of the triangles
        inside). An outline that crosses itself, or lies inside one triangle, is refused."""
        from shapely.geometry import Polygon
        from shapely.geometry.polygon import orient
        poly = Polygon(outline)
        if not poly.is_valid or poly.area < self.u(0.01) ** 2:
            raise DataspatiumError("the outline crosses itself or encloses no area")
        poly = orient(poly, 1.0)
        eps, snap = self.u(1e-6), self.u(1e-4)
        keyed = {}

        def key(x, y):
            return (math.floor(x / snap), math.floor(y / snap))

        pts = list(points)
        for i, p in enumerate(pts):
            keyed.setdefault(key(p[0], p[1]), []).append(i)

        # On an edge means as nearly as a crossing that shapely computes lies on it (a nanometre, more far from the origin): near the
        # sharp corner of a thin triangle its two edges run closer than a micrometre, and a point on one is not on the other.
        fine = max(self.u(1e-9), 1e-14 * max((abs(c) for p in points for c in p[:2]), default=0.0))

        def on(p, a, b):
            """Whether p lies on the segment from a to b, within fine, between its ends."""
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            if length <= fine:
                return False
            s = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length
            return -fine <= s <= length + fine and abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / length <= fine

        # A new point within snap (0.1 mm, below which create_terrain takes no triangle) of one the surface has is that one (1.35.0):
        # an outline that passes a corner within a hair, as a plot's boundary drawn along the ground's own edge does, then runs
        # through it instead of leaving slivers beside it. Only a point that keeps the piece on its triangle's border is taken
        # (1.35.0, after K7): a corner of the triangle t, a point on the same edge for a point on an edge, a point inside it for a
        # point inside; a point on another edge, or of a neighbouring triangle, would move the piece's corner off its edge and leave
        # a crack between it and the triangle beyond.
        def at(x, y, plane, t=None):
            k = key(x, y)
            corners = [pts[i] for i in t] if t is not None else []
            edges = [m for m in range(len(corners)) if on((x, y), corners[m], corners[(m + 1) % 3])]
            best = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for i in keyed.get((k[0] + dx, k[1] + dy), ()):
                        d = math.hypot(pts[i][0] - x, pts[i][1] - y)
                        if d > snap or (best is not None and d >= best[0]):
                            continue
                        if t is not None and i not in t:
                            mine = [m for m in range(3) if on(pts[i], corners[m], corners[(m + 1) % 3])]
                            if edges and not set(edges) & set(mine):
                                continue  # on another edge, or inside: off this point's edge
                            if not edges and (mine or not _cs_in_convex([c[:2] for c in corners], pts[i], fine)):
                                continue  # on an edge, or beyond the triangle: off this point's place inside it
                        best = (d, i)
            if best is not None:
                return best[1]
            keyed.setdefault(k, []).append(len(pts))
            pts.append((x, y, plane(x, y)))
            return len(pts) - 1

        bx0, by0, bx1, by1 = poly.bounds
        out_tris, out_flags, inside, touched, added = [], [], set(), [], set()
        for k, t in enumerate(triangles):
            a, b, c = (pts[i] for i in t)
            if max(a[0], b[0], c[0]) < bx0 - eps or min(a[0], b[0], c[0]) > bx1 + eps or max(a[1], b[1], c[1]) < by0 - eps or min(a[1], b[1], c[1]) > by1 + eps:
                out_tris.append(t)
                out_flags.append(flags[k])
                continue
            tri = Polygon([a[:2], b[:2], c[:2]])
            common = tri.intersection(poly).area
            if common < tri.area * 1e-9:
                touched.append(len(out_tris))
                out_tris.append(t)
                out_flags.append(flags[k])
                continue
            if tri.area - common < tri.area * 1e-9:
                inside.add(len(out_tris))
                out_tris.append(t)
                out_flags.append(flags[k])
                continue
            plane = _terrain_plane(a, b, c)
            for piece, within in ((tri.intersection(poly), True), (tri.difference(poly), False)):
                for part in getattr(piece, "geoms", [piece]):
                    if part.geom_type != "Polygon" or part.area < tri.area * 1e-9:
                        continue
                    if part.interiors:
                        raise DataspatiumError("the outline lies inside one triangle of the terrain; a terrain that fine is needed to cut it")
                    ring = [at(x, y, plane, t) for x, y in list(orient(part, 1.0).exterior.coords)[:-1]]
                    ring = _terrain_unspiked(ring)
                    if len(set(ring)) < 3:
                        continue  # a piece as thin as the points' snap, along a line the surface has already: nothing between them
                    added.update(i for i in ring if i >= len(points))
                    for tt in _terrain_ears([pts[i] for i in ring]):
                        if within:
                            inside.add(len(out_tris))
                        out_tris.append(tuple(ring[i] for i in tt))
                        out_flags.append(flags[k] if flags[k] < 0 else 0)
        # A triangle left whole beside a split one may have a new point on its edge: fan it from its centre, on its own plane.
        if added:
            loose = {i: pts[i] for i in sorted(added)}
            for n in touched + sorted(n for n in inside if all(i < len(points) for i in out_tris[n])):
                t = out_tris[n]
                ring = _terrain_ring([pts[i] for i in t], list(t), loose, self.u(1e-9))  # on its edge as the pieces beyond it have it
                if ring is None:
                    continue
                a, b, c = (pts[i] for i in t)
                plane = _terrain_plane(a, b, c)
                cx, cy = (a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0
                centre = at(cx, cy, plane, t)
                fan = [(centre, ring[m], ring[(m + 1) % len(ring)]) for m in range(len(ring))]
                out_tris[n] = fan[0]
                for f in fan[1:]:
                    if n in inside:
                        inside.add(len(out_tris))
                    out_tris.append(f)
                    out_flags.append(out_flags[n])
        return pts, out_tris, out_flags, inside

    def terrain_band(self, points, triangles, flags, outline, flat, level, slope, margin, within=None, keep=()):
        """cut_terrain's ground round a level (1.35.0): the band outside the outline, `margin` (file units) wide, or as wide as a slope of
        `slope` (rise over run) from the level needs to meet the ground (terrain_reach), is its outline offset outward with rounded
        corners (shapely's buffer, a courtyard it closes filled), split into the surface as the outline is (terrain_split), so that the
        band's outer edge is a line of the surface. Every point in the band, d from the outline, gets its height anew from its height on
        the ground z: with margin, level + (z - level) * d / (d + e), e its distance from the band's edge, from the level at the outline
        to the ground at the band's edge (d / margin but for the chords of the rounded corners); with
        slope, level + slope * d toward z until it meets it (clamped there), up where the ground is higher and down where it is lower.
        The points of `flat` (inside the outline and on it) are left for the caller to lay at the level. The band ends at the outline
        `within` (the plot's boundary, say) and leaves out the outlines of `keep` (other pads, say), whose rings are cut into the surface
        too, so that the ground beyond them, and on them, stays as it is; with margin, e is then the distance from the nearest of these
        edges. Returns (points, triangles, flags), every triangle still counter-clockwise seen from above, since no point moves in
        plan."""
        from shapely.geometry import Point, Polygon
        from shapely.geometry.polygon import orient
        from shapely.ops import unary_union
        pad = orient(Polygon(outline), 1.0)
        width = margin if margin is not None else self.terrain_reach(points, triangles, pad, level, slope)
        if width < self.u(0.01):
            return points, triangles, flags  # the ground lies at the level all round: nothing to slope
        band = Polygon(pad.buffer(width, 4).exterior)
        region = band
        rings = [list(band.exterior.coords)[:-1]]
        for n, given in enumerate(([within] if within is not None else []) + list(keep)):
            shape = Polygon(given)
            if not shape.is_valid or shape.area < self.u(0.01) ** 2:
                raise DataspatiumError("an outline of within or keep crosses itself or encloses no area")
            if shape.intersects(band) and n == 0 and within is not None:
                rings.append(given)
        if within is not None:
            region = region.intersection(Polygon(within)).union(pad)
        if keep:
            region = region.difference(unary_union([Polygon(k) for k in keep]).difference(pad))
        for r in rings:
            points, triangles, flags, _ = self.terrain_split(points, triangles, flags, r)
        edge, near, rim = pad.exterior, region.buffer(self.u(1e-6)), region.boundary
        fences = ([within] if within is not None else []) + list(keep)
        fence = unary_union([Polygon(r).exterior for r in fences]) if fences else None  # the rings of within and keep
        x0, y0, x1, y1 = near.bounds
        out = list(points)
        for i, p in enumerate(points):
            if i in flat or not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1):
                continue
            at = Point(p[0], p[1])
            if not near.covers(at) or pad.covers(at) or (fence is not None and fence.distance(at) <= self.u(1e-6)):
                continue
            d, z = edge.distance(at), p[2]
            if margin is not None:
                e = rim.distance(at) if region.covers(at) else 0.0
                z = level + (z - level) * (d / (d + e) if d + e > 0 else 1.0)
            elif abs(z - level) > slope * d:
                z = level + math.copysign(slope * d, z - level)
            out[i] = (p[0], p[1], z)
        return out, triangles, flags

    def terrain_tidy(self, points, triangles, flags):
        """The triangles (and their flags) without any whose area seen from above is below what create_terrain takes (twice the area
        under (0.1 mm)^2, terrain_used): such a sliver, which a cut along a line passing a corner within a hair leaves, is turned away
        by flipping its longest edge with the triangle beyond it (the two then share the line through its far corner), or, on the
        border, taken out; its corners stay where they are, so the surface stays closed and keeps its shape within the sliver's
        width. A flip whose triangles would be slivers too, or turn over, is not made."""
        tiny = self.u(1e-4) ** 2

        def area(t):
            a, b, c = (points[i] for i in t)
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        tris, flags = [tuple(t) for t in triangles], list(flags)
        for _ in range(8):
            thin = [k for k, t in enumerate(tris) if area(t) < tiny]
            if not thin:
                break
            edges = {}
            for k, t in enumerate(tris):
                for m in range(3):
                    edges[(t[m], t[(m + 1) % 3])] = k
            gone = set()
            for k in thin:
                if k in gone or area(tris[k]) >= tiny:
                    continue
                t = tris[k]
                m = max(range(3), key=lambda j: math.dist(points[t[j]][:2], points[t[(j + 1) % 3]][:2]))
                p, q, r = t[m], t[(m + 1) % 3], t[(m + 2) % 3]
                n = edges.get((q, p))
                if n is None or n in gone:
                    if n is None:
                        gone.add(k)  # on the border: the border runs by its far corner instead
                    continue
                s = next(i for i in tris[n] if i not in (p, q))
                one, two = (p, s, r), (s, q, r)
                if area(one) < tiny or area(two) < tiny:
                    continue
                tris[k], tris[n] = one, two
                flags[k] = flags[n]
                for x, y in ((k, one), (n, two)):
                    for j in range(3):
                        edges[(y[j], y[(j + 1) % 3])] = x
                edges.pop((p, q), None)
                edges.pop((q, p), None)
            keep = [k for k in range(len(tris)) if k not in gone]
            tris, flags = [tris[k] for k in keep], [flags[k] for k in keep]
        return tris, flags

    def terrain_reach(self, points, triangles, pad, level, slope):
        """How far (file units) from the outline `pad` a slope of `slope` from `level` may have to run before it meets the ground: the
        largest difference between the ground and the level within that distance, over the slope, found by narrowing from the whole
        terrain's largest difference. A triangle that reaches into the distance counts with all its corners (its longest edge is
        added), so the reach is never short of where the slope meets the ground."""
        from shapely.geometry import Point
        longest = max((math.dist(points[t[k]][:2], points[t[k - 1]][:2]) for t in triangles for k in range(3)), default=0.0)
        edge = pad.exterior
        reach = max(abs(p[2] - level) for p in points) / slope
        bx0, by0, bx1, by1 = pad.bounds
        for _ in range(16):
            lim = reach + longest
            worst = 0.0
            for p in points:
                if abs(p[2] - level) <= worst * (1.0 + 1e-12) or not (bx0 - lim <= p[0] <= bx1 + lim and by0 - lim <= p[1] <= by1 + lim):
                    continue
                if edge.distance(Point(p[0], p[1])) <= lim:
                    worst = abs(p[2] - level)
            narrower = worst / slope
            if narrower >= reach * (1.0 - 1e-6):
                break
            reach = narrower
        return reach + self.u(0.01) if reach > 0 else 0.0

    # -- more buildings on the site (1.34.0, phase K5 of the course rebuild: the course's sections 128 and 129)
    def op_create_building(self, op):
        """A building of its own on the site (the course's housing types laid out on the site): an IfcBuilding with a ref, aggregated in
        the IfcSite (made when the model has none), placed at `at` and `elevation` in the project's coordinates and turned `rotation`
        degrees (project_placement), so that its storeys (create_storeys_and_grid's building) and everything drawn in their planes
        lie where the building is put. Its name is unique among the model's buildings, so that "building/storey" names a storey
        (storey). In IFC4 and IFC2X3 it gets ElevationOfRefHeight from the site's RefElevation, as set_site gives the others."""
        import ifcopenshell.api.aggregate
        name, x, y, z, angle = self.building_place(op)
        site = self.site()
        b = self.root("IfcBuilding", name)
        b.CompositionType = "ELEMENT"
        for key, attribute in (("long_name", "LongName"), ("description", "Description")):
            value = str(op.get(key) or "").strip()[:self.IFC_TEXT]
            if value:
                setattr(b, attribute, value)
        b.ObjectPlacement = self.project_placement(site.ObjectPlacement, x, y, z, angle)
        if self.m.schema != "IFC4X3" and site.RefElevation is not None:
            b.ElevationOfRefHeight = float(site.RefElevation) + _cs_placement(b.ObjectPlacement)[3][2]
        ifcopenshell.api.aggregate.assign_object(self.m, products=[b], relating_object=site)
        self.register(b, site)

    def building_place(self, op):
        """create_building's and copy_building's name, at, elevation and rotation, checked: (name, x, y, z, angle) in metres and
        degrees. The name is unique among the model's buildings and has no slash, which names a storey as building/storey."""
        name = str(op.get("name") or "").strip()
        if not name:
            raise DataspatiumError("a building needs a name")
        if "/" in name:
            raise DataspatiumError("a building's name cannot have a slash, which names a storey as building/storey")
        taken = [b for b in self.m.by_type("IfcBuilding") if str(b.Name or "").strip().lower() == name.lower()]
        if taken:
            raise DataspatiumError("the model has a building named %r already (#%d); give the new one another name" % (name, taken[0].id()))
        x, y = _cs_xy(op.get("at") if op.get("at") is not None else [0, 0], "at")
        z = _cs_num(op, "elevation", 0.0)
        if abs(z) > self.MAX_DEPTH:
            raise DataspatiumError("elevation must be at most %g m above or below the project's zero" % self.MAX_DEPTH)
        angle = _cs_num(op, "rotation", 0.0, unit="degrees")
        if not math.isfinite(angle):
            raise DataspatiumError("rotation must be a number of degrees")
        return name, x, y, z, angle

    # -- buildings that stand already, the neighbours' too (1.34.0, phase K5 of the course rebuild: the course's section 128)
    def op_create_existing_building(self, op):
        """A building that stands already, such as a neighbour's house or a shed to be demolished, as a simple volume (the course models
        them as cubes): an IfcBuildingElementProxy with a ref, its body the outline extruded from its base to its top, its status
        (EXISTING unless given) in Pset_BuildingElementProxyCommon.Status, where IFC keeps the status of a proxy (IFC2X3's set has no
        Status, which a note says), and Qto_BuildingElementProxyQuantities (NetVolume, NetSurfaceArea). With building (the default)
        it is contained in an IfcBuilding of its own of the name, aggregated in the site, since IFC's building is where a building
        is named and found, and its common set has no status; without, it is contained in the site itself. The outline and the heights
        are the project's; base null is the lowest height of the site's terrain at the outline's corners (existing_base), else 0."""
        import ifcopenshell.api.aggregate
        name = str(op.get("name") or "").strip()
        if not name:
            raise DataspatiumError("an existing building needs a name")
        given = op.get("building")
        named = None
        if given is not None and not isinstance(given, bool):  # catalogue 1.31.0: another volume of a building the model has
            if isinstance(given, str) and not given.strip():
                raise DataspatiumError("building names an IfcBuilding by its name, GlobalId, id or ref; give true, false or null otherwise")
            named = self.building_named(given)
        own = named is None and given is not False
        if own and "/" in name:
            raise DataspatiumError("a building's name cannot have a slash, which names a storey as building/storey")
        if own and any(str(b.Name or "").strip().lower() == name.lower() for b in self.m.by_type("IfcBuilding")):
            raise DataspatiumError("the model has a building named %r already; give the existing building another name, or name it "
                                   "in building to add this volume to it" % name)
        status = str(op.get("status") or "EXISTING").strip().upper()
        if status not in self.STATUSES:
            raise DataspatiumError("status must be %s, or null for EXISTING" % ", ".join(self.STATUSES))
        if op.get("mesh") is not None:
            shape = self.existing_mesh(op)
        else:
            shape = self.existing_volume(op)
        x0, y0, base = shape["at"]
        site = self.site()
        e = self.root("IfcBuildingElementProxy", name)
        if own:
            holder = self.root("IfcBuilding", name)
            holder.CompositionType = "ELEMENT"
            holder.ObjectPlacement = self.project_placement(site.ObjectPlacement, x0, y0, base)
            ifcopenshell.api.aggregate.assign_object(self.m, products=[holder], relating_object=site)
            self.register(holder, site, ref=False)
            e.ObjectPlacement = self.placement(holder.ObjectPlacement, 0, 0, 0)
        else:
            holder = named if named is not None else site
            e.ObjectPlacement = self.project_placement(holder.ObjectPlacement, x0, y0, base)
        if _ifc_enum_items(self.check_class("IfcBuildingElementProxy")) is not None:
            self.predefined(e, "NOTDEFINED")
        e.Representation = shape["body"]()
        self.contain(e, holder)
        template, pset = self.property_template("Pset_BuildingElementProxyCommon")
        if template is not None and any(str(p.Name) == "Status" for p in template.HasPropertyTemplates or ()):
            self.put_properties(e, template, pset, self.checked_properties(template, pset, {"Status": status}))
        else:
            self.note_once("Pset_BuildingElementProxyCommon has no Status in %s, so the status %s of %r was left out" % (self.m.schema, status, name))
        self.write_qto(e, "Qto_BuildingElementProxyQuantities", {"NetVolume": ("volume", shape["volume"]), "NetSurfaceArea": ("area", shape["surface"])})
        self.register(e, holder)

    ROOF_EAVES_MIN = 0.1  # metres between the base and the eaves, and the least rise from the eaves to the top
    NEAR_RECTANGLE = 0.01  # the share of its smallest rectangle a footprint may leave out and still take a gable or hip roof

    def existing_volume(self, op):
        """create_existing_building's volume from outline and heights, all checked before anything is made: {at: (x0, y0, base) metres
        in the project's coordinates, where the volume's placement lies, body: a function that makes its 'Body', volume and surface
        in metres}. Without roof, or with roof shape flat, the outline extruded from base to top (SweptSolid). With a gable or hip
        roof (1.35.0) the outline extruded from base to top and clipped by the roof's faces (existing_roof), so that the walls stand to
        the eaves and the roof rises to the ridge at the top."""
        from shapely.geometry import Polygon
        outline = op.get("outline")
        if not isinstance(outline, (list, tuple)) or len(outline) < 3:
            raise DataspatiumError("outline must be at least three [x, y] points, or give mesh instead")
        if len(outline) > self.MAX_OUTLINE:
            raise DataspatiumError("an outline has at most %d corners" % self.MAX_OUTLINE)
        pts = [_cs_xy(p, "outline") for p in outline]
        while len(pts) > 1 and pts[-1] == pts[0]:
            pts.pop()
        poly = Polygon(pts)
        if len(set(pts)) < 3 or not poly.is_valid or poly.area < 0.01:
            raise DataspatiumError("the outline crosses itself or encloses no area")
        if (op.get("height") is None) == (op.get("top") is None):
            raise DataspatiumError("give height (metres above the base) or top (the project's height of the top), one of them")
        base = _cs_num(op, "base") if op.get("base") is not None else self.existing_base(poly)
        top = _cs_num(op, "top") if op.get("top") is not None else base + _cs_num(op, "height", positive=True)
        if top - base < 0.1 or top - base > self.MAX_DEPTH:
            raise DataspatiumError("the building must be 0.1 to %g m high; from %g m to %g m it is not" % (self.MAX_DEPTH, round(base, 3), round(top, 3)))
        x0, y0 = poly.bounds[0], poly.bounds[1]
        local = [(self.u(x - x0), self.u(y - y0)) for x, y in pts]
        roof = self.existing_roof(op.get("roof"), poly, base, top)
        if roof is None:
            height = top - base
            return {"at": (x0, y0, base), "body": lambda: self.prism(local, self.u(height)),
                    "volume": poly.area * height, "surface": 2 * poly.area + poly.length * height}

        def body():
            shape = self.prism(local, self.u(top - base))
            rep = shape.Representations[0]
            item = outer = rep.Items[0]
            for q, n in roof["planes"]:
                q = (self.u(q[0] - x0), self.u(q[1] - y0), self.u(q[2] - base))
                x = _cs_unit(_cs_cross((0.0, 0.0, 1.0), n)) or [1.0, 0.0, 0.0]
                plane = self.m.createIfcPlane(self.m.createIfcAxis2Placement3D(self.point(*[round(c, 9) + 0.0 for c in q]), self.direction(*[round(c, 12) + 0.0 for c in n]),
                                                                               self.direction(*[round(c, 12) + 0.0 for c in x])))
                outer = self.m.createIfcBooleanClippingResult("DIFFERENCE", outer, self.m.createIfcHalfSpaceSolid(plane, False))
            rep.Items = [outer]
            rep.RepresentationType = "Clipping"
            return shape
        return {"at": (x0, y0, base), "body": body, "volume": roof["volume"], "surface": roof["surface"]}

    def existing_roof(self, roof, poly, base, top):
        """create_existing_building's roof (1.35.0): None for none or a flat one, else {planes: [(point, normal)] in metres of the
        project, each normal pointing up and away from the volume, volume, surface}. A gable roof has two faces from the eaves (the
        project's height of the eaves, above the base and below the top) up to the ridge at the top, the ridge along the longer side of
        the footprint's smallest rotated rectangle (ridge_along long or null) or its shorter side (short), over the middle of the
        rectangle; the gable ends stand straight up. A hip roof has the same pitch on all four sides, so its ridge runs along the longer
        side, shortened by the shorter side's width (a point over a square). The footprint must be (nearly) that rectangle: one that
        leaves more than NEAR_RECTANGLE of it out is refused, as a mesh shapes it. The quantities are the rectangle's, scaled by the
        share the footprint covers."""
        if roof is None:
            return None
        if not isinstance(roof, dict):
            raise DataspatiumError("roof must be {shape, eaves, ridge_along}")
        unknown = sorted(set(roof) - {"shape", "eaves", "ridge_along"})
        if unknown:
            raise DataspatiumError("roof takes shape, eaves and ridge_along, not %s" % ", ".join(unknown))
        shape = roof.get("shape") or "gable"
        if shape not in ("flat", "gable", "hip"):
            raise DataspatiumError("roof's shape must be flat, gable or hip")
        along = roof.get("ridge_along") or "long"
        if along not in ("long", "short"):
            raise DataspatiumError("roof's ridge_along must be long, short or null")
        if shape == "flat":
            if roof.get("eaves") is not None or roof.get("ridge_along") is not None:
                raise DataspatiumError("a flat roof has no eaves and no ridge: its top is the building's top")
            return None
        if shape == "hip" and along == "short":
            raise DataspatiumError("a hip roof has the same pitch on every side, so its ridge runs along the longer side; give ridge_along long or null")
        eaves = roof.get("eaves")
        if not _terrain_number(eaves):
            raise DataspatiumError("a %s roof needs eaves, the project's height of the eaves in metres" % shape)
        if eaves - base < self.ROOF_EAVES_MIN or top - eaves < self.ROOF_EAVES_MIN:
            raise DataspatiumError("the eaves must lie at least %g m above the base (%g m) and below the top (%g m); %g m does not"
                                   % (self.ROOF_EAVES_MIN, round(base, 3), round(top, 3), eaves))
        rect = poly.minimum_rotated_rectangle
        left = 1.0 - poly.area / rect.area if rect.area > 0 else 1.0
        if left > self.NEAR_RECTANGLE:
            raise DataspatiumError("a %s roof needs a footprint that is (nearly) a rectangle, and this one leaves %.1f %% of its smallest "
                                   "rectangle out; give the volume as a mesh of points and triangles instead" % (shape, 100.0 * left))
        c = list(rect.exterior.coords)[:4]
        sides = [(c[1][0] - c[0][0], c[1][1] - c[0][1]), (c[2][0] - c[1][0], c[2][1] - c[1][1])]
        sides.sort(key=lambda v: -math.hypot(*v))
        ridge = sides[0] if along == "long" else sides[1]
        across = sides[1] if along == "long" else sides[0]
        length, width = math.hypot(*ridge), math.hypot(*across)
        u = (ridge[0] / length, ridge[1] / length)
        v = (-u[1], u[0])
        mid = (sum(p[0] for p in c) / 4.0, sum(p[1] for p in c) / 4.0)
        rise, half = top - eaves, width / 2.0
        planes = []
        for s in (1.0, -1.0):  # the long faces, falling from the ridge to the eaves on each side
            planes.append(((mid[0] + s * v[0] * half, mid[1] + s * v[1] * half, eaves), _cs_unit([s * v[0] * rise, s * v[1] * rise, half])))
        if shape == "hip":
            for s in (1.0, -1.0):  # the hipped ends, at the same pitch
                planes.append(((mid[0] + s * u[0] * length / 2.0, mid[1] + s * u[1] * length / 2.0, eaves), _cs_unit([s * u[0] * rise, s * u[1] * rise, half])))
        share = poly.area / rect.area
        walls = eaves - base
        slant = math.hypot(half, rise) / half  # a face's area over its area in plan
        if shape == "gable":
            volume = length * width * walls + length * width * rise / 2.0
            surface = length * width + 2.0 * (length + width) * walls + width * rise + length * width * slant
        else:
            volume = length * width * walls + rise * width * (3.0 * length - width) / 6.0
            surface = length * width + 2.0 * (length + width) * walls + length * width * slant
        return {"planes": planes, "volume": volume * share, "surface": surface * share}

    MAX_MESH_POINTS = 20000
    MAX_MESH_TRIANGLES = 40000

    def existing_mesh(self, op):
        """create_existing_building's volume from mesh {points [[x, y, z]], triangles [[i, j, k]]} (1.35.0), metres in the project's
        coordinates, such as a 3D city model's building: points that coincide (within a micrometre) are made one, every triangle must
        have three different corners and an area, and the triangles must close the volume, every edge shared by exactly two of them
        (an open or non-manifold set is refused; a set that crosses itself is not looked for). The triangles are turned so that each
        component's faces run alike and face outward (its volume positive). Its 'Body' is an IfcTriangulatedFaceSet with Closed true
        (Tessellation) in IFC4 and later and an IfcFacetedBrep of an IfcClosedShell (Brep) in IFC2X3; the volume is placed at the lowest
        corner of the points' box. Outline, base, height, top and roof are null with it."""
        if any(op.get(k) is not None for k in ("outline", "base", "height", "top", "roof")):
            raise DataspatiumError("a mesh is the whole volume: give outline, base, height, top and roof null with it")
        mesh = op.get("mesh")
        points = mesh.get("points") if isinstance(mesh, dict) else None
        triangles = mesh.get("triangles") if isinstance(mesh, dict) else None
        if not isinstance(mesh, dict) or set(mesh) - {"points", "triangles"} or not isinstance(points, (list, tuple)) or not isinstance(triangles, (list, tuple)):
            raise DataspatiumError("mesh must be {points: [[x, y, z]], triangles: [[i, j, k]]}")
        if len(points) < 4 or len(triangles) < 4:
            raise DataspatiumError("a mesh needs at least four points and four triangles to close a volume")
        if len(points) > self.MAX_MESH_POINTS or len(triangles) > self.MAX_MESH_TRIANGLES:
            raise DataspatiumError("a mesh has at most %d points and %d triangles" % (self.MAX_MESH_POINTS, self.MAX_MESH_TRIANGLES))
        merged, pts, key = [], [], {}
        for p in points:
            if not isinstance(p, (list, tuple)) or len(p) != 3 or not all(_terrain_number(v) for v in p):
                raise DataspatiumError("each point of the mesh must be [x, y, z] in metres")
            k = tuple(round(float(v) * 1e6) for v in p)
            if k not in key:
                key[k] = len(pts)
                pts.append(tuple(float(v) for v in p))
            merged.append(key[k])
        tris = []
        for t in triangles:
            if (not isinstance(t, (list, tuple)) or len(t) != 3 or not all(isinstance(i, int) and not isinstance(i, bool) for i in t)
                    or not all(0 <= i < len(points) for i in t)):
                raise DataspatiumError("each triangle must be [i, j, k], three indices of points from 0 to %d" % (len(points) - 1))
            t = tuple(merged[i] for i in t)
            a, b, c = (pts[i] for i in t)
            n = _cs_cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])
            if len(set(t)) < 3 or math.sqrt(_cs_dot(n, n)) < 1e-8:
                raise DataspatiumError("triangle %s of the mesh has no area (its corners coincide or lie on a line)" % list(t))
            tris.append(t)
        tris = _mesh_oriented(pts, tris)
        used = sorted({i for t in tris for i in t})
        x0, y0, z0 = (min(pts[i][k] for i in used) for k in range(3))
        if max(pts[i][2] for i in used) - z0 < 0.1 or max(pts[i][2] for i in used) - z0 > self.MAX_DEPTH:
            raise DataspatiumError("the mesh must be 0.1 to %g m high" % self.MAX_DEPTH)
        renumber = {i: n for n, i in enumerate(used)}
        local = [(self.u(pts[i][0] - x0), self.u(pts[i][1] - y0), self.u(pts[i][2] - z0)) for i in used]
        faces = [tuple(renumber[i] for i in t) for t in tris]
        rel = [tuple(c * self.scale for c in p) for p in local]  # metres from the volume's own origin, so that far coordinates lose nothing
        volume = sum(_cs_dot(rel[a], _cs_cross(rel[b], rel[c])) for a, b, c in faces) / 6.0
        surface = sum(math.sqrt(_cs_dot(n, n)) / 2.0 for n in (_cs_cross([rel[b][k] - rel[a][k] for k in range(3)], [rel[c][k] - rel[a][k] for k in range(3)]) for a, b, c in faces))

        def body():
            coords = [[round(c, 9) + 0.0 for c in p] for p in local]
            if self.m.schema == "IFC2X3":
                corners = [self.point(*p) for p in coords]
                shell = self.m.createIfcClosedShell([self.m.createIfcFace([self.m.createIfcFaceOuterBound(self.m.createIfcPolyLoop([corners[i] for i in t]), True)]) for t in faces])
                rep = self.m.createIfcShapeRepresentation(self.body(), "Body", "Brep", [self.m.createIfcFacetedBrep(shell)])
            else:
                item = self.m.create_entity("IfcTriangulatedFaceSet", Coordinates=self.m.createIfcCartesianPointList3D(coords), Closed=True,
                                            CoordIndex=[[i + 1 for i in t] for t in faces])
                rep = self.m.createIfcShapeRepresentation(self.body(), "Body", "Tessellation", [item])
            return self.m.createIfcProductDefinitionShape(None, None, [rep])
        return {"at": (x0, y0, z0), "body": body, "volume": volume, "surface": surface}

    def existing_base(self, poly):
        """The lowest height (metres, the project's) of the site's terrain at the corners of a plan polygon, on the triangles that are
        not void; 0 when the model has no terrain there."""
        found = []
        for t in self.m.by_type("IfcGeographicElement") if self.m.schema != "IFC2X3" else ():
            try:
                rep, item, points, triangles, flags = self.terrain_of(t)
            except DataspatiumError:
                continue
            frame = _cs_placement(t.ObjectPlacement)
            if frame is None or abs(frame[2][2] - 1.0) > 1e-9:
                continue
            back = _cs_invert(frame)
            corners = [_cs_at(back, [self.u(x), self.u(y), 0.0]) for x, y in list(poly.exterior.coords)[:-1]]
            lo = [min(c[k] for c in corners) for k in (0, 1)]
            hi = [max(c[k] for c in corners) for k in (0, 1)]
            for k, tri in enumerate(triangles):
                if flags[k] < 0:
                    continue
                a, b, c = (points[i] for i in tri)
                if max(a[0], b[0], c[0]) < lo[0] or min(a[0], b[0], c[0]) > hi[0] or max(a[1], b[1], c[1]) < lo[1] or min(a[1], b[1], c[1]) > hi[1]:
                    continue
                plane = _terrain_plane(a, b, c)
                for p in corners:
                    if _cs_in_convex([a[:2], b[:2], c[:2]], p[:2], 1e-9):
                        found.append(_cs_at(frame, [p[0], p[1], plane(p[0], p[1])])[2] * self.scale)
        return min(found) if found else 0.0

    # -- a building copied, mirrored or not (1.35.0, phase K5 of the course rebuild: one housing type laid out more than once)
    def op_copy_building(self, op):
        """A copy of a building (id: its ref, GlobalId, id or name) as a new IfcBuilding with a ref, placed as create_building places one
        (name, at, elevation, rotation; building_place) and aggregated in the site: the building's own attributes, property sets and
        classes (IfcOpenShell's copy_class), copies of its storeys with their names, attributes and property sets, placed in the new
        building as the originals are in theirs, and copies of everything contained in them and in the building itself, with what goes
        along (copy_product: a wall's openings, doors and windows, a whole's parts, a slab's openings), the spaces aggregated in the
        storeys and what they contain (the coverings of IFC4 and later), each placed as its original is, relative to the copy of what
        that was placed in (copy_placements). Types, materials (a set an element has of its own is shared again, share_material),
        classes and groups are the originals'; property sets and quantities are copied; an IfcRelConnectsElements between two copied
        elements, and an IfcRelConnectsPathElements between two copied elements that are not both walls, are made between their copies;
        walls are joined anew and spaces bounded anew, as copies are. With mirror every copy is the exact mirror image of its original
        in the vertical plane through the new building's local y axis (mirror_building): placed in the mirror image of its frame and
        its shape mirrored in its own coordinates (mirror_shape), so walls, their layers, openings, doors and windows with or without
        a type, slabs, roofs, spaces, coverings and the parts of assemblies lie where their mirror images lie; a wall runs from the
        mirror image of its end to that of its start, keeping create_wall's form, and a door opens to the other hand. Grids are not copied, nor spatial elements in the building other than
        storeys, which notes say. A note lists each original's GlobalId with its copy's. Everything is checked before anything is
        made, and should the copy still fail on the way, what it made is removed again (undo_since)."""
        given = op.get("id")
        if given is None or isinstance(given, bool) or (isinstance(given, str) and not given.strip()):
            raise DataspatiumError("id names the building to copy: its ref, GlobalId, id or name")
        try:
            src = self.building_named(given)
        except DataspatiumError as exc:
            raise DataspatiumError(str(exc).replace("building must name", "id must name"))
        name, x, y, z, angle = self.building_place(op)
        mirror = op.get("mirror")
        if mirror is not None and not isinstance(mirror, bool):
            raise DataspatiumError("mirror must be true, false or null")
        B = _cs_placement(src.ObjectPlacement)
        if B is None or abs(B[2][2] - 1.0) > 1e-9:
            raise DataspatiumError("building %r is not placed upright with an IfcLocalPlacement, so it cannot be copied" % _ifc_text(src.Name))
        plan = self.building_contents(src, bool(mirror))
        site = self.site()
        top = int(self.m.get_max_id() or 0)
        saved = self.bookkeeping()
        try:
            self.copy_building(src, plan, site, name, x, y, z, angle, bool(mirror))
        except Exception:
            self.undo_since(top, saved)
            raise

    def building_contents(self, src, mirror):
        """What copy_building copies of a building, checked before anything is made: {storeys: its storeys (aggregated in it), spaces:
        {storey id: its spaces}, holders: [(container, [elements contained in it])] for the building, the storeys and the spaces,
        tops: the elements copied by themselves (what goes along with another, as a door with its wall or a part with its whole, is
        left to copy_product)}, each list in the order of the instances' ids, since a set's order in the file need not be the same
        wherever the model was made, and the copies' GlobalIds follow it. Every element copied by itself needs a local placement to
        follow."""
        storeys, skipped = [], []
        for rel in getattr(src, "IsDecomposedBy", None) or ():
            for o in rel.RelatedObjects if rel.is_a("IfcRelAggregates") else ():
                (storeys if o.is_a("IfcBuildingStorey") else skipped).append(o)
        storeys.sort(key=lambda o: o.id())
        for o in sorted(skipped, key=lambda o: o.id()):
            self.note_once("%s #%d %r in building %r is not a storey and is not copied" % (o.is_a(), o.id(), _ifc_text(o.Name) or "", _ifc_text(src.Name)))
        spaces = {s.id(): sorted((o for rel in (getattr(s, "IsDecomposedBy", None) or ()) if rel.is_a("IfcRelAggregates") for o in rel.RelatedObjects
                                  if o.is_a("IfcSpace")), key=lambda o: o.id()) for s in storeys}
        holders = []
        for c in [src] + storeys + [sp for s in storeys for sp in spaces[s.id()]]:
            inside = []
            for rel in getattr(c, "ContainsElements", None) or ():
                for e in sorted(rel.RelatedElements, key=lambda e: e.id()):
                    if e.is_a("IfcGrid"):
                        self.note_once("grid %r of %r is not copied; draw it in the copy with create_storeys_and_grid" % (_ifc_text(e.Name) or "", _ifc_text(c.Name)))
                    elif self.of_drawing(e):  # since 1.37.0: a drawing is a view of the original, which the copy does not share
                        self.note_once("drawings and their labels in %r are not copied; make the copy's with create_drawing" % _ifc_text(src.Name))
                    elif e.is_a("IfcProduct") and all(e.id() != y.id() for y in inside):
                        inside.append(e)
            holders.append((c, inside))
        group = [e for _, inside in holders for e in inside] + [sp for s in storeys for sp in spaces[s.id()]]
        if not group and not storeys:
            raise DataspatiumError("building %r holds no storeys and no elements to copy; create_building makes an empty building" % _ifc_text(src.Name))
        along = set()

        def follows(e):  # what copy_product copies along with e
            for rel in getattr(e, "HasOpenings", None) or ():
                o = rel.RelatedOpeningElement
                along.add(o.id())
                for f in (r.RelatedBuildingElement for r in (getattr(o, "HasFillings", None) or ())):
                    along.add(f.id())
                    follows(f)
            for rel in getattr(e, "IsDecomposedBy", None) or ():
                for p in rel.RelatedObjects if rel.is_a("IfcRelAggregates") else ():
                    if p.is_a("IfcProduct") and p.id() not in along:
                        along.add(p.id())
                        follows(p)
        for e in group:
            follows(e)
        tops = [e for e in group if e.id() not in along]
        for e in tops:
            if not self.movable(e):
                raise DataspatiumError("%s #%d %r has no local placement to copy" % (e.is_a(), e.id(), _ifc_text(e.Name) or ""))
        return {"storeys": storeys, "spaces": spaces, "holders": holders, "tops": tops}

    def bookkeeping(self):
        """What the change set has noted so far, for undo_since."""
        return {"created": len(self.created), "deleted": len(self.deleted), "changed": dict(self.changed), "notes": list(self.notes),
                "refs": dict(self.refs), "n_created": self.n_created, "rejoin": set(self.rejoin), "moved": dict(self.moved),
                "slid": set(self.slid), "touched": set(self._step_touched), "unbounded": set(self.unbounded)}

    def undo_since(self, top, saved):
        """Remove every instance made after the STEP id `top`, the newest first, and put the change set's bookkeeping back as
        bookkeeping kept it, so that a step that fails on the way leaves the model as it was (1.35.0). IfcOpenShell takes a removed
        instance out of the lists of the instances that held it, such as a relationship an original shares with its copy."""
        for i in range(int(self.m.get_max_id() or 0), int(top), -1):
            try:
                e = self.m.by_id(i)
            except RuntimeError:
                continue
            self.m.remove(e)
        del self.created[saved["created"]:]
        del self.deleted[saved["deleted"]:]
        self.changed, self.notes, self.refs, self.n_created = saved["changed"], saved["notes"], saved["refs"], saved["n_created"]
        self.rejoin, self.moved, self.slid, self._step_touched, self.unbounded = saved["rejoin"], saved["moved"], saved["slid"], saved["touched"], saved["unbounded"]

    def copy_building(self, src, plan, site, name, x, y, z, angle, mirror):
        """op_copy_building's work, once everything is checked (building_contents)."""
        import ifcopenshell.guid
        top = int(self.m.get_max_id() or 0)
        B = _cs_placement(src.ObjectPlacement)
        nb = self.copy_class(src)  # its attributes, property sets and classes; in the site's aggregation
        nb.Name = name
        old = nb.ObjectPlacement
        nb.ObjectPlacement = self.project_placement(site.ObjectPlacement, x, y, z, angle)
        self.drop(old)
        NB = _cs_placement(nb.ObjectPlacement)
        if getattr(src, "ElevationOfRefHeight", None) is not None:
            nb.ElevationOfRefHeight = float(src.ElevationOfRefHeight) + NB[3][2] - B[3][2]
        elif self.m.schema != "IFC4X3" and site.RefElevation is not None:
            nb.ElevationOfRefHeight = float(site.RefElevation) + NB[3][2]
        T = _cs_compose(NB, _cs_invert(B))  # the world as the copy stands to the original
        twin = {src.id(): nb}  # the spatial elements by their originals' ids
        for s in plan["storeys"]:
            ns = self.copy_class(s)
            old = ns.ObjectPlacement
            S = _cs_placement(s.ObjectPlacement)
            ns.ObjectPlacement = self.matrix_placement(nb.ObjectPlacement, _cs_compose(_cs_invert(B), S)) if S is not None else self.placement(nb.ObjectPlacement, 0, 0, 0)
            self.drop(old)
            twin[s.id()] = ns
        self.regroup("IfcRelAggregates", "RelatingObject", "RelatedObjects", [(twin[s.id()], src) for s in plan["storeys"]], twin)
        copies = {}
        for s in plan["storeys"]:
            for sp in plan["spaces"][s.id()]:
                twin[sp.id()] = self.copy_product(sp, copies)
        self.regroup("IfcRelAggregates", "RelatingObject", "RelatedObjects", [(twin[sp.id()], s) for s in plan["storeys"] for sp in plan["spaces"][s.id()]], twin)
        for e in plan["tops"]:
            if e.id() not in copies:
                self.copy_product(e, copies)
        made = [p for p in self.m.by_type("IfcProduct") if p.id() > top]
        originals = {}
        for oid, c in copies.items():
            originals[c.id()] = self.m.by_id(oid)
        self.regroup("IfcRelContainedInSpatialStructure", "RelatingStructure", "RelatedElements",
                     [(c, originals.get(c.id())) for c in made if c.id() not in {t.id() for t in twin.values()}], twin)
        self.rereference(top, twin, copies)
        self.copy_placements(copies, twin, T)
        for oid, c in copies.items():
            self.share_material(self.m.by_id(oid), c)
        self.copy_connections(copies)
        for c in copies.values():
            if c.is_a("IfcWall"):
                for end in (0, 1):
                    self.draw_out(c, end)  # its ends reach its axis's again, and join_walls joins it where it meets the other walls
        if mirror:
            self.mirror_building(nb, [p for p in self.m.by_type("IfcProduct") if p.id() > top])
        self.register(nb, site)
        for s in plan["storeys"]:
            self.register(twin[s.id()], ref=False)
        known = {r["id"] for r in self.created}
        for e in self.m.by_type("IfcProduct"):
            if e.id() > top and e.id() not in known:
                self.register(e, self.space_storey(e) if e.is_a("IfcSpace") else self.container(e), ref=False)
        pairs = [(src, nb)] + [(s, twin[s.id()]) for s in plan["storeys"]] + [(self.m.by_id(i), c) for i, c in copies.items()]
        self.notes.append("copy_building copied building %r as %r%s: %d storeys and %d elements and spaces; GlobalIds, the original's > the copy's: %s"
                          % (_ifc_text(src.Name), name, " mirrored" if mirror else "", len(plan["storeys"]), len(copies),
                             ", ".join("%s > %s" % (o.GlobalId, c.GlobalId) for o, c in pairs)))

    def regroup(self, cls, whole, parts, moves, twin):
        """Move copies out of the relationships (cls, from `whole` to the list `parts`) of their originals' spatial elements, where
        copy_class put them, into one relationship of the same class from each such element's twin: moves is [(copy, original)], and
        a copy whose original's relationship relates no element of twin stays where it is."""
        import ifcopenshell.guid
        into = {}
        for c, o in moves:
            for rel in list(self.m.get_inverse(c)):
                if not rel.is_a(cls) or c not in getattr(rel, parts):
                    continue
                held = getattr(rel, whole)
                if held is None or held.id() not in twin or twin[held.id()].id() == held.id():
                    continue
                setattr(rel, parts, [y for y in getattr(rel, parts) if y != c])
                into.setdefault(twin[held.id()].id(), (twin[held.id()], []))[1].append(c)
        for target, items in into.values():
            inverse = "IsDecomposedBy" if cls == "IfcRelAggregates" else "ContainsElements"
            rel = next((r for r in (getattr(target, inverse, None) or ()) if r.is_a(cls)), None)
            if rel is None:
                self.m.create_entity(cls, **{"GlobalId": ifcopenshell.guid.new(), "OwnerHistory": self.owner, whole: target, parts: items})
            else:
                setattr(rel, parts, list(getattr(rel, parts)) + [c for c in items if c not in getattr(rel, parts)])

    def rereference(self, top, twin, copies):
        """The IfcRelReferencedInSpatialStructure relationships after copy_building's copies: one that copy_class made from a copied
        spatial element (twin) refers to the copies of the originals it referred to, and to none that was not copied; a copy that
        copy_class added to an original's relationship moves to the twin of the original's spatial element, or leaves it when that
        was not copied."""
        import ifcopenshell.guid
        ids = {c.id() for c in copies.values()}
        mine = {t.id() for t in twin.values()}
        for rel in list(self.m.by_type("IfcRelReferencedInSpatialStructure")):
            held = rel.RelatingStructure
            if rel.id() > top and held is not None and held.id() in mine:
                rel.RelatedElements = [copies[e.id()] for e in rel.RelatedElements if e.id() in copies]
                if not rel.RelatedElements:
                    self.m.remove(rel)
                continue
            moving = [e for e in rel.RelatedElements if e.id() in ids]
            if rel.id() > top or not moving:
                continue
            rel.RelatedElements = [e for e in rel.RelatedElements if e.id() not in ids]
            if held is not None and held.id() in twin:
                self.m.create_entity("IfcRelReferencedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner,
                                     RelatedElements=moving, RelatingStructure=twin[held.id()])

    def copy_placements(self, copies, twin, T):
        """Place each copy as its original is placed (copy_building): relative to the copy of the element or the twin of the spatial
        element its original's placement is relative to, with the same local placement; an original placed relative to anything else
        gets a placement relative to its own spatial element's twin (or the building's) that puts it where T, the world as the copy
        stands to the original, takes it."""
        spots = {}
        for oid, c in list(copies.items()) + [(k, v) for k, v in twin.items()]:
            o = self.m.by_id(oid)
            if getattr(o, "ObjectPlacement", None) is not None and getattr(c, "ObjectPlacement", None) is not None:
                spots[o.ObjectPlacement.id()] = c.ObjectPlacement
        later = []
        for oid, c in copies.items():
            o = self.m.by_id(oid)
            pl, opl = getattr(c, "ObjectPlacement", None), getattr(o, "ObjectPlacement", None)
            if pl is None or opl is None or not pl.is_a("IfcLocalPlacement") or not opl.is_a("IfcLocalPlacement"):
                continue
            parent = opl.PlacementRelTo
            if parent is not None and parent.id() in spots:
                pl.PlacementRelTo = spots[parent.id()]
            else:
                later.append((o, pl, opl))
        for o, pl, opl in later:  # once every copy placed as its original is stands where it will
            holder = self.container(o) or (self.space_storey(o) if o.is_a("IfcSpace") else None)
            home = twin.get(holder.id()) if holder is not None else None
            home = home if home is not None else next(iter(twin.values()))
            pl.PlacementRelTo = home.ObjectPlacement
            self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(home.ObjectPlacement)), _cs_compose(T, _cs_placement(opl))))

    def share_material(self, o, c):
        """A copy's material as its original's: a material set the original has of its own (not a usage), which copy_class copied,
        is the original's again, and the copied set goes when nothing else uses it (copy_building: materials are shared)."""
        mine = next((r for r in (getattr(o, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesMaterial")), None)
        theirs = next((r for r in (getattr(c, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesMaterial")), None)
        if mine is None or theirs is None or theirs == mine or "Usage" in mine.RelatingMaterial.is_a() or theirs.RelatingMaterial == mine.RelatingMaterial:
            return
        copied = theirs.RelatingMaterial
        if len(theirs.RelatedObjects) == 1:
            self.m.remove(theirs)
        else:
            theirs.RelatedObjects = [x for x in theirs.RelatedObjects if x != c]
        mine.RelatedObjects = list(mine.RelatedObjects) + [c]
        self.drop(copied)

    def copy_connections(self, copies):
        """An IfcRelConnectsElements between two copied elements, such as a wall that extend_walls connected to a roof, and an
        IfcRelConnectsPathElements between two copied elements that are not both walls, such as two joined footings, are made between
        their copies; join_walls joins the walls anew."""
        import ifcopenshell.guid
        for rel in list(self.m.by_type("IfcRelConnectsElements")):
            a, b = rel.RelatingElement, rel.RelatedElement
            if a is None or b is None or a.id() not in copies or b.id() not in copies:
                continue
            if rel.is_a("IfcRelConnectsPathElements"):
                if a.is_a("IfcWall") and b.is_a("IfcWall"):
                    continue
                self.m.create_entity("IfcRelConnectsPathElements", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, Name=rel.Name,
                                     RelatingElement=copies[a.id()], RelatedElement=copies[b.id()], RelatingPriorities=list(rel.RelatingPriorities or ()),
                                     RelatedPriorities=list(rel.RelatedPriorities or ()), RelatedConnectionType=rel.RelatedConnectionType,
                                     RelatingConnectionType=rel.RelatingConnectionType)
            elif rel.is_a() == "IfcRelConnectsElements":
                self.m.create_entity("IfcRelConnectsElements", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, Name=rel.Name,
                                     RelatingElement=copies[a.id()], RelatedElement=copies[b.id()])

    MIRROR_X = [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, 0.0]]  # a frame's x turned to -x
    # Parameterized profiles that are their own mirror image across their y axis, and those that are across their x axis (a mirror
    # across y is then a half turn of the profile).
    SYMMETRIC_Y = ("IfcRectangleProfileDef", "IfcCircleProfileDef", "IfcEllipseProfileDef", "IfcIShapeProfileDef", "IfcTShapeProfileDef")
    SYMMETRIC_X = ("IfcUShapeProfileDef", "IfcCShapeProfileDef")

    def mirror_building(self, nb, made):
        """copy_building's mirror (1.35.0): every copy made (made, the products; the building itself stays) is set as the mirror
        image of where it stood, across the vertical plane through the new building's local y axis (R, the reflection in the
        world): its placement W becomes R W M, a right-handed frame since M is a reflection too, and its shape is mirrored by M in
        its own coordinates (mirror_shape), so that R W M M p = R W p, each point's mirror image. M turns x to -x, or for an element
        that runs along its x from 0 to L as a wall does (mirror_run), x to L - x, so that it runs from the mirror image of its end
        to that of its start and keeps create_wall's form, its layers on its left (now the mirrored side), its connections at start
        and end swapped. Placements are set parents first, so that an opening, a door, a part or a covering placed in another copy
        lands where its own mirror image lies. Doors and windows that state their hand (OperationType, PartitioningType) state the
        other one."""
        NB = _cs_placement(nb.ObjectPlacement)
        R = _cs_compose(NB, _cs_compose(self.MIRROR_X, _cs_invert(NB)))
        things = [p for p in made if p.id() != nb.id() and getattr(p, "ObjectPlacement", None) is not None]
        for e in things:
            if not e.ObjectPlacement.is_a("IfcLocalPlacement") or _cs_placement(e.ObjectPlacement) is None:
                raise DataspatiumError("%s has no local placement to mirror" % self.element_label(e))

        def depth(e):
            n, pl = 0, e.ObjectPlacement
            while pl is not None and pl.is_a("IfcLocalPlacement") and n < 64:
                n, pl = n + 1, pl.PlacementRelTo
            return n
        things.sort(key=lambda e: (depth(e), e.id()))
        world = {e.id(): _cs_placement(e.ObjectPlacement) for e in things}
        runs = {e.id(): self.mirror_run(e) for e in things}
        for e in things:
            if self.give_hand(e, R, world[e.id()]):  # a door or window of a handed type takes the type of the other hand (1.36.0)
                self.touch(e)
                continue
            c = runs[e.id()]
            M = [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [2.0 * c, 0.0, 0.0]]
            pl = e.ObjectPlacement
            self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(pl.PlacementRelTo)), _cs_compose(R, _cs_compose(world[e.id()], M))))
            self.mirror_shape(e, c)
            self.mirror_hand(e)
            self.touch(e)
        for rel in self.m.by_type("IfcRelConnectsPathElements"):
            for side in ("Relating", "Related"):
                x = getattr(rel, side + "Element")
                if x is not None and runs.get(x.id()) and getattr(rel, side + "ConnectionType") in ("ATSTART", "ATEND"):
                    setattr(rel, side + "ConnectionType", "ATEND" if getattr(rel, side + "ConnectionType") == "ATSTART" else "ATSTART")

    def mirror_run(self, e):
        """Half the length (file units) of an element whose Axis is one straight line from its origin along its x, as create_wall
        draws a wall's: it is mirrored across the middle of its axis; 0 for any other element, mirrored across its y axis."""
        rep = getattr(e, "Representation", None)
        for r in (rep.Representations if rep is not None else ()):
            if (r.RepresentationIdentifier or "") == "Axis" and len(r.Items or ()) == 1 and r.Items[0].is_a("IfcPolyline") and len(r.Items[0].Points) == 2:
                a, b = (([float(c) for c in p.Coordinates] + [0.0])[:3] for p in r.Items[0].Points)
                if max(abs(c) for c in a) < 1e-9 and abs(b[1]) < 1e-9 and abs(b[2]) < 1e-9 and b[0] > 1e-9:
                    return b[0] / 2.0
        return 0.0

    def mirror_hand(self, e):
        """A mirrored door or window states the other hand where it states one: LEFT and RIGHT swapped in its OperationType or
        PartitioningType (IFC4 and later); a type's stays as it is, which a note says when it states a hand."""
        if not (e.is_a("IfcDoor") or e.is_a("IfcWindow")) or self.m.schema == "IFC2X3":
            return
        import ifcopenshell.util.element as el
        typ = el.get_type(e)
        for attribute in ("OperationType", "PartitioningType"):
            value = getattr(e, attribute, None)
            if isinstance(value, str) and ("LEFT" in value or "RIGHT" in value):
                setattr(e, attribute, value.replace("LEFT", "\0").replace("RIGHT", "LEFT").replace("\0", "RIGHT"))
            theirs = getattr(typ, attribute, None) if typ is not None else None
            if value is None and isinstance(theirs, str) and ("LEFT" in theirs or "RIGHT" in theirs):
                self.note_once("%s %r states %s; the mirrored copies of its doors and windows open to the other hand" % (typ.is_a(), _ifc_text(typ.Name) or "", theirs))

    @staticmethod
    def hand_swapped(value):
        """A value with LEFT and RIGHT swapped (SINGLE_SWING_LEFT and SINGLE_SWING_RIGHT, SIDEHUNGLEFTHAND, ...); None for one that
        names neither."""
        if not isinstance(value, str) or ("LEFT" not in value and "RIGHT" not in value):
            return None
        return value.replace("LEFT", "\0").replace("RIGHT", "LEFT").replace("\0", "RIGHT")

    @staticmethod
    def hand_name(name):
        """The name of a type of the other hand: Left and Right swapped where the name says one (keeping their case), else the name
        with " (mirrored)", or without it where it has it already, so that a type mirrored back is named as it was."""
        text = str(name or "Type")
        if text.endswith(" (mirrored)"):
            return text[:-len(" (mirrored)")]
        if re.search(r"(?i)\b(left|right)\b", text):
            def swap(m):
                w = m.group(0)
                other = "right" if w.lower() == "left" else "left"
                return other.upper() if w.isupper() else other.capitalize() if w[0].isupper() else other
            return re.sub(r"(?i)\b(left|right)\b", swap, text)
        return text + " (mirrored)"

    def handed(self, typ):
        """The attribute and the value a door or window type states its hand in (OperationType, PartitioningType; IFC4 and later), or
        (None, None)."""
        if typ is None or self.m.schema == "IFC2X3" or not (typ.is_a("IfcDoorType") or typ.is_a("IfcWindowType")):
            return None, None
        for attribute in ("OperationType", "PartitioningType"):
            if self.hand_swapped(getattr(typ, attribute, None)) is not None:
                return attribute, getattr(typ, attribute)
        return None, None

    def hand_type(self, typ):
        """The type of the other hand of a door or window type that states one (1.36.0, phase K8): made once per change set and
        found again in the model (a type of typ's class and predefined type, named hand_name(typ.Name), stating the other hand). It is
        typ's mirror image: a copy (copy_class, with its property sets and material, its classes and its declaration, but not its
        library's reference, since the library holds typ) named hand_name, its OperationType or PartitioningType and its panels'
        PanelPosition and OperationType of the other hand, and its representation maps made anew with their items mirrored across
        the middle of the type's extent along its x (mirror_item), so that its shape lies where typ's lies. None when typ states no
        hand or an item of its maps has a form mirror_item does not mirror; what an attempt made is then removed."""
        attribute, value = self.handed(typ)
        if attribute is None:
            return None
        if typ.id() in self._hands:
            return self._hands[typ.id()]
        name, other = self.hand_name(typ.Name), self.hand_swapped(value)
        for t in self.m.by_type(typ.is_a()):
            if t != typ and t.Name == name and getattr(t, attribute, None) == other and getattr(t, "PredefinedType", None) == getattr(typ, "PredefinedType", None):
                self._hands[typ.id()] = t
                return t
        import ifcopenshell.util.element as el
        maps = list(typ.RepresentationMaps or ())
        xs = [p[0] for rm in maps for i in (rm.MappedRepresentation.Items or ()) for p in _cs_item_points(i)]
        c = (min(xs) + max(xs)) / 2.0 if xs else 0.0
        top, memo, made = int(self.m.get_max_id() or 0), {}, []
        try:
            for rm in maps:
                r = rm.MappedRepresentation
                items = [self.mirror_item(i, c, memo) for i in (r.Items or ())]
                origin = el.copy_deep(self.m, rm.MappingOrigin) if rm.MappingOrigin is not None else None
                made.append(self.m.createIfcRepresentationMap(origin, self.m.createIfcShapeRepresentation(
                    r.ContextOfItems, r.RepresentationIdentifier, r.RepresentationType, items)))
        except _NotMirrored as why:
            for i in range(int(self.m.get_max_id() or 0), top, -1):
                try:
                    self.m.remove(self.m.by_id(i))
                except RuntimeError:
                    pass
            self.note_once("%s %r states %s, but its shape holds an %s, which the app does not mirror item by item, so its mirrored doors "
                           "and windows keep it and open to the other hand" % (typ.is_a(), _ifc_text(typ.Name) or "", value, why))
            self._hands[typ.id()] = None
            return None
        new = self.copy_class(typ)
        new.Name = name
        setattr(new, attribute, other)
        new.RepresentationMaps = made or None
        for pset in new.HasPropertySets or ():
            if pset.is_a("IfcDoorPanelProperties") or pset.is_a("IfcWindowPanelProperties"):
                for key in ("PanelPosition", "OperationType"):
                    swapped = self.hand_swapped(getattr(pset, key, None))
                    if swapped is not None:
                        setattr(pset, key, swapped)
        for rel in list(getattr(new, "HasAssociations", None) or ()):
            if rel.is_a("IfcRelAssociatesLibrary"):  # the library holds typ, not its mirror image
                rest = [x for x in rel.RelatedObjects if x != new]
                if rest:
                    rel.RelatedObjects = rest
                else:
                    self.remove_relation(rel)
        self.share_material(typ, new)
        self.register(new, ref=False)
        self._hands[typ.id()], self._hands[new.id()] = new, typ
        return new

    def give_hand(self, e, R, W0):
        """A door or window of a type that states its hand (handed), mirrored by R (a reflection, world matrix) from where its world
        frame was W0, made the exact mirror image of what it was with the type of the other hand (hand_type, 1.36.0): its shape maps
        the new type's maps through the operators it had, its placement is R W0 X, X = T O M O⁻¹ T⁻¹ (T its operator, O the map's
        origin, M the type's mirror), a right-handed frame relative to its parent, so that it lies where its mirror image lies; its
        own OperationType or PartitioningType states the other hand, and it is typed by the new type. Only when every representation
        maps one of the type's maps through one operator of scale 1; returns whether it did, else e is left as it was."""
        import ifcopenshell.util.element as el
        import ifcopenshell.guid
        if not (e.is_a("IfcDoor") or e.is_a("IfcWindow")) or not self.movable(e):
            return False
        typ = el.get_type(e)
        if self.handed(typ)[0] is None:
            return False
        maps = list(typ.RepresentationMaps or ())
        rep = getattr(e, "Representation", None)
        reps = list(rep.Representations or ()) if rep is not None else []
        items = [i for r in reps for i in (r.Items or ())]
        if not items or any(not i.is_a("IfcMappedItem") or i.MappingSource not in maps or i.MappingTarget is None
                            or i.MappingTarget.is_a() != "IfcCartesianTransformationOperator3D" for i in items):
            return False
        frames = set()
        for i in items:
            T, scale = _cs_operator(i.MappingTarget)
            if abs(scale - 1.0) > 1e-9 or (i.MappingSource.MappingOrigin is not None and not i.MappingSource.MappingOrigin.is_a("IfcAxis2Placement3D")):
                return False
            frames.add(tuple(round(v, 9) for row in _cs_compose(T, _cs_axes(i.MappingSource.MappingOrigin)) for v in row))
        if len(frames) != 1:
            return False
        new = self.hand_type(typ)
        if new is None:
            return False
        xs = [p[0] for rm in maps for i in (rm.MappedRepresentation.Items or ()) for p in _cs_item_points(i)]
        c = (min(xs) + max(xs)) / 2.0 if xs else 0.0
        TO = [list(v) for v in zip(*[iter(next(iter(frames)))] * 3)]
        X = _cs_compose(TO, _cs_compose([[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [2.0 * c, 0.0, 0.0]], _cs_invert(TO)))
        pl = e.ObjectPlacement
        self.set_local(pl, _cs_compose(_cs_invert(_cs_placement(pl.PlacementRelTo)), _cs_compose(R, _cs_compose(W0, X))))
        pairs = dict(zip([m.id() for m in maps], new.RepresentationMaps or ()))
        for r in reps:
            for i in list(r.Items or ()):
                self.replace_item(r, i, self.m.createIfcMappedItem(pairs[i.MappingSource.id()], el.copy_deep(self.m, i.MappingTarget)))
        for attribute in ("OperationType", "PartitioningType"):
            swapped = self.hand_swapped(getattr(e, attribute, None))
            if swapped is not None:
                setattr(e, attribute, swapped)
        for rel in list(getattr(e, "IsTypedBy", None) or getattr(e, "IsDefinedBy", None) or ()):
            if rel.is_a("IfcRelDefinesByType") and rel.RelatingType == typ:
                rest = [x for x in rel.RelatedObjects if x != e]
                if rest:
                    rel.RelatedObjects = rest
                else:
                    self.remove_relation(rel)
        held = next((r for r in (getattr(new, "Types", None) or ()) if r.is_a("IfcRelDefinesByType")), None)
        if held is not None:
            held.RelatedObjects = list(held.RelatedObjects) + [e]
        else:
            self.m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[e], RelatingType=new)
        return True

    def mirror_shape(self, e, c):
        """Mirror each of e's shape representations in its own coordinates by x to 2c - x (mirror_item): its items made anew as their
        mirror images, styles kept (replace_item). A representation with an item of another form is mirrored as a whole instead: it
        becomes the source of an IfcRepresentationMap, and e maps it through an IfcCartesianTransformationOperator that turns x to
        -x (Axis1 the negated x, its axes left-handed: the mirroring ISO 10303-42 gives the operator), which a note says."""
        rep = getattr(e, "Representation", None)
        if rep is None:
            return
        for r in list(rep.Representations or ()):
            top, memo = int(self.m.get_max_id() or 0), {}
            axis = (r.RepresentationIdentifier or "") == "Axis" and c != 0.0
            try:
                new = [self.mirror_item(i, c, memo, axis) for i in (r.Items or ())]
            except _NotMirrored as why:
                for i in range(int(self.m.get_max_id() or 0), top, -1):  # what the attempt made, which nothing else uses
                    try:
                        self.m.remove(self.m.by_id(i))
                    except RuntimeError:
                        pass
                self.mirror_mapped(rep, r, c)
                self.note_once("the %s shape of %s holds an %s, which the app does not mirror item by item, so the copy maps that shape "
                               "mirrored (IfcMappedItem)" % (r.RepresentationIdentifier or "", self.element_label(e), why))
                continue
            for old, n in zip(list(r.Items or ()), new):
                if n.id() != old.id():
                    self.replace_item(r, old, n)

    def mirror_mapped(self, shape, r, c):
        """The representation r of the product shape `shape` mirrored as a whole: the source of a new IfcRepresentationMap, mapped by
        an IfcMappedItem through an operator of x to 2c - x, in a new representation of the same context and identifier."""
        context = r.ContextOfItems
        while context is not None and context.is_a("IfcGeometricRepresentationSubContext") and context.ParentContext is not None:
            context = context.ParentContext
        flat = context is not None and int(context.CoordinateSpaceDimension or 3) == 2
        if flat:
            origin = self.m.createIfcAxis2Placement2D(self.point(0.0, 0.0), None)
            target = self.m.createIfcCartesianTransformationOperator2D(self.direction(-1.0, 0.0), self.direction(0.0, 1.0), self.point(2.0 * c, 0.0), 1.0)
        else:
            origin = self.axis3(0.0, 0.0, 0.0)
            target = self.m.createIfcCartesianTransformationOperator3D(self.direction(-1.0, 0.0, 0.0), self.direction(0.0, 1.0, 0.0),
                                                                     self.point(2.0 * c, 0.0, 0.0), 1.0, self.direction(0.0, 0.0, 1.0))
        source = self.m.createIfcRepresentationMap(origin, r)
        item = self.m.createIfcMappedItem(source, target)
        new = self.m.createIfcShapeRepresentation(r.ContextOfItems, r.RepresentationIdentifier, "MappedRepresentation", [item])
        shape.Representations = [new if x.id() == r.id() else x for x in shape.Representations]

    def mirror_matrix(self, A, c):
        """A frame A (a matrix of the item's coordinates) mirrored: Mc A MX, right-handed, Mc turning x to 2c - x."""
        Mc = [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [2.0 * c, 0.0, 0.0]]
        return _cs_compose(Mc, _cs_compose(A, self.MIRROR_X))

    def placement_of(self, m, flat):
        """An IfcAxis2Placement3D (or 2D, flat) of the matrix m (file units)."""
        r = [[round(v, 12) + 0.0 for v in m[k]] for k in range(3)] + [[round(v, 9) + 0.0 for v in m[3]]]
        if flat:
            return self.m.createIfcAxis2Placement2D(self.point(r[3][0], r[3][1]), self.direction(r[0][0], r[0][1]))
        return self.m.createIfcAxis2Placement3D(self.point(*r[3]), self.direction(*r[2]), self.direction(*r[0]))

    def mirror_item(self, x, c, memo, reverse=False):
        """The mirror image of the geometric item x by x to 2c - x in its own coordinates, made anew (nothing x uses is changed):
        points and lists of points mirrored, polylines and loops that close reversed so that they keep their sense (and an open one
        with reverse, a run's Axis), faces turned so that they still face out, placements mirrored (mirror_matrix) with what lies in
        them mirrored by x to -x, extrusions along the mirrored direction (mirror_profile), booleans of mirrored operands, mapped
        items through an operator of x to 2c - x times theirs; _NotMirrored for any other form."""
        import ifcopenshell.util.element as el
        key = (x.id(), c, reverse)
        if key in memo:
            return memo[key]

        def again(y, at=c, back=False):
            return self.mirror_item(y, at, memo, back) if y is not None else None

        def flip(co, at=c):
            co = [float(v) for v in co]
            return [round(2.0 * at - co[0], 9) + 0.0] + co[1:]
        if x.is_a("IfcCartesianPoint"):
            n = self.point(*flip(x.Coordinates))
        elif x.is_a("IfcDirection"):
            n = self.direction(*([-float(x.DirectionRatios[0])] + [float(v) for v in x.DirectionRatios[1:]]))
        elif x.is_a() in ("IfcPolyline",):
            pts = [again(p) for p in x.Points]
            closed = len(pts) > 2 and all(abs(float(a) - float(b)) < 1e-9 for a, b in zip(x.Points[0].Coordinates, x.Points[-1].Coordinates))
            n = self.m.createIfcPolyline(pts[::-1] if closed or reverse else pts)
        elif x.is_a() in ("IfcCartesianPointList2D", "IfcCartesianPointList3D"):
            n = el.copy(self.m, x)
            n.CoordList = [flip(p) for p in x.CoordList]
        elif x.is_a("IfcIndexedPolyCurve"):
            n = el.copy(self.m, x)
            n.Points = again(x.Points)
            if reverse:
                if x.Segments:
                    n.Segments = [self.m.create_entity(s.is_a(), list(reversed(s.wrappedValue))) for s in reversed(x.Segments)]
                else:
                    n.Points.CoordList = list(reversed(n.Points.CoordList))
        elif x.is_a() in ("IfcAxis2Placement3D", "IfcAxis2Placement2D"):
            n = self.placement_of(self.mirror_matrix(_cs_axes(x), c), x.is_a("IfcAxis2Placement2D"))
        elif x.is_a() == "IfcExtrudedAreaSolid":
            P = self.mirror_matrix(_cs_axes(x.Position), c)
            profile, G = self.mirror_profile(x.SweptArea, memo)
            d = [float(v) for v in x.ExtrudedDirection.DirectionRatios]
            d = _cs_turn(_cs_invert(G), [-d[0], d[1], d[2]])
            n = el.copy(self.m, x)
            n.SweptArea, n.Position = profile, self.placement_of(_cs_compose(P, G), False)
            n.ExtrudedDirection = self.direction(*[round(v, 12) + 0.0 for v in d])
        elif x.is_a("IfcBooleanResult"):
            n = el.copy(self.m, x)
            n.FirstOperand, n.SecondOperand = again(x.FirstOperand), again(x.SecondOperand)
        elif x.is_a() in ("IfcHalfSpaceSolid", "IfcBoxedHalfSpace", "IfcPolygonalBoundedHalfSpace"):
            n = el.copy(self.m, x)
            n.BaseSurface = again(x.BaseSurface)
            if x.is_a("IfcBoxedHalfSpace"):
                n.Enclosure = again(x.Enclosure)
            if x.is_a("IfcPolygonalBoundedHalfSpace"):
                n.Position = again(x.Position)
                n.PolygonalBoundary = again(x.PolygonalBoundary, 0.0)
        elif x.is_a() == "IfcPlane":
            n = el.copy(self.m, x)
            n.Position = again(x.Position)
        elif x.is_a() == "IfcBoundingBox":
            n = el.copy(self.m, x)
            co = [float(v) for v in x.Corner.Coordinates]
            n.Corner = self.point(round(2.0 * c - co[0] - float(x.XDim), 9) + 0.0, co[1], co[2])
        elif x.is_a() == "IfcTriangulatedFaceSet" or x.is_a() == "IfcPolygonalFaceSet":
            n = el.copy(self.m, x)
            n.Coordinates = again(x.Coordinates)
            if x.is_a() == "IfcTriangulatedFaceSet":
                n.CoordIndex = [[t[0], t[2], t[1]] for t in x.CoordIndex]
                if getattr(x, "Normals", None):
                    n.Normals = [[-float(v[0])] + [float(w) for w in v[1:]] for v in x.Normals]
                if getattr(x, "PnIndex", None) is None and getattr(x, "NormalIndex", None):
                    n.NormalIndex = [[t[0], t[2], t[1]] for t in x.NormalIndex]
            else:
                n.Faces = [again(f) for f in x.Faces]
        elif x.is_a("IfcIndexedPolygonalFace"):
            n = el.copy(self.m, x)
            n.CoordIndex = list(reversed(x.CoordIndex))
            if x.is_a("IfcIndexedPolygonalFaceWithVoids"):
                n.InnerCoordIndices = [list(reversed(v)) for v in x.InnerCoordIndices]
        elif x.is_a() in ("IfcFacetedBrep", "IfcFacetedBrepWithVoids"):
            n = el.copy(self.m, x)
            n.Outer = again(x.Outer)
            if x.is_a("IfcFacetedBrepWithVoids"):
                n.Voids = [again(v) for v in x.Voids]
        elif x.is_a() in ("IfcShellBasedSurfaceModel",):
            n = el.copy(self.m, x)
            n.SbsmBoundary = [again(s) for s in x.SbsmBoundary]
        elif x.is_a() in ("IfcFaceBasedSurfaceModel",):
            n = el.copy(self.m, x)
            n.FbsmFaces = [again(s) for s in x.FbsmFaces]
        elif x.is_a() in ("IfcClosedShell", "IfcOpenShell", "IfcConnectedFaceSet"):
            n = el.copy(self.m, x)
            n.CfsFaces = [again(f) for f in x.CfsFaces]
        elif x.is_a() == "IfcFace":
            n = el.copy(self.m, x)
            n.Bounds = [again(b) for b in x.Bounds]
        elif x.is_a() in ("IfcFaceBound", "IfcFaceOuterBound"):
            n = el.copy(self.m, x)
            n.Bound = again(x.Bound)
        elif x.is_a() == "IfcPolyLoop":
            n = el.copy(self.m, x)
            n.Polygon = [again(p) for p in reversed(x.Polygon)]
        elif x.is_a() in ("IfcGeometricCurveSet", "IfcGeometricSet"):
            n = el.copy(self.m, x)
            n.Elements = [again(y) for y in x.Elements]
        elif x.is_a() == "IfcSweptDiskSolid":
            n = el.copy(self.m, x)
            n.Directrix = again(x.Directrix)
        elif x.is_a() == "IfcMappedItem" and x.MappingTarget is not None and x.MappingTarget.is_a() == "IfcCartesianTransformationOperator3D":
            m, scale = _cs_operator(x.MappingTarget)
            t = _cs_compose([[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [2.0 * c, 0.0, 0.0]], m)
            n = el.copy(self.m, x)
            n.MappingTarget = self.m.createIfcCartesianTransformationOperator3D(
                self.direction(*[round(v / scale, 12) + 0.0 for v in t[0]]), self.direction(*[round(v / scale, 12) + 0.0 for v in t[1]]),
                self.point(*[round(v, 9) + 0.0 for v in t[3]]), scale, self.direction(*[round(v / scale, 12) + 0.0 for v in t[2]]))
        else:
            raise _NotMirrored(x.is_a())
        memo[key] = n
        return n

    def mirror_profile(self, p, memo):
        """A profile mirrored across its plane's y axis, as (profile, G): an arbitrary profile made anew of its curves mirrored
        (mirror_item); a parameterized profile that is its own mirror image across its y axis, or across its x axis, kept as it is
        (also where a material profile shares it), and G the turn and shift in its plane that lays it where its mirror image lies."""
        import ifcopenshell.util.element as el
        if p.is_a() in ("IfcArbitraryClosedProfileDef", "IfcArbitraryProfileDefWithVoids"):
            n = el.copy(self.m, p)
            n.OuterCurve = self.mirror_item(p.OuterCurve, 0.0, memo)
            if p.is_a("IfcArbitraryProfileDefWithVoids"):
                n.InnerCurves = [self.mirror_item(y, 0.0, memo) for y in p.InnerCurves]
            return n, _cs_axes(None)
        if p.is_a() in self.SYMMETRIC_Y or p.is_a() in self.SYMMETRIC_X or p.is_a() in ("IfcRoundedRectangleProfileDef", "IfcRectangleHollowProfileDef",
                                                                                      "IfcCircleHollowProfileDef", "IfcAsymmetricIShapeProfileDef"):
            Q = _cs_axes(getattr(p, "Position", None))
            G = _cs_compose(self.mirror_matrix(Q, 0.0), _cs_invert(Q))
            if p.is_a() in self.SYMMETRIC_X:
                G = _cs_compose(self.mirror_matrix(Q, 0.0), _cs_compose([[-1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, 0.0]], _cs_invert(Q)))
            return p, G
        raise _NotMirrored(p.is_a())

    # -- the plot's boundary and setback lines (1.34.0, decision B-146: IfcAnnotation SURVEY, the course's section 127)
    PROPERTY_LINES = {"boundary": ("PROPERTYLINE", "Property boundary"), "setback": ("SETBACK", "Setback line")}

    def op_create_property_line(self, op):
        """A plot's boundary or a setback line (the course's section 127, decision B-146): an IfcAnnotation with a ref contained in the
        IfcSite, placed in the project's coordinates, its 'Annotation' representation a Curve2D polyline in the Plan context's
        'Annotation' sub-context (PLAN_VIEW): outline closed, or points open. IFC 4.3 gives it PredefinedType SURVEY (survey lines or
        areas, as a boundary from the cadastral map is); ObjectType says which, PROPERTYLINE or SETBACK, in every schema, since IFC4 and
        IFC2X3 have no PredefinedType. The site itself gets no representation (buildingSMART's rule SPS008); land_id goes to the
        site's Pset_LandRegistration.LandID (IFC4 and later; IFC2X3 has no such set, which a note says)."""
        from shapely.geometry import LineString, Polygon
        kind = str(op.get("kind") or "boundary").strip().lower()
        if kind not in self.PROPERTY_LINES:
            raise DataspatiumError("kind must be boundary or setback")
        outline, points = op.get("outline"), op.get("points")
        if (outline is None) == (points is None):
            raise DataspatiumError("give outline (a closed boundary) or points (an open line), one of them")
        closed = outline is not None
        given = outline if closed else points
        if not isinstance(given, (list, tuple)) or len(given) < (3 if closed else 2):
            raise DataspatiumError("outline must be at least three [x, y] points" if closed else "points must be at least two [x, y] points")
        if len(given) > self.MAX_OUTLINE:
            raise DataspatiumError("a line has at most %d corners" % self.MAX_OUTLINE)
        pts = [_cs_xy(p, "outline" if closed else "points") for p in given]
        while closed and len(pts) > 1 and pts[-1] == pts[0]:
            pts.pop()
        if any(a == b for a, b in zip(pts, pts[1:])):
            raise DataspatiumError("two points in a row are the same")
        if closed and (len(pts) < 3 or not Polygon(pts).is_valid or Polygon(pts).area < 0.01):
            raise DataspatiumError("the outline crosses itself or encloses no area")
        if not closed and (not LineString(pts).is_simple or LineString(pts).length < self.MIN_WALL):
            raise DataspatiumError("the line crosses itself or is shorter than %g m" % self.MIN_WALL)
        land = op.get("land_id")
        land = str(land).strip()[:self.IFC_TEXT] if land is not None and str(land).strip() else None
        template = None
        if land is not None and self.m.schema != "IFC2X3":
            template, pset = self.property_template("Pset_LandRegistration")
            values = self.checked_properties(template, pset, {"LandID": land})
        site = self.site()
        context = self.plan_annotation_context()
        object_type, default = self.PROPERTY_LINES[kind]
        e = self.root("IfcAnnotation", op.get("name") or default)
        e.ObjectType = object_type
        if _ifc_enum_items(self.check_class("IfcAnnotation")) is not None:
            self.predefined(e, "SURVEY")
        e.ObjectPlacement = self.project_placement(site.ObjectPlacement, 0.0, 0.0, 0.0)
        u = [(self.u(x), self.u(y)) for x, y in pts]
        curve = self.closed(u) if closed else self.m.createIfcPolyline([self.point(x, y) for x, y in u])
        e.Representation = self.m.createIfcProductDefinitionShape(None, None, [self.m.createIfcShapeRepresentation(context, "Annotation", "Curve2D", [curve])])
        self.contain(e, site)
        if template is not None:
            self.put_properties(site, template, pset, values)
            self.touch(site)
        elif land is not None:
            self.note_once("IFC2X3 has no Pset_LandRegistration, so the land_id %r was left out" % land)
        self.register(e, site)

    def plan_annotation_context(self):
        """The 'Annotation' sub-context (PLAN_VIEW) of the Plan context, each made when the file has none; a Plan context made here
        gets the map conversion the model context has, so that every context has the same one (buildingSMART's rule GRF001)."""
        import ifcopenshell.api.context
        for c in self.m.by_type("IfcGeometricRepresentationSubContext"):
            if (c.ContextIdentifier or "") == "Annotation" and (c.TargetView or "") == "PLAN_VIEW" and (c.ContextType or "") == "Plan":
                return c
        parents = [c for c in self.m.by_type("IfcGeometricRepresentationContext") if not c.is_a("IfcGeometricRepresentationSubContext")
                   and (c.ContextType or "") == "Plan"]
        if parents:
            plan = parents[0]
        else:
            plan = ifcopenshell.api.context.add_context(self.m, context_type="Plan")
            if self.m.schema != "IFC2X3":
                for conversion in [c for c in self.m.by_type("IfcMapConversion") if c.SourceCRS is not None and c.SourceCRS.is_a("IfcGeometricRepresentationContext")][:1]:
                    info = {k: v for k, v in conversion.get_info(recursive=False).items() if k not in ("id", "type")}
                    self.m.create_entity("IfcMapConversion", **dict(info, SourceCRS=plan))
        return ifcopenshell.api.context.add_context(self.m, context_type="Plan", context_identifier="Annotation", target_view="PLAN_VIEW", parent=plan)

    # -- the model's responsible party (recommendation 8 of the study of the IFC and BCF guidelines)
    def op_set_document(self, op):
        """A reference to a document outside the model on the elements (1.9.0): an IfcDocumentReference with the document's address
        (Location), its identity in its register (Identification; ItemReference in IFC2X3), its Name and its Description (none in
        IFC2X3), related to the elements by an IfcRelAssociatesDocument. Such as the detailed plan a site lies in: its address and its
        identity at Lantmäteriet on the IfcSite, the plan itself staying in its own standard. A reference is the model's one of the
        same identification, else of the same location, else of the same name; it is changed in place, so its relation keeps its
        GlobalId, and a second call adds the elements it is not yet on. With remove true the reference leaves the elements given, and
        a reference on nothing goes. The STEP id guard (a reference named StepIdGuard) is never touched."""
        import ifcopenshell.guid
        import re
        text = lambda key, n=255: str(op.get(key) or "").strip()[:n] or None  # noqa: E731
        name, location, ident, about = text("name"), text("location", 2000), text("identification"), text("description")
        if location is not None and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:\S+$", location):
            raise DataspatiumError("location must be an address (a URI such as https://...), or null")
        if not name and not ident and not location:
            raise DataspatiumError("name, identification or location is required: say which document")
        elements = self.elements(op)
        for e in elements:
            if not e.is_a("IfcObjectDefinition"):
                raise DataspatiumError("#%d is an %s: a document reference goes on elements, types and the spatial structure (project, site, building, storey, space)" % (e.id(), e.is_a()))
        x2 = self.m.schema == "IFC2X3"
        refs = [r for r in self.m.by_type("IfcDocumentReference") if not _ifc_is_guard(r)]
        ident_of = lambda r: (r.ItemReference if x2 else r.Identification) or None  # noqa: E731
        ref = (next((r for r in refs if ident and ident_of(r) == ident), None)
               or next((r for r in refs if location and not ident and r.Location == location), None)
               or next((r for r in refs if name and not ident and not location and r.Name == name), None))
        rels = [r for r in self.m.by_type("IfcRelAssociatesDocument") if ref is not None and r.RelatingDocument == ref]
        if op.get("remove"):
            if ref is None:
                raise DataspatiumError("the model has no reference to that document")
            gone = {e.id() for e in elements}
            for rel in rels:
                left = [o for o in rel.RelatedObjects if o.id() not in gone]
                if left:
                    rel.RelatedObjects = left
                else:
                    self.m.remove(rel)
            for e in elements:
                self.touch(e)
            if not self.m.get_inverse(ref):
                self.m.remove(ref)
            return
        if ref is None:
            ref = self.m.create_entity("IfcDocumentReference")
        ref.Location = location
        ref.Name = name
        if x2:
            ref.ItemReference = ident
        else:
            ref.Identification = ident
            ref.Description = about
        on = {o.id() for rel in rels for o in rel.RelatedObjects}
        new = [e for e in elements if e.id() not in on]
        if new:
            if rels:
                rels[0].RelatedObjects = list(rels[0].RelatedObjects) + new
            else:
                rel = self.m.create_entity("IfcRelAssociatesDocument", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=new, RelatingDocument=ref)
                self.register(rel, ref=False)
        for e in elements:
            self.touch(e)

    # -- drawings stored IFC's way (1.37.0, catalogue 1.33.0)
    DRAWING_VIEWS = ("PLAN_VIEW", "SECTION_VIEW", "ELEVATION_VIEW", "REFLECTED_PLAN_VIEW")
    DOCUMENT_STATUSES = ("DRAFT", "FINALDRAFT", "FINAL", "REVISION", "NOTDEFINED")
    MAX_DRAWING_SCALE = 100000  # 1:100000; the smallest is above 0, such as 0.5 for 2:1
    MAX_DRAWING_EXTENT = 10000.0  # metres: a view volume's width, height and far, and a label's extent
    MAX_LABELS = 500
    DRAWING = "DRAWING"  # the ObjectType of a drawing's IfcAnnotation and IfcGroup, and the Scope of its IfcDocumentInformation
    SHEET = "SHEET"  # the Scope of a sheet's IfcDocumentInformation
    LABEL = "TEXT"  # the ObjectType of a drawing's label
    ON_SHEET = "Includes"  # the RelationshipType of a sheet's IfcDocumentInformationRelationship to the drawings on it

    def drawing_schema(self):
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("drawings are written as IFC4 and later write them (a document's references and information, an "
                                   "annotation's type); IFC2X3 has neither, so upgrade the model to IFC4 or IFC 4.3 first")

    @staticmethod
    def drawing_vector(value, key, n=3):
        """A list of n finite numbers, or an error that names the field."""
        shape = "[x, y, z]" if n == 3 else "[width, height]"
        if not isinstance(value, (list, tuple)) or len(value) != n or any(isinstance(c, bool) for c in value):
            raise DataspatiumError("%s must be %s" % (key, shape))
        try:
            v = [float(c) for c in value]
        except (TypeError, ValueError):
            raise DataspatiumError("%s must be %s, numbers" % (key, shape))
        if not all(math.isfinite(c) for c in v):
            raise DataspatiumError("%s must be %s, finite numbers" % (key, shape))
        return v

    def drawing_text(self, value, key, required=False, n=None):
        n = n or self.IFC_TEXT
        if value is None or not str(value).strip():
            if required:
                raise DataspatiumError("%s is required" % key)
            return None
        if isinstance(value, (dict, list, bool)):
            raise DataspatiumError("%s must be a text" % key)
        text = str(value).strip()
        if len(text) > n:
            raise DataspatiumError("%s is at most %d characters" % (key, n))
        return text

    def drawing_input(self, op, drawing=None):
        """create_drawing's fields (drawing None) or update_drawing's (the drawing's IfcAnnotation), all checked before anything is
        made: {name, identification, view, scale, camera, volume, storey, members, labels, sheet}. camera is (x, y, z axes, origin) in
        metres in the coordinates it is given in: x the drawing's right, y its up and z toward the viewer (the view direction
        reversed, as a camera of OpenGL or Blender looks along its -z). storey is the storey, False for the project's coordinates. For
        update_drawing a field left out or null is None, and the drawing keeps it."""
        create = drawing is None
        d = {}
        d["name"] = self.drawing_text(op.get("name"), "name", required=create)
        if d["name"] is not None:
            if "/" in d["name"]:
                raise DataspatiumError("name must not have a slash")
            same = [x for x in self.drawings() if x != drawing and str(x.Name or "").strip().lower() == d["name"].lower()]
            if same:
                raise DataspatiumError("the model has a drawing named %r already (#%d); give another name, or change that one with update_drawing" % (d["name"], same[0].id()))
        d["identification"] = self.drawing_text(op.get("identification"), "identification")
        view = op.get("target_view")
        if view is None and create:
            raise DataspatiumError("target_view is required: %s" % ", ".join(self.DRAWING_VIEWS))
        if view is not None and str(view).strip().upper() not in self.DRAWING_VIEWS:
            raise DataspatiumError("target_view must be %s" % ", ".join(self.DRAWING_VIEWS))
        d["view"] = str(view).strip().upper() if view is not None else None
        scale = op.get("target_scale")
        if scale is None and create:
            raise DataspatiumError("target_scale is required: the scale's denominator, such as 100 for 1:100")
        if scale is not None:
            scale = _cs_num(op, "target_scale", positive=True, unit="the scale's denominator, such as 100 for 1:100")
            if not math.isfinite(scale) or scale > self.MAX_DRAWING_SCALE:
                raise DataspatiumError("target_scale is at most %d (1:%d)" % (self.MAX_DRAWING_SCALE, self.MAX_DRAWING_SCALE))
        d["scale"] = scale
        camera = op.get("camera")
        if camera is None and create:
            raise DataspatiumError("camera is required: {location, axis, ref_direction}")
        d["camera"] = None
        if camera is not None:
            if not isinstance(camera, dict) or set(camera) != {"location", "axis", "ref_direction"}:
                raise DataspatiumError("camera must be {location: [x, y, z], axis: [x, y, z] (the view direction), ref_direction: [x, y, z] (the drawing's right)}")
            o = self.drawing_vector(camera["location"], "camera.location")
            look = self.drawing_vector(camera["axis"], "camera.axis")
            ref = self.drawing_vector(camera["ref_direction"], "camera.ref_direction")
            if math.sqrt(_cs_dot(look, look)) < 1e-9:
                raise DataspatiumError("camera.axis, the view direction, must not be [0, 0, 0]")
            z = _cs_unit([-c for c in look])
            x = [a - _cs_dot(ref, z) * b for a, b in zip(ref, z)]
            if math.sqrt(_cs_dot(x, x)) < 1e-6 * max(1.0, math.sqrt(_cs_dot(ref, ref))):
                raise DataspatiumError("camera.ref_direction, the drawing's right, must not be [0, 0, 0] or along the view direction")
            x = _cs_unit(x)
            d["camera"] = [x, _cs_cross(z, x), z, o]
        volume = op.get("volume")
        if volume is None and create:
            raise DataspatiumError("volume is required: {width, height, near, far} in metres")
        d["volume"] = None
        if volume is not None:
            if not isinstance(volume, dict) or set(volume) != {"width", "height", "near", "far"}:
                raise DataspatiumError("volume must be {width, height, near, far} in metres")
            w, h = _cs_num(volume, "width", positive=True), _cs_num(volume, "height", positive=True)
            near, far = _cs_num(volume, "near"), _cs_num(volume, "far", positive=True)
            if near < 0 or far <= near:
                raise DataspatiumError("volume.near must be 0 or more and volume.far more than near: the view volume lies from near to far in front of the camera")
            if max(w, h, far) > self.MAX_DRAWING_EXTENT:
                raise DataspatiumError("a view volume is at most %g m wide, high and far" % self.MAX_DRAWING_EXTENT)
            d["volume"] = (w, h, near, far)
        d["storey"] = None
        if op.get("storey") is not None and str(op.get("storey")).strip():
            d["storey"] = self.storey(op.get("storey"))
        elif create:
            d["storey"] = False
        members = op.get("members")
        d["members"] = None
        if members is not None:
            if not isinstance(members, (list, tuple)):
                raise DataspatiumError("members must be a list of element ids or refs, or null")
            if len(members) > self.MAX_IDS:
                raise DataspatiumError("at most %d members" % self.MAX_IDS)
            d["members"] = []
            for x in members:
                e = self.entity(x)
                if not e.is_a("IfcProduct") or self.is_drawing(e) or e == drawing:
                    raise DataspatiumError("%s #%d is not an element a drawing shows: members are products (elements, spaces, annotations), not drawings" % (e.is_a(), e.id()))
                if e not in d["members"]:
                    d["members"].append(e)
        labels = op.get("labels")
        d["labels"] = None
        if labels is not None:
            if not isinstance(labels, (list, tuple)):
                raise DataspatiumError("labels must be a list of {element, text, position, extent}, or null")
            if len(labels) > self.MAX_LABELS:
                raise DataspatiumError("a drawing has at most %d labels" % self.MAX_LABELS)
            d["labels"] = []
            for i, label in enumerate(labels):
                key = "labels[%d]" % i
                if not isinstance(label, dict) or not {"text", "position", "extent"} <= set(label) or not set(label) <= {"element", "text", "position", "extent"}:
                    raise DataspatiumError("%s must be {element, text, position: [x, y, z], extent: [width, height]}" % key)
                element = None
                if label.get("element") is not None:
                    element = self.entity(label["element"])
                    if not (element.is_a("IfcProduct") or element.is_a("IfcTypeProduct")) or self.is_drawing(element):
                        raise DataspatiumError("%s.element: %s #%d is not a product a label can name" % (key, element.is_a(), element.id()))
                extent = self.drawing_vector(label["extent"], key + ".extent", 2)
                if min(extent) <= 0 or max(extent) > self.MAX_DRAWING_EXTENT:
                    raise DataspatiumError("%s.extent: width and height are more than 0 and at most %g m" % (key, self.MAX_DRAWING_EXTENT))
                d["labels"].append({"element": element, "text": self.drawing_text(label["text"], key + ".text", required=True),
                                    "position": self.drawing_vector(label["position"], key + ".position"), "extent": extent})
        sheet = op.get("sheet")
        d["sheet"] = None
        if sheet is not None:
            if not isinstance(sheet, dict) or not {"identification", "name"} <= set(sheet) or not set(sheet) <= {"identification", "name", "revision", "status"}:
                raise DataspatiumError("sheet must be {identification, name, revision, status}")
            status = sheet.get("status")
            if status is not None and str(status).strip().upper() not in self.DOCUMENT_STATUSES:
                raise DataspatiumError("sheet.status must be %s, or null" % ", ".join(self.DOCUMENT_STATUSES))
            d["sheet"] = {"identification": self.drawing_text(sheet["identification"], "sheet.identification", required=True),
                          "name": self.drawing_text(sheet["name"], "sheet.name", required=True),
                          "revision": self.drawing_text(sheet.get("revision"), "sheet.revision"),
                          "status": str(status).strip().upper() if status is not None else None}
        return d

    def drawings(self):
        """The model's drawings: its IfcAnnotation instances of ObjectType DRAWING."""
        return [a for a in self.m.by_type("IfcAnnotation") if self.is_drawing(a)]

    def is_drawing(self, e):
        return e.is_a("IfcAnnotation") and str(getattr(e, "ObjectType", None) or "").upper() == self.DRAWING

    def of_drawing(self, e):
        """Whether e is a drawing or one of its labels: an IfcAnnotation in a group of ObjectType DRAWING."""
        return e.is_a("IfcAnnotation") and (self.is_drawing(e) or any(r.is_a("IfcRelAssignsToGroup") and str(r.RelatingGroup.ObjectType or "").upper() == self.DRAWING
                                                                      for r in (e.HasAssignments or ())))

    def drawing_of(self, given):
        """update_drawing's and remove_drawing's id: the drawing's IfcAnnotation or its IfcGroup by GlobalId, STEP id or ref, or its
        name."""
        if given is None or (isinstance(given, str) and not given.strip()):
            raise DataspatiumError("id is required: the drawing's GlobalId, id, ref or name")
        text = str(given).strip()
        if isinstance(given, int) or text in self.refs or (len(text) == 22 and self.GUID_CHARS.issuperset(text) and not text.isdigit()) or text.isdigit():
            e = self.entity(given)
            if e.is_a("IfcGroup") and str(e.ObjectType or "").upper() == self.DRAWING:
                e = next((o for r in (e.IsGroupedBy or ()) for o in r.RelatedObjects if self.is_drawing(o)), e)
            if not self.is_drawing(e):
                raise DataspatiumError("%s #%d is not a drawing (an IfcAnnotation of ObjectType DRAWING, or its IfcGroup)" % (e.is_a(), e.id()))
            return e
        found = [a for a in self.drawings() if str(a.Name or "").strip().lower() == text.lower()]
        if not found:
            raise DataspatiumError("no drawing named %r; the drawings are %s" % (text, ", ".join(str(a.Name) for a in self.drawings()) or "none"))
        return found[0]

    def drawing_context(self, view, scale):
        """The sub-context of a drawing's view volume and labels: Annotation under the model context, its TargetView the view and its
        TargetScale 1/scale, made once for each view and scale and shared by the drawings of both."""
        import ifcopenshell.api.context
        parent = self.model_context()
        ratio = 1.0 / float(scale)
        for c in self.m.by_type("IfcGeometricRepresentationSubContext"):
            if (c.ParentContext == parent and (c.ContextIdentifier or "") == "Annotation" and c.TargetView == view and c.TargetScale is not None
                    and abs(float(c.TargetScale) - ratio) <= 1e-9 * ratio):
                return c
        c = ifcopenshell.api.context.add_context(self.m, context_type="Model", context_identifier="Annotation", target_view=view, parent=parent)
        c.TargetScale = ratio
        return c

    def drawing_parts(self, e):
        """What a drawing holds: {group, assigns (its IfcRelAssignsToGroup), labels, members, context, box (the volume's
        representation), associates, reference, information, sheets (the IfcDocumentInformationRelationship instances of the sheets
        it is on)}."""
        assigns = next((r for r in (e.HasAssignments or ()) if r.is_a("IfcRelAssignsToGroup") and str(r.RelatingGroup.ObjectType or "").upper() == self.DRAWING), None)
        box = next((r for r in (e.Representation.Representations if e.Representation is not None else ()) if r.RepresentationIdentifier == "Box"), None)
        context = box.ContextOfItems if box is not None else None
        labels, members = [], []
        for o in (assigns.RelatedObjects if assigns is not None else ()):
            if o == e:
                continue
            ours = o.is_a("IfcAnnotation") and o.Representation is not None and any(r.ContextOfItems == context for r in o.Representation.Representations)
            (labels if ours else members).append(o)
        associates = next((r for r in (e.HasAssociations or ()) if r.is_a("IfcRelAssociatesDocument") and r.RelatingDocument.is_a("IfcDocumentReference")), None)
        reference = associates.RelatingDocument if associates is not None else None
        information = reference.ReferencedDocument if reference is not None else None
        sheets = [r for r in (self.m.get_inverse(information) if information is not None else ())
                  if r.is_a("IfcDocumentInformationRelationship") and information in (r.RelatedDocuments or ())]
        return {"group": assigns.RelatingGroup if assigns is not None else None, "assigns": assigns, "labels": labels, "members": members,
                "context": context, "box": box, "associates": associates, "reference": reference, "information": information, "sheets": sheets}

    def frame_of(self, storey):
        """The matrix of the coordinates a drawing's camera and labels are given in (file units): the storey's, or the project's."""
        if storey is None:
            return _cs_axes(None)
        frame = _cs_placement(storey.ObjectPlacement)
        if frame is None:
            raise DataspatiumError("the placement of %s cannot be followed; place it with an IfcLocalPlacement" % self.storey_label(storey))
        return frame

    def place_at(self, e, parent, m):
        """e placed relative to parent's placement with the absolute matrix m (file units); its earlier placement dropped."""
        frame = _cs_placement(parent.ObjectPlacement)
        if frame is None:
            raise DataspatiumError("the placement of %s #%d cannot be followed; place it with an IfcLocalPlacement" % (parent.is_a(), parent.id()))
        old = e.ObjectPlacement
        e.ObjectPlacement = self.matrix_placement(parent.ObjectPlacement, _cs_compose(_cs_invert(frame), m))
        self.drop(old)

    def drawing_matrix(self, camera, storey):
        """The camera (drawing_input) as an absolute matrix in file units."""
        x, y, z, o = camera
        return _cs_compose(self.frame_of(storey or None), [x, y, z, [self.u(c) for c in o]])

    def annotation(self, name, object_type):
        e = self.root("IfcAnnotation", name)
        e.ObjectType = object_type
        if _ifc_enum_items(self.check_class("IfcAnnotation")) is not None:
            self.predefined(e, "USERDEFINED")
        return e

    def drawing_box(self, context, volume):
        """The view volume as an IfcBoundingBox in the camera's coordinates, from near to far in front of it (along -z)."""
        w, h, near, far = (self.u(v) for v in volume)
        box = self.m.createIfcBoundingBox(self.point(-w / 2.0, -h / 2.0, -far), w, h, far - near)
        return self.m.createIfcShapeRepresentation(context, "Box", "BoundingBox", [box])

    def put_label(self, label, given, context, parent, storey, axes, assigns_to=None):
        """A label (an IfcAnnotation of ObjectType TEXT, given or made) with its IfcTextLiteralWithExtent in the drawing's context,
        placed at its position with the drawing's axes, contained where the drawing is and assigned to the element it names by an
        IfcRelAssignsToProduct. Returns it."""
        import ifcopenshell.guid
        text = given["text"]
        a = label or self.annotation(text[:self.IFC_TEXT], self.LABEL)
        a.Name = text[:self.IFC_TEXT]
        at = _cs_at(self.frame_of(storey or None), [self.u(c) for c in given["position"]])
        self.place_at(a, parent, [axes[0], axes[1], axes[2], at])
        w, h = (self.u(v) for v in given["extent"])
        literal = self.m.createIfcTextLiteralWithExtent(text, self.m.createIfcAxis2Placement3D(self.point(0.0, 0.0, 0.0), None, None), "RIGHT",
                                                        self.m.createIfcPlanarExtent(w, h), "center")
        old = a.Representation
        a.Representation = self.m.createIfcProductDefinitionShape(None, None, [self.m.createIfcShapeRepresentation(context, "Annotation", "Text", [literal])])
        self.drop(old, keep=[r.ContextOfItems for r in (old.Representations if old is not None else ())])
        if self.container(a) != parent:
            self.contain(a, parent)
        rels = [r for r in (a.HasAssignments or ()) if r.is_a("IfcRelAssignsToProduct")]
        element = given["element"]
        for r in rels[1:] if element is not None else rels:
            self.m.remove(r)
        if element is not None:
            if rels:
                rels[0].RelatingProduct = element
            else:
                rel = self.m.create_entity("IfcRelAssignsToProduct", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[a], RelatingProduct=element)
                self.register(rel, ref=False)
        if label is None:
            self.register(a, parent, ref=False)
        else:
            self.touch(a)
        return a

    def put_sheet(self, information, sheet):
        """The drawing's document on the sheet: the sheet's IfcDocumentInformation (Scope SHEET) of the identification, made or
        changed in place, relates the drawings' documents on it by one IfcDocumentInformationRelationship. Returns the sheet."""
        found = next((x for x in self.m.by_type("IfcDocumentInformation") if str(x.Scope or "").upper() == self.SHEET
                      and x.Identification == sheet["identification"]), None)
        s = found or self.m.create_entity("IfcDocumentInformation", Identification=sheet["identification"], Name=sheet["name"], Scope=self.SHEET)
        s.Name = sheet["name"]
        if sheet["revision"] is not None:
            s.Revision = sheet["revision"]
        if sheet["status"] is not None:
            s.Status = sheet["status"]
        rel = next((r for r in self.m.by_type("IfcDocumentInformationRelationship") if r.RelatingDocument == s), None)
        if rel is None:
            self.m.create_entity("IfcDocumentInformationRelationship", RelatingDocument=s, RelatedDocuments=[information], RelationshipType=self.ON_SHEET)
        elif information not in rel.RelatedDocuments:
            rel.RelatedDocuments = list(rel.RelatedDocuments) + [information]
        return s

    def take_off_sheets(self, information, rels):
        """The drawing's document taken off the sheets of rels; a relationship left without documents goes, and so does a sheet that
        nothing else refers to."""
        for rel in rels:
            left = [x for x in rel.RelatedDocuments if x != information]
            if left:
                rel.RelatedDocuments = left
                continue
            sheet = rel.RelatingDocument
            self.m.remove(rel)
            if not self.m.get_total_inverses(sheet):
                self.m.remove(sheet)

    def drop_context(self, context):
        """A drawing's sub-context that nothing is represented in any more (one remove_deep2 took already is passed over)."""
        try:
            unused = context is not None and context.is_a("IfcGeometricRepresentationSubContext") and not self.m.get_total_inverses(context)
        except Exception:
            return
        if unused:
            self.m.remove(context)

    def op_create_drawing(self, op):
        """A drawing (1.37.0, catalogue 1.33.0) as IFC holds one, as Bonsai does without its own property set: an IfcAnnotation
        (ObjectType DRAWING, PredefinedType USERDEFINED in IFC 4.3) with a ref, its placement the camera (x the drawing's right, y its
        up, z toward the viewer) and its 'Box' representation the view volume, an IfcBoundingBox from near to far in front of the
        camera, in the Annotation sub-context of the model context whose TargetView is the drawing's view and TargetScale its scale
        (drawing_context, one for each view and scale). An IfcGroup of ObjectType DRAWING, of the drawing's name, groups it with its
        labels and, only when given, the elements it shows (members: the selection, where it differs from what lies in the volume).
        Each label is an IfcAnnotation TEXT with an IfcTextLiteralWithExtent in the same sub-context, assigned to the element it names
        by an IfcRelAssignsToProduct (put_label). The drawing as a document is an IfcDocumentInformation (Scope DRAWING) referred to by
        an IfcDocumentReference associated with the annotation (IfcRelAssociatesDocument); a sheet is an IfcDocumentInformation
        (Scope SHEET) relating the drawings' documents on it (put_sheet). Everything is checked before anything is made; IFC2X3 is
        refused (drawing_schema)."""
        import ifcopenshell.guid
        self.drawing_schema()
        d = self.drawing_input(op)
        storey = d["storey"] or None
        parent = storey or self.site()
        context = self.drawing_context(d["view"], d["scale"])
        e = self.annotation(d["name"], self.DRAWING)
        m = self.drawing_matrix(d["camera"], storey)
        self.place_at(e, parent, m)
        e.Representation = self.m.createIfcProductDefinitionShape(None, None, [self.drawing_box(context, d["volume"])])
        self.contain(e, parent)
        self.register(e, parent)
        group = self.root("IfcGroup", d["name"])
        group.ObjectType = self.DRAWING
        self.register(group, ref=False)
        labels = [self.put_label(None, given, context, parent, storey, m) for given in d["labels"] or ()]
        assigns = self.m.create_entity("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner,
                                       RelatedObjects=[e] + labels + list(d["members"] or ()), RelatingGroup=group)
        self.register(assigns, ref=False)
        ident = d["identification"] or d["name"]
        information = self.m.create_entity("IfcDocumentInformation", Identification=ident, Name=d["name"], Scope=self.DRAWING)
        # The reference has the document's identification and not its name, which is the document's (IfcDocumentReference's WR1).
        reference = self.m.create_entity("IfcDocumentReference", Identification=ident, ReferencedDocument=information)
        associates = self.m.create_entity("IfcRelAssociatesDocument", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[e], RelatingDocument=reference)
        self.register(associates, ref=False)
        if d["sheet"] is not None:
            self.put_sheet(information, d["sheet"])

    def op_update_drawing(self, op):
        """A drawing changed in place (1.37.0), keeping the GlobalIds of its annotation, group, labels and relationships; a field left
        out or null keeps its value, where the drawing is in the model too: a new storey alone moves the camera and the labels into
        it where they stand. A new view or scale moves the volume and the labels to that sub-context, and one nothing uses any more
        goes. labels replace the labels in order, the first label given changing the first label the drawing has; [] removes them.
        members replace the elements grouped with it; [] leaves none, so that it shows what lies in its volume. A sheet given moves
        the drawing's document onto that sheet (off the one it was on)."""
        import ifcopenshell.api.root
        import ifcopenshell.guid
        self.drawing_schema()
        e = self.drawing_of(op.get("id"))
        d = self.drawing_input(op, e)
        if all(d[k] is None for k in d):
            raise DataspatiumError("nothing to change: give at least one of name, identification, target_view, target_scale, camera, volume, storey, members, labels and sheet")
        p = self.drawing_parts(e)
        if p["group"] is None or p["box"] is None or p["information"] is None:
            raise DataspatiumError("the drawing #%d is not one create_drawing makes (its group, its volume or its document is missing)" % e.id())
        was = self.container(e)
        storey = d["storey"] if d["storey"] is not None else (was if was is not None and was.is_a("IfcBuildingStorey") else None)
        parent = storey or self.site()
        context = p["context"]
        if d["view"] is not None or d["scale"] is not None:
            view = d["view"] or context.TargetView
            scale = d["scale"] or (1.0 / float(context.TargetScale) if context.TargetScale else 100.0)
            context = self.drawing_context(view, scale)
        if d["name"] is not None:
            for x in (e, p["group"], p["information"]):
                x.Name = d["name"]
        if d["identification"] is not None:
            p["reference"].Identification = p["information"].Identification = d["identification"]
        m = _cs_placement(e.ObjectPlacement)
        if d["camera"] is not None:
            m = self.drawing_matrix(d["camera"], storey)
        if d["camera"] is not None or parent != was:
            self.place_at(e, parent, m)
        if parent != was:
            self.contain(e, parent)
        box = p["box"]
        box.ContextOfItems = context
        if d["volume"] is not None:
            new, old = self.drawing_box(context, d["volume"]), list(box.Items)
            box.Items = new.Items
            self.m.remove(new)
            for item in old:
                self.drop(item)
        labels = p["labels"]
        if d["labels"] is not None:
            kept = []
            for i, given in enumerate(d["labels"]):
                kept.append(self.put_label(labels[i] if i < len(labels) else None, given, context, parent, storey, m))
            for a in labels[len(d["labels"]):]:
                self.deleted.append(self.record(a))
                ifcopenshell.api.root.remove_product(self.m, product=a)
            labels = kept
        else:
            for a in labels:
                for rep in a.Representation.Representations:
                    rep.ContextOfItems = context
                if d["camera"] is not None or parent != was:
                    at = _cs_placement(a.ObjectPlacement)
                    self.place_at(a, parent, [m[0], m[1], m[2], at[3]])
                    if self.container(a) != parent:
                        self.contain(a, parent)
                    self.touch(a)
        members = d["members"] if d["members"] is not None else p["members"]
        assigns = p["assigns"]
        assigns.RelatedObjects = [e] + labels + list(members)
        if d["sheet"] is not None:
            sheet = self.put_sheet(p["information"], d["sheet"])
            self.take_off_sheets(p["information"], [r for r in p["sheets"] if r.RelatingDocument != sheet])
        if context != p["context"]:
            self.drop_context(p["context"])
        self.touch(e)
        self.touch(p["group"])

    def op_remove_drawing(self, op):
        """A drawing removed (1.37.0) with what is its own: its labels and their relationships, its group, its document's
        information, reference and association, its place on a sheet (a sheet without drawings goes, unless something else refers
        to it) and its sub-context when nothing else uses it. The elements it showed stay."""
        import ifcopenshell.api.root
        self.drawing_schema()
        if op.get("confirm") is not True:
            raise DataspatiumError("confirm must be true: remove a drawing only when the person asked for it")
        e = self.drawing_of(op.get("id"))
        p = self.drawing_parts(e)
        for a in p["labels"]:
            self.deleted.append(self.record(a))
            ifcopenshell.api.root.remove_product(self.m, product=a)
        if p["assigns"] is not None:
            self.m.remove(p["assigns"])
        if p["group"] is not None:
            self.deleted.append(self.record(p["group"]))
            self.m.remove(p["group"])
        if p["associates"] is not None:
            self.m.remove(p["associates"])
        if p["information"] is not None:
            self.take_off_sheets(p["information"], p["sheets"])
        for x in (p["reference"], p["information"]):
            if x is not None and not self.m.get_total_inverses(x):
                self.m.remove(x)
        self.deleted.append(self.record(e))
        ifcopenshell.api.root.remove_product(self.m, product=e)
        self.drop_context(p["context"])

    MAX_LINE_WIDTH = 10.0  # millimetres on the sheet: a curve's or a hatch line's width
    MAX_HATCH_SPACING = 100.0  # millimetres on the sheet: the distance between hatch lines
    MAX_HATCHINGS = 4

    @staticmethod
    def colour_of(value, key):
        """A colour given as #rrggbb, as (red, green, blue) from 0 to 1."""
        text = value.strip() if isinstance(value, str) else ""
        if len(text) != 7 or text[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in text[1:]):
            raise DataspatiumError("%s must be a colour as #rrggbb, such as #000000 for black" % key)
        return tuple(round(int(text[i:i + 2], 16) / 255.0, 6) for i in (1, 3, 5))

    @staticmethod
    def paper_of(value, key, high):
        """Millimetres on the sheet, more than 0 and at most high."""
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= high:
            raise DataspatiumError("%s is millimetres on the sheet, more than 0 and at most %g" % (key, high))
        return float(value)

    def curve_of(self, given, key):
        """A curve style's {colour, width} checked, as ((red, green, blue), millimetres)."""
        if not isinstance(given, dict) or set(given) != {"colour", "width"}:
            raise DataspatiumError("%s must be {colour: #rrggbb, width: millimetres on the sheet}" % key)
        return self.colour_of(given["colour"], key + ".colour"), self.paper_of(given["width"], key + ".width", self.MAX_LINE_WIDTH)

    def curve_style(self, curve, name=None):
        """An IfcCurveStyle of draughting (ModelOrDraughting false: its width, in the file's length unit, is on the sheet)."""
        rgb, width = curve
        return self.m.createIfcCurveStyle(name, None, self.m.create_entity("IfcPositiveLengthMeasure", round(self.u(width / 1000.0), 12)),
                                          self.m.createIfcColourRgb(None, *rgb), False)

    def op_set_material_style(self, op):
        """How a material is drawn where a drawing cuts it (1.37.0, catalogue 1.33.0): an IfcMaterialDefinitionRepresentation of
        every material of the name, its IfcStyledRepresentation ('Style', 'Material') holding one IfcStyledItem with the material's
        IfcCurveStyle (the cut's outline) and IfcFillAreaStyle (its hatching, IfcFillAreaStyleHatching, and a background colour),
        all of draughting, their widths and spacings millimetres on the sheet. The representation is in the model context (every
        view) or, with target_view, in that view's Annotation sub-context (drawing_context; target_scale too, one scale), and it
        replaces the material's earlier one in the same context; remove true takes that one off. IFC2X3 is refused."""
        self.drawing_schema()
        name = str(op.get("material") or "").strip()
        if not name:
            raise DataspatiumError("material (the name of one of the model's materials) is required")
        materials = [x for x in self.m.by_type("IfcMaterial") if str(x.Name or "") == name]
        if not materials:
            names = sorted({str(x.Name) for x in self.m.by_type("IfcMaterial") if x.Name})
            raise DataspatiumError("the model has no material named %r; its materials are %s" % (name, ", ".join(names[:30]) or "none"))
        view, scale = op.get("target_view"), op.get("target_scale")
        if view is not None and str(view).strip().upper() not in self.DRAWING_VIEWS:
            raise DataspatiumError("target_view must be %s, or null for every view" % ", ".join(self.DRAWING_VIEWS))
        if scale is not None:
            if view is None:
                raise DataspatiumError("target_scale needs a target_view")
            scale = _cs_num(op, "target_scale", positive=True, unit="the scale's denominator, such as 100 for 1:100")
            if not math.isfinite(scale) or scale > self.MAX_DRAWING_SCALE:
                raise DataspatiumError("target_scale is at most %d (1:%d)" % (self.MAX_DRAWING_SCALE, self.MAX_DRAWING_SCALE))
        remove = op.get("remove") is True
        curve, hatching, fill = op.get("curve"), op.get("hatching"), op.get("fill")
        if remove and (curve is not None or hatching is not None or fill is not None):
            raise DataspatiumError("remove takes the style off; give curve, hatching and fill null with it")
        if not remove and curve is None and not hatching and fill is None:
            raise DataspatiumError("give curve, hatching or fill, or remove true")
        if hatching is not None and (not isinstance(hatching, (list, tuple)) or len(hatching) > self.MAX_HATCHINGS):
            raise DataspatiumError("hatching is a list of at most %d sets of lines {angle, spacing, colour, width}, or null" % self.MAX_HATCHINGS)
        curve = self.curve_of(curve, "curve") if curve is not None else None
        lines = []
        for i, h in enumerate(hatching or ()):
            key = "hatching[%d]" % i
            if not isinstance(h, dict) or set(h) != {"angle", "spacing", "colour", "width"}:
                raise DataspatiumError("%s must be {angle: degrees, spacing: millimetres on the sheet, colour: #rrggbb, width: millimetres}" % key)
            angle = h["angle"]
            if isinstance(angle, bool) or not isinstance(angle, (int, float)) or not -180 <= angle <= 180:
                raise DataspatiumError("%s.angle is degrees from -180 to 180, counter-clockwise from the drawing's x axis" % key)
            lines.append((self.curve_of({"colour": h["colour"], "width": h["width"]}, key), self.paper_of(h["spacing"], key + ".spacing", self.MAX_HATCH_SPACING), float(angle)))
        fill = self.colour_of(fill, "fill") if fill is not None else None
        styles = [self.curve_style(curve, name)] if curve is not None else []
        fills = [self.m.createIfcFillAreaStyleHatching(self.curve_style(line), self.m.create_entity("IfcPositiveLengthMeasure", round(self.u(spacing / 1000.0), 12)), None, None,
                                                       math.radians(angle) / self.unit_scale("PLANEANGLEUNIT")) for line, spacing, angle in lines]
        fills += [self.m.createIfcColourRgb(None, *fill)] if fill is not None else []
        if fills:
            styles.append(self.m.createIfcFillAreaStyle(name, fills, False))
        context = self.model_context() if view is None else self.drawing_context(str(view).strip().upper(), scale)
        for mat in materials:
            mdr = next(iter(getattr(mat, "HasRepresentation", None) or ()), None)
            old = [r for r in (mdr.Representations if mdr is not None else ()) if r.ContextOfItems == context]
            if not remove:
                if mdr is None:
                    mdr = self.m.createIfcMaterialDefinitionRepresentation(None, None, [], mat)
                item = self.m.createIfcStyledItem(None, styles, None)
                mdr.Representations = [r for r in mdr.Representations if r not in old] + [self.m.createIfcStyledRepresentation(context, "Style", "Material", [item])]
            elif mdr is not None:
                mdr.Representations = [r for r in mdr.Representations if r not in old]
            for r in old:
                self.drop(r, keep=[context])
            if mdr is not None and not mdr.Representations:
                self.m.remove(mdr)
        if view is not None:
            self.drop_context(context)

    def drawing_facts(self, drawing):
        """A drawing as create_drawing takes it, read from the model (any drawing of this form, whatever program wrote it): {name,
        identification, target_view, target_scale, camera, volume, storey, members, labels, sheet}, metres in the coordinates of its
        storey, or the project's when it is in none; members and a label's element as GlobalIds; members null when it groups none."""
        e = self.drawing_of(drawing) if not hasattr(drawing, "is_a") else drawing
        p = self.drawing_parts(e)
        at = self.container(e)
        storey = at if at is not None and at.is_a("IfcBuildingStorey") else None
        back = _cs_invert(self.frame_of(storey))
        r = lambda v: round(float(v) * self.scale, 6) + 0.0  # noqa: E731
        local = _cs_compose(back, _cs_placement(e.ObjectPlacement))
        box = p["box"].Items[0] if p["box"] is not None else None
        ctx = p["context"]
        labels = []
        for a in p["labels"]:
            literal = next((i for rep in a.Representation.Representations for i in rep.Items if i.is_a("IfcTextLiteral")), None)
            target = next((x.RelatingProduct for x in (a.HasAssignments or ()) if x.is_a("IfcRelAssignsToProduct")), None)
            extent = getattr(literal, "Extent", None)
            labels.append({"element": getattr(target, "GlobalId", None), "text": literal.Literal if literal is not None else None,
                           "position": [r(c) for c in _cs_at(back, _cs_placement(a.ObjectPlacement)[3])],
                           "extent": [r(extent.SizeInX), r(extent.SizeInY)] if extent is not None else None})
        sheet = next((x.RelatingDocument for x in p["sheets"]), None)
        return {"name": e.Name, "identification": p["information"].Identification if p["information"] is not None else None,
                "target_view": ctx.TargetView if ctx is not None else None,
                "target_scale": round(1.0 / float(ctx.TargetScale), 6) if ctx is not None and ctx.TargetScale else None,
                "camera": {"location": [r(c) for c in local[3]], "axis": [round(-c, 9) + 0.0 for c in local[2]], "ref_direction": [round(c, 9) + 0.0 for c in local[0]]},
                "volume": {"width": r(box.XDim), "height": r(box.YDim), "near": r(-float(box.Corner.Coordinates[2]) - float(box.ZDim)),
                           "far": r(-float(box.Corner.Coordinates[2]))} if box is not None else None,
                "storey": storey.GlobalId if storey is not None else None,
                "members": [x.GlobalId for x in p["members"]] or None, "labels": labels,
                "sheet": {"identification": sheet.Identification, "name": sheet.Name, "revision": sheet.Revision, "status": sheet.Status} if sheet is not None else None}

    def group_class(self, kind, predefined):
        """The class set_group gives a group of `kind` with `predefined`: IfcZone for a zone (which takes no type); for a system
        IfcDistributionSystem when its enumeration has the value (heating, ventilation, electricity ...), else IfcBuildingSystem
        when that one's has it (load bearing, outer shell, fenestration ...), and IfcSystem without one. IFC2X3 has neither
        subtype, so there a system is an IfcSystem whose ObjectType names its type."""
        if kind == "zone":
            if predefined is not None:
                raise DataspatiumError("a zone takes no predefined_type; leave it null")
            return "IfcZone"
        if predefined is None:
            return "IfcSystem"
        if predefined in ("USERDEFINED", "NOTDEFINED"):
            raise DataspatiumError("predefined_type must name the system's type, such as HEATING or LOADBEARING; null for a system of no type")
        if self.m.schema == "IFC2X3":
            return "IfcSystem"
        offered = []
        for cls in ("IfcDistributionSystem", "IfcBuildingSystem"):
            decl = _ifc_declaration(self.schema_def(), cls)
            items = _ifc_enum_items(decl) if decl is not None else None
            if items and predefined in items:
                return cls
            offered += [i for i in items or () if i not in ("USERDEFINED", "NOTDEFINED")]
        raise DataspatiumError("%s is the type of no system in %s; it takes %s, or null" % (predefined, self.schema_def().name(), ", ".join(offered)))

    def group_members(self, cls, predefined, group, elements):
        """set_group's members checked against the group of class `cls` (the model's group, or the one about to be made, so that
        a refused step makes nothing): a zone groups spaces, spatial zones and other zones; a distribution system distribution
        elements (IfcDistributionElement); another system elements (IfcElement), never openings."""
        decl = self.check_class(cls)
        names = set()
        while decl is not None:
            names.add(decl.name())
            decl = decl.supertype()
        for e in elements:
            label = "%s #%d %r" % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "")
            if group is not None and e == group:
                raise DataspatiumError("%s cannot be a member of itself" % label)
            if "IfcZone" in names:
                if not any(e.is_a(c) for c in ("IfcSpace", "IfcSpatialZone", "IfcZone")):
                    raise DataspatiumError("%s is not a space: a zone groups spaces (IfcSpace), spatial zones and zones" % label)
            elif "IfcDistributionSystem" in names:
                if not e.is_a("IfcDistributionElement"):
                    raise DataspatiumError("%s is not a distribution element: a %s system groups ducts, pipes, cables, terminals and the like; give it another type, or none" % (label, predefined))
            elif not e.is_a("IfcElement") or e.is_a("IfcFeatureElement"):
                raise DataspatiumError("%s is not an element: a system groups elements" % label)

    def buildings_of(self, elements):
        """The buildings the elements stand in, through their storeys or spaces and the aggregation above them, in order."""
        import ifcopenshell.util.element as el
        out = []
        for e in elements:
            at, seen = el.get_container(e) or (e if self.spatial(e) else None), 0
            while at is not None and not at.is_a("IfcBuilding") and seen < 16:
                at, seen = el.get_aggregate(at), seen + 1
            if at is not None and at.is_a("IfcBuilding") and at not in out:
                out.append(at)
        return out

    def op_set_group(self, op):
        """A zone or a system (1.19.0): an IfcZone of spaces, such as a flat or a fire compartment, or a system of elements, such as
        a heating system (IfcDistributionSystem) or the load-bearing structure (IfcBuildingSystem), its members assigned by an
        IfcRelAssignsToGroup and a system serving the buildings they stand in by an IfcRelServicesBuildings. The model's group of
        the kind and name is changed in place, so a second call adds members (and a long_name or predefined_type given changes it);
        with remove true the members given leave it, and a group without members goes with its relations."""
        import ifcopenshell.guid
        kind = str(op.get("kind") or "").strip().lower()
        if kind not in ("zone", "system"):
            raise DataspatiumError("kind must be zone or system")
        name = str(op.get("name") or "").strip()[:200]
        if not name:
            raise DataspatiumError("name is required: the zone's or system's name, such as Lgh 1101 or VS1")
        predefined = str(op.get("predefined_type") or "").strip().upper() or None
        long_name = str(op.get("long_name") or "").strip()[:200] or None
        elements = self.elements(op)
        family = (lambda g: g.is_a("IfcZone")) if kind == "zone" else (lambda g: not g.is_a("IfcZone") and not g.is_a("IfcStructuralAnalysisModel"))
        group = next((g for g in self.m.by_type("IfcZone" if kind == "zone" else "IfcSystem") if family(g) and _ifc_text(g.Name) == name), None)
        rel = next((r for r in (group.IsGroupedBy if group is not None else ()) or ()), None)
        if op.get("remove"):
            if group is None:
                raise DataspatiumError("the model has no %s named %r" % (kind, name))
            gone = {e.id() for e in elements}
            left = [o for o in (rel.RelatedObjects if rel is not None else ()) if o.id() not in gone]
            for e in elements:
                self.touch(e)
            if left:
                rel.RelatedObjects = left
                self.serve(group, left)
                self.touch(group)
                return
            for r in list(getattr(group, "ServicesBuildings", None) or ()) + ([rel] if rel is not None else []):
                self.m.remove(r)
            self.deleted.append(self.record(group))
            self.m.remove(group)
            return
        cls = self.group_class(kind, predefined)
        if group is not None and predefined is not None and not group.is_a(cls):
            raise DataspatiumError("the model's %s %r is an %s, which cannot take %s; give the new one another name" % (kind, name, group.is_a(), predefined))
        self.group_members(group.is_a() if group is not None else cls, predefined or getattr(group, "PredefinedType", None), group, elements)
        if group is None:
            group = self.root(cls, name)
            self.register(group, ref=False)
        else:
            self.touch(group)
        if predefined is not None:
            if self.m.schema == "IFC2X3" and kind == "system":
                group.ObjectType = predefined
                self.notes.append("IFC2X3 has no IfcDistributionSystem or IfcBuildingSystem: the system %r is an IfcSystem whose ObjectType says %s" % (name, predefined))
            else:
                self.predefined(group, predefined)
        if long_name is not None:
            if any(a.name() == "LongName" for a in self.check_class(group.is_a()).all_attributes()):
                group.LongName = long_name
            else:
                self.notes.append("%s has no LongName in %s, so the long name of %r is left out" % (group.is_a(), self.schema_def().name(), name))
        on = {o.id() for o in (rel.RelatedObjects if rel is not None else ())}
        new = [e for e in elements if e.id() not in on]
        if new:
            if rel is not None:
                rel.RelatedObjects = list(rel.RelatedObjects) + new
            else:
                rel = self.m.create_entity("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=new, RelatingGroup=group)
                self.register(rel, ref=False)
        if kind == "system":
            self.serve(group, list(rel.RelatedObjects))
        for e in elements:
            self.touch(e)

    def serve(self, group, members):
        """A system's IfcRelServicesBuildings made to name the buildings its members stand in (none: the relation goes); a zone
        serves nothing."""
        import ifcopenshell.guid
        if group.is_a("IfcZone"):
            return
        buildings = self.buildings_of(members)
        rels = list(getattr(group, "ServicesBuildings", None) or ())
        if not buildings:
            for r in rels:
                self.m.remove(r)
            return
        if rels:
            rels[0].RelatedBuildings = buildings
            for r in rels[1:]:
                self.m.remove(r)
        else:
            rel = self.m.create_entity("IfcRelServicesBuildings", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingSystem=group, RelatedBuildings=buildings)
            self.register(rel, ref=False)

    def op_set_approval(self, op):
        """An approval (1.21.0): an IfcApproval, such as the release of a control area for construction, related to the objects it
        approves (elements, spaces, zones, storeys) by an IfcRelAssociatesApproval. The approval is found by its identifier, or
        without one by its name, and changed in place: a second call adds objects and changes the status, level, description or
        date given. IFC2X3 needs an identifier and a date (ApprovalDateTime, an IfcCalendarDate); the identifier is then the name
        when none is given. With remove true the objects given leave it, and an approval that approves nothing goes with its
        relations. No person is written: who approved is the server's journal and signature (ADR 0039 at Dataregium)."""
        import ifcopenshell.guid
        text = lambda key, n=200: str(op.get(key) or "").strip()[:n] or None  # noqa: E731
        name = text("name")
        if not name:
            raise DataspatiumError("name is required: the approval's name, such as Release of control area B2")
        identifier = text("identifier")
        status, level, description = text("status"), text("level"), text("description")
        date = text("date", 10)
        if date is not None and not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise DataspatiumError("date must be YYYY-MM-DD, or null")
        objects = self.elements(op)
        for e in objects:
            if not e.is_a("IfcObjectDefinition"):
                raise DataspatiumError("#%d is an %s, not an object an approval can name" % (e.id(), e.is_a()))
        x2 = self.m.schema == "IFC2X3"
        key = identifier if identifier is not None else name
        found = [a for a in self.m.by_type("IfcApproval")
                 if (_ifc_text(a.Identifier) == key if identifier is not None else _ifc_text(a.Name) == name)]
        approval = found[0] if found else None
        rels = list(getattr(approval, "ApprovedObjects", None) or ()) if approval is not None else []
        if op.get("remove"):
            if approval is None:
                raise DataspatiumError("the model has no approval %s %r" % ("with identifier" if identifier is not None else "named", key))
            gone = {e.id() for e in objects}
            for r in rels:
                left = [o for o in r.RelatedObjects if o.id() not in gone]
                if left:
                    r.RelatedObjects = left
                else:
                    self.m.remove(r)
            for e in objects:
                self.touch(e)
            if any(getattr(approval, "ApprovedObjects", None) or ()):
                self.touch(approval)
                return
            self.deleted.append(self.record(approval))
            old = getattr(approval, "ApprovalDateTime", None) if x2 else None
            self.m.remove(approval)
            self.drop_date(old)
            return
        if approval is None:
            if x2:
                if date is None:
                    raise DataspatiumError("IFC2X3 needs the approval's date (ApprovalDateTime): give date as YYYY-MM-DD")
                approval = self.m.create_entity("IfcApproval", Name=name, Identifier=identifier or name, Description=description,
                                                ApprovalStatus=status, ApprovalLevel=level, ApprovalDateTime=self.calendar_date(date))
            else:
                approval = self.m.create_entity("IfcApproval", Name=name, Identifier=identifier, Description=description, Status=status,
                                                Level=level, TimeOfApproval=(date + "T00:00:00") if date else None)
            self.register(approval, ref=False)
        else:
            self.touch(approval)
            approval.Name = name
            if description is not None:
                approval.Description = description
            if status is not None:
                setattr(approval, "ApprovalStatus" if x2 else "Status", status)
            if level is not None:
                setattr(approval, "ApprovalLevel" if x2 else "Level", level)
            if date is not None:
                if x2:
                    old = approval.ApprovalDateTime
                    approval.ApprovalDateTime = self.calendar_date(date)
                    self.drop_date(old)
                else:
                    approval.TimeOfApproval = date + "T00:00:00"
        on = {o.id() for r in rels for o in r.RelatedObjects}
        new = [e for e in objects if e.id() not in on]
        if new:
            if rels:
                rels[0].RelatedObjects = list(rels[0].RelatedObjects) + new
            else:
                rel = self.m.create_entity("IfcRelAssociatesApproval", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner,
                                           Name=name, RelatedObjects=new, RelatingApproval=approval)
                self.register(rel, ref=False)
        for e in objects:
            self.touch(e)

    # -- renovation: an element's status and the phases of the work (1.39.0, catalogue 1.35.0)
    ELEMENT_STATUSES = ("NEW", "EXISTING", "DEMOLISH", "TEMPORARY", "OTHER", "NOTKNOWN", "UNSET")  # PEnum_ElementStatus, IFC4 and later
    TASK_TYPES = ("ADJUSTMENT", "ATTENDANCE", "CALIBRATION", "CONSTRUCTION", "DEMOLITION", "DISMANTLE", "DISPOSAL", "EMERGENCY", "INSPECTION",
                  "INSTALLATION", "LOGISTIC", "MAINTENANCE", "MOVE", "OPERATION", "REMOVAL", "RENOVATION", "SAFETY", "SHUTDOWN", "STARTUP",
                  "TESTING", "TROUBLESHOOTING", "NOTDEFINED")  # IfcTaskTypeEnum of IFC 4.3 without USERDEFINED; IFC4 lacks ADJUSTMENT and eight more
    PHASE_SCHEDULE = "Phases"  # the work schedule create_phase makes when the model has none and none is named

    def status_set(self, e):
        """The name of the property set that holds an element's Status in the file's schema, or None: from the element's class up
        through its superclasses (IfcWallStandardCase, IfcWall, IfcBuildingElement ...), the first Pset_<Class>Common, else
        Pset_<Class>TypeCommon (where IFC keeps it for distribution elements and furniture), whose template has Status and applies
        to the element's class, as Dataspatium's report of the model looks for it. Spaces, storeys and annotations have none."""
        cache = self.__dict__.setdefault("_status_sets", {})
        if e.is_a() in cache:
            return cache[e.is_a()]
        templates = _cs_pset_templates(getattr(self.m, "schema_identifier", None) or self.m.schema)
        decl, found = _ifc_declaration(self.schema_def(), e.is_a()), None
        while decl is not None and found is None:
            for name in ("Pset_%sCommon" % decl.name()[3:], "Pset_%sTypeCommon" % decl.name()[3:]):
                t = templates.get(name.lower())
                applies = [c.split("/")[0].strip() for c in str(getattr(t, "ApplicableEntity", None) or "").split(",")]
                if t is not None and any(str(p.Name) == "Status" for p in t.HasPropertyTemplates or ()) and any(c and e.is_a(c) for c in applies):
                    found = str(t.Name)
                    break
            decl = decl.supertype()
        cache[e.is_a()] = found
        return found

    def status_of(self, e):
        """An element's Status as IFC states it (its own common set, else its type's), or None."""
        import ifcopenshell.util.element as el
        name = self.status_set(e) if e.is_a("IfcProduct") else None
        if name is None:
            return None
        value = self.plain((el.get_psets(e, psets_only=True).get(name) or {}).get("Status"))
        return str(value) if value is not None else None

    def op_set_status(self, op):
        """The status of elements (1.39.0): NEW, EXISTING, DEMOLISH, TEMPORARY, OTHER, NOTKNOWN or UNSET (PEnum_ElementStatus) in the
        Status of each element's own common set, whichever its class has (status_set), so that walls, doors, windows, slabs,
        stairs and proxies are marked in one step. An element whose class has no set with Status (a space, a storey) or a type
        (a type stands for elements of every status) is refused, and so is IFC2X3, whose common sets have none. Like set_properties
        it writes the element's own set, never its type's, and what it writes stays over a create step's status."""
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("IFC2X3's common property sets have no Status (it came with IFC4), so upgrade the model to IFC4 or IFC 4.3 first")
        status = str(op.get("status") or "").strip().upper()
        if status not in self.ELEMENT_STATUSES:
            raise DataspatiumError("status must be one of %s (IFC's PEnum_ElementStatus)" % ", ".join(self.ELEMENT_STATUSES))
        elements = self.elements(op)
        types = [e for e in elements if e.is_a("IfcTypeObject")]
        if types:
            raise DataspatiumError("%s is a type: a status is an element's own, since a type stands for elements of every status; give its elements"
                                   % ", ".join("#%d %s" % (t.id(), t.is_a()) for t in types[:5]))
        without = [e for e in elements if self.status_set(e) is None]
        if without:
            raise DataspatiumError("%s %s no property set with Status in %s (Pset_<Class>Common or Pset_<Class>TypeCommon); a status goes on "
                                   "building elements, distribution elements, furniture and proxies, not on spaces, the spatial structure or annotations"
                                   % (", ".join("#%d %s" % (e.id(), e.is_a()) for e in without[:5]) + (" and %d more" % (len(without) - 5) if len(without) > 5 else ""),
                                      "has" if len(without) == 1 else "have", self.m.schema))
        for e in elements:
            template, name = self.property_template(self.status_set(e))
            self.put_properties(e, template, name, self.checked_properties(template, name, {"Status": status}))
            self.written.add((e.id(), name, "Status"))
            self.marks["Status"].pop(e.id(), None)  # it stays over the create step's (write_marked), as set_properties' does
            self.touch(e)

    def phase_schema(self):
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("phases are written as IFC4 and later write them (IfcTask's PredefinedType and IfcTaskTime, the schedule "
                                   "declared by an IfcRelDeclares); IFC2X3 has none of them, so upgrade the model to IFC4 or IFC 4.3 first")

    @staticmethod
    def phase_date(value):
        """A date YYYY-MM-DD checked, or None for null."""
        import datetime
        if value is None:
            return None
        try:
            return datetime.date.fromisoformat(value).isoformat() if isinstance(value, str) and len(value.strip()) == 10 else None
        except ValueError:
            return None

    def phase_dates(self, op):
        """create_phase's start and finish as (date, date), each YYYY-MM-DD or None; the finish not before the start."""
        out = []
        for key in ("start", "finish"):
            day = self.phase_date(op.get(key))
            if op.get(key) is not None and day is None:
                raise DataspatiumError("%s must be a date YYYY-MM-DD, such as 2027-03-01, or null" % key)
            out.append(day)
        if out[0] and out[1] and out[1] < out[0]:
            raise DataspatiumError("finish %s is before start %s" % (out[1], out[0]))
        return tuple(out)

    def phase_now(self):
        """The time a schedule is made (its CreationDate, IfcDateTime): the change set's history time when it has one, else now (UTC)."""
        import time
        when = self.history["time"] if self.history and self.history.get("time") is not None else time.time()
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(int(when)))

    def schedules(self):
        return list(self.m.by_type("IfcWorkSchedule"))

    def schedule_named(self, given, make):
        """create_phase's schedule: the IfcWorkSchedule of the name (null: the model's one schedule, or with none PHASE_SCHEDULE),
        made with make when the model has none of the name: PredefinedType PLANNED, declared to the IfcProject by an IfcRelDeclares
        as IFC4 and later declare a work schedule, and its StartTime its phases' first start (phase_span)."""
        import ifcopenshell.api.project
        schedules = self.schedules()
        name = str(given or "").strip()[:self.IFC_TEXT]
        if not name:
            if len(schedules) == 1:
                return schedules[0]
            if len(schedules) > 1:
                raise DataspatiumError("the model has %d work schedules (%s): name one in schedule" % (len(schedules), ", ".join(repr(_ifc_text(s.Name)) for s in schedules)))
            name = self.PHASE_SCHEDULE
        for exact in (True, False):
            found = [s for s in schedules if (_ifc_text(s.Name) or "") == name or (not exact and (_ifc_text(s.Name) or "").lower() == name.lower())]
            if found:
                return found[0]
        if not make:
            raise DataspatiumError("no work schedule named %r; the schedules are %s" % (name, ", ".join(repr(_ifc_text(s.Name)) for s in schedules) or "none"))
        now = self.phase_now()
        s = self.root("IfcWorkSchedule", name)
        s.CreationDate, s.StartTime, s.PredefinedType = now, now, "PLANNED"
        projects = self.m.by_type("IfcProject")
        if projects:
            ifcopenshell.api.project.assign_declaration(self.m, definitions=[s], relating_context=projects[0])
        self.register(s, ref=False)
        return s

    @staticmethod
    def phase_tasks(schedule):
        """The root tasks a schedule controls (IfcRelAssignsToControl), in order."""
        return [o for r in (getattr(schedule, "Controls", None) or ()) if r.is_a("IfcRelAssignsToControl") for o in r.RelatedObjects if o.is_a("IfcTask")]

    def schedule_of(self, task):
        """The IfcWorkSchedule that controls a task, or the one that controls the task it is nested in; None for none."""
        seen = set()
        while task is not None and task.id() not in seen:
            seen.add(task.id())
            for r in getattr(task, "HasAssignments", None) or ():
                if r.is_a("IfcRelAssignsToControl") and r.RelatingControl.is_a("IfcWorkControl"):
                    return r.RelatingControl
            task = next((r.RelatingObject for r in (getattr(task, "Nests", None) or ()) if r.is_a("IfcRelNests")), None)
        return None

    def phase_span(self, schedule):
        """A schedule's StartTime and FinishTime made to span its tasks' scheduled dates, where they have them."""
        starts, finishes = [], []
        for t in self.phase_tasks(schedule):
            tt = getattr(t, "TaskTime", None)
            if tt is not None and tt.ScheduleStart:
                starts.append(str(tt.ScheduleStart))
            if tt is not None and tt.ScheduleFinish:
                finishes.append(str(tt.ScheduleFinish))
        if starts:
            schedule.StartTime = min(starts)
        schedule.FinishTime = max(finishes) if finishes else schedule.FinishTime

    def phase_of(self, given, key="phase"):
        """A phase, an IfcTask, by its GlobalId, STEP id or ref, or by its name (the model's only task of that name)."""
        if given is None or (isinstance(given, str) and not given.strip()):
            raise DataspatiumError("%s is required: the phase's GlobalId, id, ref or name" % key)
        text = str(given).strip()
        if isinstance(given, int) or text in self.refs or text.isdigit() or (len(text) == 22 and self.GUID_CHARS.issuperset(text)):
            e = self.entity(given)
            if not e.is_a("IfcTask"):
                raise DataspatiumError("%s names %s #%d, not a phase (an IfcTask)" % (key, e.is_a(), e.id()))
            return e
        tasks = self.m.by_type("IfcTask")
        for exact in (True, False):
            found = [t for t in tasks if (_ifc_text(t.Name) or "") == text or (not exact and (_ifc_text(t.Name) or "").lower() == text.lower())]
            if len(found) > 1:
                raise DataspatiumError("%d phases are named %r; name the one meant by its GlobalId (%s)" % (len(found), text, ", ".join(t.GlobalId for t in found)))
            if found:
                return found[0]
        raise DataspatiumError("no phase named %r; the phases are %s" % (text, ", ".join(repr(_ifc_text(t.Name)) for t in tasks) or "none"))

    def op_create_phase(self, op):
        """A phase of the work (1.39.0), such as the demolition before a rebuilding, as IFC4 and later hold one: an IfcTask of the
        name, its Identification and its PredefinedType (IfcTaskTypeEnum: CONSTRUCTION, DEMOLITION, DISMANTLE, RENOVATION ...;
        not USERDEFINED), not a milestone, with an IfcTaskTime of its scheduled start and finish (days, ELAPSEDTIME, its
        ScheduleDuration the days from start to finish), assigned to an IfcWorkSchedule by an IfcRelAssignsToControl as a root task
        of it (schedule_named), and following another phase by an IfcRelSequence FINISH_START (sequence_after). The step's ref is
        the task. A schedule takes one phase of a name. IFC2X3 is refused (phase_schema)."""
        import ifcopenshell.guid
        self.phase_schema()
        name = str(op.get("name") or "").strip()
        if not name or len(name) > self.IFC_TEXT:
            raise DataspatiumError("name is the phase's name, such as Demolition, 1 to %d characters" % self.IFC_TEXT)
        identification = str(op.get("identification") or "").strip() or None
        description = str(op.get("description") or "").strip() or None
        for key, value in (("identification", identification), ("description", description)):
            if value is not None and len(value) > self.IFC_TEXT:
                raise DataspatiumError("%s is at most %d characters" % (key, self.IFC_TEXT))
        kind = str(op.get("predefined_type") or "").strip().upper()
        if kind not in self.TASK_TYPES:
            raise DataspatiumError("predefined_type must be one of %s (IFC's IfcTaskTypeEnum)" % ", ".join(self.TASK_TYPES))
        start, finish = self.phase_dates(op)
        after = self.phase_of(op.get("sequence_after"), "sequence_after") if op.get("sequence_after") is not None else None
        schedule = self.schedule_named(op.get("schedule"), make=True)
        if any((_ifc_text(t.Name) or "").lower() == name.lower() for t in self.phase_tasks(schedule)):
            raise DataspatiumError("the schedule %r has a phase named %r already; give its elements to it with assign_phase" % (_ifc_text(schedule.Name), name))
        task = self.root("IfcTask", name)
        task.Identification, task.Description, task.IsMilestone = identification, description, False
        self.predefined(task, kind)  # checked against the file's schema: IFC4 lacks ADJUSTMENT, CALIBRATION and the others IFC 4.3 added
        if start or finish:
            import datetime
            days = (datetime.date.fromisoformat(finish) - datetime.date.fromisoformat(start)).days + 1 if start and finish else None
            task.TaskTime = self.m.create_entity("IfcTaskTime", DurationType="ELAPSEDTIME", ScheduleDuration="P%dD" % days if days else None,
                                                 ScheduleStart=start + "T00:00:00" if start else None, ScheduleFinish=finish + "T23:59:59" if finish else None)
        rel = next((r for r in (schedule.Controls or ()) if r.is_a("IfcRelAssignsToControl")), None)
        if rel is not None:
            rel.RelatedObjects = list(rel.RelatedObjects) + [task]
        else:
            rel = self.m.create_entity("IfcRelAssignsToControl", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[task], RelatingControl=schedule)
        if after is not None:
            self.m.create_entity("IfcRelSequence", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingProcess=after, RelatedProcess=task, SequenceType="FINISH_START")
            was = getattr(after.TaskTime, "ScheduleFinish", None) if after.TaskTime is not None else None
            if was and start and str(was)[:10] >= start:
                self.note_once("phase %r starts %s, before %r finishes (%s), which it follows" % (name, start, _ifc_text(after.Name), str(was)[:10]))
        self.phase_span(schedule)
        if schedule.id() not in {c["id"] for c in self.created}:
            self.touch(schedule)
        self.register(task)

    def op_assign_phase(self, op):
        """Elements given to a phase (1.39.0): an IfcRelAssignsToProcess from the phase's IfcTask to the products it operates on,
        those it builds or takes down, one for each task, as IFC relates the objects a process operates on (IfcProcess.OperatesOn).
        An element may be in more than one phase, such as one built in one and taken down in another. With remove true the
        elements leave the phase, and a relationship left without elements goes. Spaces and other products may be given; types,
        processes and controls not."""
        import ifcopenshell.guid
        self.phase_schema()
        task = self.phase_of(op.get("phase"))
        elements = self.elements(op)
        wrong = [e for e in elements if not e.is_a("IfcProduct") or e.is_a("IfcAnnotation")]
        if wrong:
            raise DataspatiumError("%s is not a product a phase can build or take down (an element, a space); give elements"
                                   % ", ".join("#%d %s" % (e.id(), e.is_a()) for e in wrong[:5]))
        rels = [r for r in (getattr(task, "OperatesOn", None) or ()) if r.is_a("IfcRelAssignsToProcess")]
        held = {o.id() for r in rels for o in r.RelatedObjects}
        if op.get("remove") is True:
            gone = {e.id() for e in elements}
            outside = [e for e in elements if e.id() not in held]
            if outside:
                self.note_once("%s %s not in phase %r" % (", ".join("#%d" % e.id() for e in outside[:5]), "is" if len(outside) == 1 else "are", _ifc_text(task.Name)))
            for r in rels:
                left = [o for o in r.RelatedObjects if o.id() not in gone]
                if left:
                    r.RelatedObjects = left
                else:
                    self.remove_relation(r)
        else:
            new = [e for e in dict.fromkeys(elements) if e.id() not in held]
            if new and rels:
                rels[0].RelatedObjects = list(rels[0].RelatedObjects) + new
            elif new:
                self.m.create_entity("IfcRelAssignsToProcess", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=new, RelatingProcess=task)
        for e in elements:
            self.touch(e)
        self.touch(task)

    def detach(self, x):
        """Every relationship of x removed or x taken out of it: one that names x alone, or as its single side, goes (a property set
        it held that nothing else has goes with it); from a list x is taken out, and a list left empty takes its relationship."""
        for rel in list(self.m.get_inverse(x)):
            if not rel.is_a("IfcRelationship"):
                continue
            info = rel.get_info(include_identifier=False, recursive=False)
            lists = [k for k, v in info.items() if isinstance(v, tuple) and x in v]
            if lists and not any(v == x for v in info.values()):
                for k in lists:
                    setattr(rel, k, [o for o in getattr(rel, k) if o != x])
                if all(getattr(rel, k) for k in lists):
                    continue
            held = rel.RelatingPropertyDefinition if rel.is_a("IfcRelDefinesByProperties") else None
            self.remove_relation(rel)
            for p in (held if isinstance(held, (list, tuple)) else [held] if held is not None else []):
                if not self.pset_used(p):
                    self.drop_pset(p)

    def op_remove_phase(self, op):
        """A phase removed (1.39.0) with its task time, its sequences, its place in its schedule and its assignment of elements, and
        the tasks nested in it (IfcRelNests), as another program may have made; the elements stay, with their status. A schedule left
        without tasks goes too, when nothing but its declaration refers to it."""
        self.phase_schema()
        if op.get("confirm") is not True:
            raise DataspatiumError("confirm must be true: remove a phase only when the person asked for it")
        task = self.phase_of(op.get("id"), "id")
        schedule = self.schedule_of(task)
        going, todo = [], [task]
        while todo:
            t = todo.pop()
            going.append(t)
            todo += [o for r in (getattr(t, "IsNestedBy", None) or ()) for o in r.RelatedObjects if o.is_a("IfcTask") and o not in going]
        for t in going:
            for e in [o for r in (getattr(t, "OperatesOn", None) or ()) for o in r.RelatedObjects]:
                self.touch(e)
            time_ = getattr(t, "TaskTime", None)
            history = t.OwnerHistory
            self.detach(t)
            self.deleted.append(self.record(t))
            self.changed.pop(t.id(), None)
            self.m.remove(t)
            self.drop_history(history)
            if time_ is not None and not self.m.get_total_inverses(time_):
                self.m.remove(time_)
        if schedule is not None and not self.phase_tasks(schedule) and all(r.is_a("IfcRelDeclares") or (r.is_a("IfcRelAssignsToControl") and not r.RelatedObjects)
                                                                            for r in self.m.get_inverse(schedule)):
            history = schedule.OwnerHistory
            self.detach(schedule)
            self.deleted.append(self.record(schedule))
            self.changed.pop(schedule.id(), None)
            self.m.remove(schedule)
            self.drop_history(history)
        elif schedule is not None:
            self.phase_span(schedule)
            self.touch(schedule)

    def phase_facts(self):
        """The phases and statuses of the model (1.39.0), so that a program can draw what a phase builds, keeps or takes down:
        {schedules: [{id, name, identification, predefined_type, start, finish, phases}], phases: [{id, name, identification,
        predefined_type, schedule, parent, start, finish, after, elements}], elements: {GlobalId: {status, phases}}}. The ids are
        GlobalIds; a phase's after the phases it follows (IfcRelSequence), its parent the task it is nested in, its elements the
        products it operates on (IfcRelAssignsToProcess) and those assigned to it as its outputs by an IfcRelAssignsToProduct, as
        Bonsai writes them; the dates YYYY-MM-DD. elements holds every element with a status (status_of: NEW, EXISTING, DEMOLISH ...)
        or a phase, its phases in the model's order; one without either is not listed. Any program's tasks are read, in IFC2X3 too."""
        tasks = list(self.m.by_type("IfcTask"))
        day = lambda v: str(v)[:10] if v else None  # noqa: E731
        phases, elements = [], {}
        for t in tasks:
            tt = getattr(t, "TaskTime", None)
            schedule = self.schedule_of(t)
            parent = next((r.RelatingObject for r in (getattr(t, "Nests", None) or ()) if r.is_a("IfcRelNests")), None)
            on = [o for r in (getattr(t, "OperatesOn", None) or ()) if r.is_a("IfcRelAssignsToProcess") for o in r.RelatedObjects if o.is_a("IfcProduct")]
            on += [r.RelatingProduct for r in (getattr(t, "HasAssignments", None) or ()) if r.is_a("IfcRelAssignsToProduct") and r.RelatingProduct.is_a("IfcProduct")]
            on = list(dict.fromkeys(on))
            phases.append({"id": t.GlobalId, "name": _ifc_text(t.Name), "identification": _ifc_text(getattr(t, "Identification", None) or getattr(t, "TaskId", None)),
                           "predefined_type": getattr(t, "PredefinedType", None), "schedule": schedule.GlobalId if schedule is not None else None,
                           "parent": parent.GlobalId if parent is not None else None,
                           "start": day(getattr(tt, "ScheduleStart", None)) if tt is not None else None,
                           "finish": day(getattr(tt, "ScheduleFinish", None)) if tt is not None else None,
                           "after": [r.RelatingProcess.GlobalId for r in (getattr(t, "IsSuccessorFrom", None) or ())],
                           "elements": [o.GlobalId for o in on]})
            for o in on:
                elements.setdefault(o.GlobalId, {"status": None, "phases": [], "_e": o})["phases"].append(t.GlobalId)
        if self.m.schema != "IFC2X3":
            for e in self.m.by_type("IfcElement"):
                status = self.status_of(e)
                if status is not None:
                    elements.setdefault(e.GlobalId, {"status": None, "phases": [], "_e": e})["status"] = status
        for rec in elements.values():
            e = rec.pop("_e")
            if rec["status"] is None and self.m.schema != "IFC2X3":
                rec["status"] = self.status_of(e)
        schedules = [{"id": s.GlobalId, "name": _ifc_text(s.Name), "identification": _ifc_text(getattr(s, "Identification", None) or getattr(s, "Identifier", None)),
                      "predefined_type": getattr(s, "PredefinedType", None), "start": day(s.StartTime) if isinstance(s.StartTime, str) else None,
                      "finish": day(s.FinishTime) if isinstance(s.FinishTime, str) else None, "phases": [t.GlobalId for t in self.phase_tasks(s)]}
                     for s in self.schedules()]
        return {"schedules": schedules, "phases": phases, "elements": elements}

    REFERENCE_DESIGNATION = re.compile(r"^(?:[=+%#-][A-Za-z0-9.]+)+(?::[A-Za-z0-9.]+)?$")

    def op_set_reference_designation(self, op):
        """Reference designations (1.25.0): each item's designation after IEC 81346 in the Tag of the element or type it names (Praxi:
        IfcElement.Tag, and IfcTypeProduct.Tag for a type), or the Tag cleared with null. Spaces inside a designation are taken out;
        its form is checked (REFERENCE_DESIGNATION), not its classes, which depend on the table the project uses. An object without
        a Tag (a space, a zone, a system, a storey) is refused: its designation belongs in a property (set_properties)."""
        items = op.get("designations")
        if not isinstance(items, (list, tuple)) or not items:
            raise DataspatiumError("designations must be a list of {id, designation}")
        if len(items) > self.MAX_IDS:
            raise DataspatiumError("at most %d designations in one step" % self.MAX_IDS)
        planned = []
        for item in items:
            if not isinstance(item, dict) or "id" not in item:
                raise DataspatiumError("each designation is {id, designation}")
            e = self.entity(item.get("id"))
            if not hasattr(e, "Tag") or not (e.is_a("IfcElement") or e.is_a("IfcTypeProduct")):
                raise DataspatiumError("#%d is an %s, which has no Tag for a reference designation; give it a property with set_properties" % (e.id(), e.is_a()))
            value = item.get("designation")
            if value is not None:
                value = re.sub(r"\s+", "", str(value))[:200]
                if not self.REFERENCE_DESIGNATION.match(value):
                    raise DataspatiumError("%r is not a reference designation: aspects that begin with =, -, +, %% or #, such as =VS01-RB001 or +B1=A1-QQA1" % value)
            planned.append((e, value or None))
        mine = {e.id() for e, _ in planned}
        given = {}
        for e, value in planned:
            if value is not None:
                given.setdefault(value, []).append(e)
        for value, own in given.items():
            others = [x for x in self.m.by_type("IfcElement") + self.m.by_type("IfcTypeProduct") if x.id() not in mine and _ifc_text(getattr(x, "Tag", None)) == value]
            if len(own) > 1 or others:
                self.notes.append("the reference designation %s is given to more than one object (%s); a designation names one object" % (value, ", ".join(self.element_label(x) for x in (own + others)[:5])))
        for e, value in planned:
            e.Tag = value
            self.touch(e)

    def calendar_date(self, date):
        """IFC2X3's IfcCalendarDate of a YYYY-MM-DD date."""
        y, mo, d = (int(v) for v in date.split("-"))
        return self.m.create_entity("IfcCalendarDate", DayComponent=d, MonthComponent=mo, YearComponent=y)

    def drop_date(self, old):
        """An IFC2X3 date that nothing names any more removed."""
        if old is not None and old.is_a("IfcCalendarDate") and self.m.get_total_inverses(old) == 0:
            self.m.remove(old)

    def op_set_responsible_party(self, op):
        """The organisation that answers for the model, its role, designation and contact (see the class's documentation): one
        responsible party per model. The project's assignment to an actor of the same organisation, else of the same role, else
        its only one, is changed in place, so that the actor and the assignment keep their GlobalIds; otherwise a new actor is
        assigned. An organisation is never renamed, since owner histories and applications share it: another name gets an
        organisation of its own, and what the old party left unused goes."""
        import ifcopenshell.guid
        text = lambda key: str(op.get(key) or "").strip()[:255] or None  # noqa: E731
        name = text("organization")
        if not name:
            raise DataspatiumError("organization is required: the name of the company or authority that answers for the model")
        role = str(op.get("role") or "").strip().upper() or None
        user_role = text("user_role")
        if role is not None:
            items = _ifc_enum_items(self.check_class("IfcActorRole"), "Role") or ()
            if role == "COMMISSIONINGENGINEER" and role not in items and "COMISSIONINGENGINEER" in items:
                role = "COMISSIONINGENGINEER"  # IFC2X3's spelling
            if role not in items:
                raise DataspatiumError("role must be one of %s, or null" % ", ".join(items))
        if role == "USERDEFINED" and not user_role:
            raise DataspatiumError("role USERDEFINED needs user_role, the name of the role")
        if user_role and role != "USERDEFINED":
            raise DataspatiumError("user_role goes with role USERDEFINED")
        projects = self.m.by_type("IfcProject")
        if not projects:
            raise DataspatiumError("the model has no IfcProject to assign its responsible party to")
        project = projects[0]
        rel = self.party_assignment(project, name, role)
        actor = rel.RelatingActor if rel is not None else None
        before = actor.TheActor if actor is not None else None
        old_org = org = self.party_of(before)
        if org is None or str(org.Name or "").strip().lower() != name.lower():
            org = self.m.create_entity("IfcOrganization", Name=name)
        old_role = rel.ActingRole if rel is not None else None
        acting = None
        if role is not None:
            same = old_role is not None and old_role.Role == role and (old_role.UserDefinedRole or None) == user_role
            acting = old_role if same else self.m.create_entity("IfcActorRole", Role=role, UserDefinedRole=user_role)
        # The party's role among its organisation's Roles, in place of the one it played before (also on an organisation it left).
        for o in dict.fromkeys(x for x in (old_org, org) if x is not None):
            roles = [r for r in (o.Roles or ()) if r != old_role] + ([acting] if o == org and acting is not None else [])
            o.Roles = tuple(roles) or None
        # The contact person: a name sets it, "" removes it, and null keeps the one the party has at the same organisation.
        person = text("contact_person")
        kept = before is not None and before.is_a("IfcPersonAndOrganization") and before.TheOrganization == org and before.ThePerson is not None
        who = before if kept and op.get("contact_person") is None else org
        if person:
            words = person.split()
            given, family = " ".join(words[:-1]) or None, words[-1]
            if kept and before.ThePerson.FamilyName == family and (before.ThePerson.GivenName or None) == given:
                who = before
            else:
                who = self.m.create_entity("IfcPersonAndOrganization", ThePerson=self.m.create_entity("IfcPerson", FamilyName=family, GivenName=given), TheOrganization=org)
        if actor is None:
            actor = self.m.create_entity("IfcActor", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, Name=text("designation"), Description=text("contact_role"), TheActor=who)
            rel = self.m.create_entity("IfcRelAssignsToActor", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[project], RelatingActor=actor, ActingRole=acting)
            self.register(actor, ref=False)
            self.register(rel, ref=False)
            return
        actor.Name, actor.Description, actor.TheActor = text("designation"), text("contact_role"), who
        rel.ActingRole = acting
        self.touch(actor)
        self.touch(rel)
        self.party_unused([before, old_role] if before is not who else [old_role])

    def party_assignment(self, project, name, role):
        """The project's assignment to an actor (not an occupant) of the organisation named, else of the role, else its only one."""
        rels = [r for r in self.m.get_inverse(project) if r.is_a("IfcRelAssignsToActor") and r.RelatingActor is not None and not r.RelatingActor.is_a("IfcOccupant")]
        named = [r for r in rels if str(getattr(self.party_of(r.RelatingActor.TheActor), "Name", None) or "").strip().lower() == name.lower()]
        playing = [r for r in rels if role is not None and r.ActingRole is not None and r.ActingRole.Role == role]
        return (named or playing or (rels if len(rels) == 1 else [None]))[0]

    @staticmethod
    def party_of(who):
        """The organisation of an actor's TheActor: itself, or a person-and-organisation's; None for a person alone."""
        if who is None:
            return None
        if who.is_a("IfcOrganization"):
            return who
        return getattr(who, "TheOrganization", None) if who.is_a("IfcPersonAndOrganization") else None

    def party_unused(self, entities):
        """What a changed party no longer uses, when nothing else does: its person-and-organisation, person, organisation or role."""
        for e in entities:
            if e is None or self.m.get_total_inverses(e):
                continue
            inner = [e.ThePerson, e.TheOrganization] if e.is_a("IfcPersonAndOrganization") else []
            self.m.remove(e)
            self.party_unused(inner)

    # -- types with material layers, wall joins and base quantities (recommendations 3, 5 and 6 of the native IFC study)
    TYPE_KINDS = {"wall": ("IfcWallType", "NOTDEFINED"), "slab": ("IfcSlabType", "FLOOR"), "roof": ("IfcSlabType", "ROOF"),
                  "covering": ("IfcCoveringType", "NOTDEFINED")}
    MAX_LAYERS = 20
    # IfcMaterial.Category: the categories IfcOpenShell's add_material recommends; IfcMaterialLayer.Category: the keywords of the
    # schema's documentation of the attribute, (IFC4, IFC4X3). IFC2X3 has neither attribute.
    MATERIAL_CATEGORIES = ("concrete", "steel", "aluminium", "block", "brick", "stone", "wood", "glass", "gypsum", "plastic", "earth")
    LAYER_ROLES = {"load_bearing": ("LoadBearing", "LoadBearing"), "insulation": ("Insulation", "Insulation"),
                   "inner_finish": ("Finish", "Inner finish"), "outer_finish": ("Finish", "Outer finish")}

    def op_define_type(self, op):
        """A type with its material layers and a ref, for the type of later create steps: kind wall makes an IfcWallType, slab an
        IfcSlabType and roof an IfcSlabType ROOF for create_roof's roof slabs (the IfcRoof only aggregates them, and IFC2X3 has no
        IfcRoofType), and covering an IfcCoveringType for create_element's coverings (its layers from the outer face in), with an
        IfcMaterialLayerSet named after it; the kinds without layers go to define_element_type. The layers come in metres from a wall's right side to its left,
        seen from its start toward its end, and from a slab's or a roof's top down; a roof type keeps them from the bottom up, the
        order in which its slabs' usage lays them from the underside. A layer's optional category goes to its material
        (IfcMaterial.Category, one of MATERIAL_CATEGORIES; a material the file has already keeps its own and takes one it lacks) and
        its optional role to the layer (IfcMaterialLayer.Category, LAYER_ROLES in the file's schema); IFC2X3 has neither, which the
        notes say. The PredefinedType is predefined_type, by default NOTDEFINED, FLOOR and ROOF, from the class's list in the file's
        schema (_cs_type_values). A type of the same class and name, in any case, in the file is an error that names its GlobalId, to
        give as type instead (a server's copy of the file keeps the GlobalIds, not necessarily the STEP ids)."""
        kind = str(op.get("kind") or "").strip().lower()
        if kind in self.ELEMENT_TYPE_KINDS:
            return self.define_element_type(op, kind)
        if kind not in self.TYPE_KINDS:
            raise DataspatiumError("kind must be wall, slab, roof, covering, column, beam, footing, railing, door, window or curtain_wall")
        ifc_class, default = self.TYPE_KINDS[kind]
        name = str(op.get("name") or "").strip()[:255]
        if not name:
            raise DataspatiumError("the type needs a name")
        layers = op.get("layers")
        if not isinstance(layers, (list, tuple)) or not layers or len(layers) > self.MAX_LAYERS:
            raise DataspatiumError("layers must be a list of 1 to %d {material, thickness}, the thickness in metres" % self.MAX_LAYERS)
        parsed = []
        for i, layer in enumerate(layers):
            material = str(layer.get("material") or "").strip()[:255] if isinstance(layer, dict) else ""
            if not material:
                raise DataspatiumError("layer %d needs a material" % (i + 1))
            category = str(layer.get("category") or "").strip().lower() or None
            role = str(layer.get("role") or "").strip().lower().replace(" ", "_").replace("-", "_") or None
            if category is not None and category not in self.MATERIAL_CATEGORIES:
                raise DataspatiumError("layer %d: category must be one of %s, or null" % (i + 1, ", ".join(self.MATERIAL_CATEGORIES)))
            if role is not None and role not in self.LAYER_ROLES:
                raise DataspatiumError("layer %d: role must be one of %s, or null" % (i + 1, ", ".join(self.LAYER_ROLES)))
            try:
                parsed.append((material, _cs_num(layer, "thickness", positive=True), category, role))
            except DataspatiumError as exc:
                raise DataspatiumError("layer %d: %s" % (i + 1, exc))
        if sum(p[1] for p in parsed) > self.MAX_LAYERS_THICKNESS:
            raise DataspatiumError("the layers add up to more than %g m" % self.MAX_LAYERS_THICKNESS)
        twin = next((t for t in self.m.by_type(ifc_class) if str(t.Name or "").strip().lower() == name.lower()), None)
        if twin is not None:
            raise DataspatiumError("the model has an %s of the same name already (GlobalId %s, id %d); give its GlobalId as type, or choose another name"
                                   % (ifc_class, twin.GlobalId, twin.id()))
        value = str(op.get("predefined_type") or "").strip().upper() or default
        allowed = _cs_type_values(self.m, ifc_class, kind)
        if value not in allowed:
            raise DataspatiumError("%s is not a PredefinedType of a %s type in %s; it takes %s" % (value, kind, self.m.schema, ", ".join(allowed)))
        old = self.m.schema == "IFC2X3"
        if old and any(c or r for _, _, c, r in parsed):
            self.notes.append("type %s: IFC2X3 has no material categories or layer roles, so they were left out" % name)
        made = []
        for material, thick, category, role in parsed:
            layer = self.m.create_entity("IfcMaterialLayer", Material=self.named_material(material, None if old else category), LayerThickness=round(self.u(thick), 9))
            if role is not None and not old:
                layer.Category = self.LAYER_ROLES[role][0 if self.m.schema == "IFC4" else 1]
            made.append(layer)
        t = self.root(ifc_class, name)
        t.PredefinedType = value
        self.associate(t, self.m.create_entity("IfcMaterialLayerSet", MaterialLayers=made[::-1] if kind == "roof" else made, LayerSetName=name))
        self.register(t)

    def named_material(self, name, category=None):
        """The file's IfcMaterial of that name, made when there is none; a category (IFC4 and later) goes to a material without one,
        and one the material has already must match it."""
        import ifcopenshell.api.material
        found = next((x for x in self.m.by_type("IfcMaterial") if str(x.Name or "") == name), None)
        if found is None:
            return ifcopenshell.api.material.add_material(self.m, name=name, category=category)
        own = str(getattr(found, "Category", None) or "").strip()
        if category and own and own.lower() != category:
            raise DataspatiumError("the model's material %r has the category %r, not %r; give that category or null" % (name, own, category))
        if category and not own:
            found.Category = category
        return found

    def associate(self, product, material):
        """An IfcRelAssociatesMaterial of one product with a material, a layer set or a layer set usage."""
        import ifcopenshell.guid
        return self.m.create_entity("IfcRelAssociatesMaterial", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner,
                                    RelatedObjects=[product], RelatingMaterial=material)

    @staticmethod
    def type_layers(t):
        """A type's IfcMaterialLayerSet: its own, else the one its occurrences' layer set usage names; None without one."""
        for rel in getattr(t, "HasAssociations", None) or ():
            if rel.is_a("IfcRelAssociatesMaterial") and rel.RelatingMaterial.is_a("IfcMaterialLayerSet"):
                return rel.RelatingMaterial
            if rel.is_a("IfcRelAssociatesMaterial") and rel.RelatingMaterial.is_a("IfcMaterialLayerSetUsage"):
                return rel.RelatingMaterial.ForLayerSet
        for rel in getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ():
            for o in rel.RelatedObjects or ():
                for a in getattr(o, "HasAssociations", None) or ():
                    if a.is_a("IfcRelAssociatesMaterial") and a.RelatingMaterial.is_a("IfcMaterialLayerSetUsage"):
                        return a.RelatingMaterial.ForLayerSet
        return None

    def with_type(self, op, kind):
        """(op, type) for a create step: with a type (op["type"], a ref, id or GlobalId) a copy of the op whose thickness is that of
        the type's layers in metres, and the type, which must be a wall type for a wall, a slab type for a slab and a roof type (an
        IfcSlabType ROOF) for a roof; (op, None) without one. A thickness the step gives must be the layers'."""
        ref = op.get("type")
        if ref is None or str(ref).strip() == "":
            return op, None
        t = self.entity(ref)
        roof = str(getattr(t, "PredefinedType", None) or "") == "ROOF"
        if not t.is_a("IfcWallType" if kind == "wall" else "IfcSlabType") or (kind == "roof") != roof:
            what = {"wall": "a wall type (IfcWallType)", "slab": "a slab type (an IfcSlabType other than ROOF)", "roof": "a roof type (IfcSlabType ROOF)"}[kind]
            raise DataspatiumError("type must name %s, as define_type makes them, not the %s %r" % (what, t.is_a(), _ifc_text(getattr(t, "Name", None))))
        layers = self.type_layers(t)
        total = round(sum(float(x.LayerThickness or 0.0) for x in (layers.MaterialLayers if layers is not None else ())) * self.scale, 9)
        if total <= 0:
            raise DataspatiumError("type %r has no material layers to take the thickness from" % _ifc_text(t.Name))
        if op.get("thickness") is not None and abs(_cs_num(op, "thickness", positive=True) - total) > 0.0005:
            raise DataspatiumError("thickness %g m differs from the %g m of the layers of type %r; leave thickness null" % (_cs_num(op, "thickness"), total, _ifc_text(t.Name)))
        return dict(op, thickness=total), t

    def give_type(self, e, t, direction, sense, offset):
        """Type an occurrence: the type's IfcRelDefinesByType (one per type), the type's layers as an IfcMaterialLayerSetUsage of the
        occurrence's own (LayerSetDirection AXIS2 or AXIS3, DirectionSense POSITIVE or NEGATIVE, OffsetFromReferenceLine from the
        reference line or plane, in metres), and no PredefinedType or ObjectType of its own: the type carries it (OJT001). Nothing
        without a type."""
        if t is None:
            return
        import ifcopenshell.guid
        rel = next(iter(getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()), None)
        if rel is None:
            self.m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[e], RelatingType=t)
        else:
            rel.RelatedObjects = list(rel.RelatedObjects or ()) + [e]
        usage = self.m.create_entity("IfcMaterialLayerSetUsage", ForLayerSet=self.type_layers(t), LayerSetDirection=direction,
                                     DirectionSense=sense, OffsetFromReferenceLine=round(self.u(offset), 9))
        self.associate(e, usage)
        if getattr(e, "PredefinedType", None) is not None:
            e.PredefinedType = None
        if getattr(e, "ObjectType", None) is not None:
            e.ObjectType = None

    # -- more building elements, straight stairs, and door and window types (recommendations 4 and 11 of the native IFC study)
    # The classes create_element makes; IfcFurniture is IfcFurnishingElement in IFC2X3, IfcStair is a straight stair and
    # IfcCurtainWall a glass façade of panels between mullions and transoms.
    ELEMENT_CLASSES = ("IfcColumn", "IfcBeam", "IfcMember", "IfcFooting", "IfcPile", "IfcCovering", "IfcRailing", "IfcChimney",
                       "IfcShadingDevice", "IfcSanitaryTerminal", "IfcFurniture", "IfcFurnishingElement", "IfcStair", "IfcCurtainWall", "IfcRamp")
    ELEMENT_TYPE_KINDS = {"column": ("IfcColumnType", "COLUMN"), "beam": ("IfcBeamType", "BEAM"), "footing": ("IfcFootingType", "NOTDEFINED"),
                          "railing": ("IfcRailingType", "NOTDEFINED"), "door": ("IfcDoorType", "DOOR"), "window": ("IfcWindowType", "WINDOW"),
                          "curtain_wall": ("IfcCurtainWallType", "NOTDEFINED")}
    # The OperationTypes and PartitioningTypes whose geometry IfcOpenShell draws; a window's as (panels, columns, rows).
    DOOR_OPERATIONS = ("SINGLE_SWING_LEFT", "SINGLE_SWING_RIGHT", "DOUBLE_SWING_LEFT", "DOUBLE_SWING_RIGHT", "DOUBLE_DOOR_SINGLE_SWING",
                       "DOUBLE_DOOR_DOUBLE_SWING", "SLIDING_TO_LEFT", "SLIDING_TO_RIGHT", "DOUBLE_DOOR_SLIDING")
    WINDOW_PARTITIONS = {"SINGLE_PANEL": (1, 1, 1), "DOUBLE_PANEL_VERTICAL": (2, 2, 1), "DOUBLE_PANEL_HORIZONTAL": (2, 1, 2),
                         "TRIPLE_PANEL_VERTICAL": (3, 3, 1), "TRIPLE_PANEL_HORIZONTAL": (3, 1, 3), "TRIPLE_PANEL_BOTTOM": (3, 2, 2),
                         "TRIPLE_PANEL_TOP": (3, 2, 2), "TRIPLE_PANEL_LEFT": (3, 2, 2), "TRIPLE_PANEL_RIGHT": (3, 2, 2)}
    LINING = 0.05  # metres: IfcOpenShell's lining thickness and the least lining depth
    PANEL = 0.035  # the depth of a door panel and of a window frame
    PANEL_X = 0.025  # from the lining's side to the panel or frame
    THRESHOLD = 0.025  # a door's threshold, high
    MAX_RISERS = 60
    MAX_RAMP_LENGTH = 100  # metres on the plan
    MAX_RAILING_HEIGHT = 3  # metres, from the railing's base to the top of its rail
    RAILING_PANEL_GAP = 0.05  # metres between a railing's base and its panel
    RAILING_INSET = 0.05  # metres from a flight's side to the centre of a railing along a stair (catalogue 1.34.0)

    def make(self, ifc_class, **values):
        """An entity with the attributes the file's schema gives its class; the others, and those given as None, are left out."""
        names = {a.name() for a in self.check_class(ifc_class).all_attributes()}
        return self.m.create_entity(ifc_class, **{k: v for k, v in values.items() if k in names and v is not None})

    def property_definition(self, ifc_class, name, **values):
        """A rooted property definition of the type, such as IfcDoorLiningProperties, with lengths already in file units."""
        import ifcopenshell.guid
        return self.make(ifc_class, GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, Name=name, **values)

    # IFC4.3 deprecates these property definitions (buildingSMART's rule IFC102) for the standard sets of the same name and values.
    LINING_SETS = {"IfcDoorLiningProperties": "Pset_DoorLiningProperties", "IfcDoorPanelProperties": "Pset_DoorPanelProperties",
                   "IfcWindowLiningProperties": "Pset_WindowLiningProperties"}

    def lining_properties(self, t, ifc_class, name, **values):
        """A type's lining or panel properties: the property definition, or in IFC4.3 the standard property set that replaces it,
        typed by its template (lengths already in file units). Returns the definition to add to HasPropertySets, None for a set."""
        if self.m.schema != "IFC4X3":
            return self.property_definition(ifc_class, name, **values)
        import ifcopenshell.api.pset
        import ifcopenshell.util.pset
        name = self.LINING_SETS[ifc_class]
        template = ifcopenshell.util.pset.get_template("IFC4X3").get_by_name(name)
        listed = {x.Name for x in (template.HasPropertyTemplates or ()) if x.TemplateType == "P_ENUMERATEDVALUE"} if template is not None else set()
        pset = ifcopenshell.api.pset.add_pset(self.m, product=t, name=name)
        # An enumerated property (PanelOperation, PanelPosition) takes its value as a list, so that it is written as one (PSE001).
        ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={k: ([v] if k in listed else v) for k, v in values.items() if v is not None})
        return None

    def relate_type(self, e, t):
        """Type an occurrence that has no layers: the type's IfcRelDefinesByType (one per type), and no PredefinedType or ObjectType of
        the occurrence's own when the type has a PredefinedType other than NOTDEFINED (OJT001). Its material is the type's."""
        import ifcopenshell.guid
        rel = next(iter(getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()), None)
        if rel is None:
            self.m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[e], RelatingType=t)
        else:
            rel.RelatedObjects = list(rel.RelatedObjects or ()) + [e]
        own = str(getattr(t, "PredefinedType", None) or "")
        if own and own != "NOTDEFINED":
            if getattr(e, "PredefinedType", None) is not None:
                e.PredefinedType = None
            if getattr(e, "ObjectType", None) is not None:
                e.ObjectType = None

    def type_profile(self, t, op, kind, name, material, category):
        """define_type's profile for a column, beam or footing type (IFC4 and later; a footing's is swept along the wall by
        create_footings): an IfcMaterialProfileSet of the type's name with one
        IfcMaterialProfile of the material (or none) and the profile, checked as create_element's shape (element_shape) and named by
        its section or the type's name. IFC2X3 has no profile sets, so there a profile is an error."""
        if kind not in ("column", "beam", "footing"):
            raise DataspatiumError("profile is for a column, beam or footing type; leave it null")
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("IFC2X3 has no material profile sets, so a type cannot carry a profile there; give each element its shape")
        given = op.get("profile")
        if not isinstance(given, dict):
            raise DataspatiumError("profile must be {profile, x, y, radius, wall, flange, fillet, section}")
        shape = self.element_shape(dict(given, depth=None, along="z", outline=None))
        if shape["profile"] in ("polygon", "type"):
            raise DataspatiumError("a type's profile is a rectangle, a circle or a section")
        centre = self.m.createIfcAxis2Placement2D(self.point(0.0, 0.0), None)
        # A rectangle or circle keeps its designation too (such as L40 90x225 for glulam), which element_shape leaves to sections.
        label = shape.get("section") or str(given.get("section") or "").strip()[:60] or name
        profile = self.profile_def(shape, centre, label)
        mat = self.named_material(material, category) if material else None
        item = self.m.create_entity("IfcMaterialProfile", Name=name, Material=mat, Profile=profile)
        self.associate(t, self.m.create_entity("IfcMaterialProfileSet", Name=name, MaterialProfiles=[item]))

    def define_element_type(self, op, kind):
        """define_type for the kinds without layers: an IfcColumnType, IfcBeamType, IfcFootingType, IfcRailingType, IfcDoorType,
        IfcWindowType (IfcDoorStyle and IfcWindowStyle in IFC2X3) or IfcCurtainWallType with a ref, its PredefinedType (by default
        COLUMN, BEAM, NOTDEFINED, NOTDEFINED, DOOR, WINDOW and NOTDEFINED) checked against the class's list, and the material, when
        given, as an IfcMaterial of the type that its occurrences take. A door and a window get their geometry (door_geometry,
        window_geometry), and a curtain wall type its parts' types, which take the material (curtain_types). A type of the same class
        and name in the file is an error that names its GlobalId."""
        ifc_class, default = self.ELEMENT_TYPE_KINDS[kind]
        old = self.m.schema == "IFC2X3"
        if old and kind in ("door", "window"):
            ifc_class = "IfcDoorStyle" if kind == "door" else "IfcWindowStyle"
        name = str(op.get("name") or "").strip()[:255]
        if not name:
            raise DataspatiumError("the type needs a name")
        if op.get("layers"):
            raise DataspatiumError("a %s type has no layers; give its material as material, or null" % kind)
        self.check_class(ifc_class)
        twin = next((t for t in self.m.by_type(ifc_class) if str(t.Name or "").strip().lower() == name.lower()), None)
        if twin is not None:
            raise DataspatiumError("the model has an %s of the same name already (GlobalId %s, id %d); give its GlobalId as type, or choose another name"
                                   % (ifc_class, twin.GlobalId, twin.id()))
        value = str(op.get("predefined_type") or "").strip().upper() or None
        if value == "USERDEFINED":
            raise DataspatiumError("USERDEFINED needs the name of a kind of its own, which define_type does not take; choose a value from the class's list, or NOTDEFINED")
        category = str(op.get("material_category") or "").strip().lower() or None
        if category is not None and category not in self.MATERIAL_CATEGORIES:
            raise DataspatiumError("material_category must be one of %s, or null" % ", ".join(self.MATERIAL_CATEGORIES))
        t = self.root(ifc_class, name)
        if _ifc_enum_items(self.check_class(ifc_class)) is not None:
            self.check_enum(t, value or default)
            t.PredefinedType = value or default
        elif value:
            self.notes.append("type %s: %s has no PredefinedType in %s, so %s was left out" % (name, ifc_class, self.m.schema, value))
        if kind == "curtain_wall":
            self.register(t)
            return self.curtain_types(t, op, category)
        material = str(op.get("material") or "").strip()[:255]
        if op.get("profile") is not None:
            self.type_profile(t, op, kind, name, material, category)
        elif material:
            if old and category:
                self.notes.append("type %s: IFC2X3 has no material categories, so it was left out" % name)
            self.associate(t, self.named_material(material, None if old else category))
        if kind == "door":
            self.door_geometry(t, op)
        elif kind == "window":
            self.window_geometry(t, op)
        self.register(t)

    def fill_size(self, op, width, height):
        """(width, height, lining depth) in metres of a door or window type: the op's, else the defaults given and LINING."""
        w = _cs_num(op, "width", width, positive=True)
        h = _cs_num(op, "height", height, positive=True)
        d = _cs_num(op, "lining_depth", self.LINING, positive=True)
        if not 0.3 <= w <= 20.0 or not 0.3 <= h <= 20.0:
            raise DataspatiumError("width and height must be 0.3 to 20 m")
        if not self.LINING <= d <= 2.0:
            raise DataspatiumError("lining_depth must be %g to 2 m" % self.LINING)
        return w, h, d

    def type_geometry(self, t, rep, width, height):
        """The type's geometry as its representation map, which its occurrences map; the size for create_opening. A type that has a
        Body map already keeps it, with the new representation in it, so that the occurrences' mapped items show the new shape; the
        old representation is removed with what nothing else uses."""
        old = next((r for r in (t.RepresentationMaps or ()) if (r.MappedRepresentation.RepresentationIdentifier or "") == "Body"), None)
        if old is None:
            t.RepresentationMaps = list(t.RepresentationMaps or ()) + [self.m.createIfcRepresentationMap(self.axis3(0, 0, 0), rep)]
        else:
            import ifcopenshell.util.element
            was = old.MappedRepresentation
            old.MappedRepresentation = rep
            ifcopenshell.util.element.remove_deep2(self.m, was)
        self.fill_sizes[t.id()] = (width, height)

    LINING_MAX = 0.5  # metres: the thickest lining and the deepest panel or frame edit_fill_type and define_type take

    def fill_parts(self, op, width, depth):
        """(lining thickness, panel or frame depth) in metres: the op's lining_thickness and frame_depth, else LINING and PANEL; the
        lining thinner than half the width, the frame no deeper than the lining."""
        lt = _cs_num(op, "lining_thickness", self.LINING, positive=True)
        fd = _cs_num(op, "frame_depth", self.PANEL, positive=True)
        if not 0.01 <= lt <= self.LINING_MAX or lt >= width / 2.0:
            raise DataspatiumError("lining_thickness must be 0.01 to %g m and less than half the width (%g m)" % (self.LINING_MAX, width / 2.0))
        if not 0.01 <= fd <= self.LINING_MAX or fd > depth + 1e-9:
            raise DataspatiumError("frame_depth must be 0.01 to %g m and no more than the lining's depth (%g m)" % (self.LINING_MAX, depth))
        return lt, fd

    def door_geometry(self, t, op):
        """A door type's OperationType (one of DOOR_OPERATIONS), its lining and panel properties and IfcOpenShell's door geometry in
        the type's coordinates: x across the opening from 0 to the width, z up from the floor, and the lining from y = 0 to the lining
        depth with the panel at its far side, flush with y = depth, so that the door opens toward +y; a *_LEFT door has its hinges at
        x = 0, on the left as seen in the direction it opens. The threshold fills the lining's depth and there are no casings, which a
        lining shallower than the wall would leave hanging in the air."""
        import ifcopenshell.api.geometry
        operation = str(op.get("operation") or "SINGLE_SWING_LEFT").strip().upper()
        if operation not in self.DOOR_OPERATIONS:
            raise DataspatiumError("operation must be one of %s" % ", ".join(self.DOOR_OPERATIONS))
        self.check_enum(t, operation, "OperationType")
        t.OperationType = operation
        if self.m.schema == "IFC2X3":
            t.ConstructionType = "NOTDEFINED"
            t.Sizeable = False
        t.ParameterTakesPrecedence = False  # the geometry, not the properties, is the door
        w, h, d = self.fill_size(op, 0.9, 2.1)
        lt, fd = self.fill_parts(op, w, d)
        u = self.u
        panel_y = d - fd
        rep = ifcopenshell.api.geometry.add_door_representation(
            self.m, context=self.body(), overall_height=u(h), overall_width=u(w), operation_type=operation, unit_scale=self.scale,
            lining_properties={"LiningDepth": u(d), "LiningThickness": u(lt), "LiningOffset": 0.0, "LiningToPanelOffsetX": u(self.PANEL_X),
                               "LiningToPanelOffsetY": u(panel_y), "TransomThickness": 0.0, "CasingThickness": 0.0, "ThresholdDepth": u(d),
                               "ThresholdThickness": u(self.THRESHOLD), "ThresholdOffset": 0.0},
            panel_properties={"PanelDepth": u(fd), "FrameDepth": u(fd), "FrameThickness": u(fd)})
        how = "SLIDING" if "SLIDING" in operation else "DOUBLE_ACTING" if "DOUBLE_SWING" in operation else "SWINGING"
        panels = [("LEFT", 0.5), ("RIGHT", 0.5)] if "DOUBLE_DOOR" in operation else [("MIDDLE", 1.0)]
        lining = self.lining_properties(t, "IfcDoorLiningProperties", "Lining", LiningDepth=u(d), LiningThickness=u(lt), ThresholdDepth=u(d),
                                        ThresholdThickness=u(self.THRESHOLD), LiningOffset=0.0, ThresholdOffset=0.0,
                                        LiningToPanelOffsetX=u(self.PANEL_X), LiningToPanelOffsetY=u(panel_y))
        # One standard set holds one panel, so a door of two panels gets none in IFC4.3; the geometry has both.
        leaves = [self.lining_properties(t, "IfcDoorPanelProperties", "Panel %d" % (i + 1), PanelDepth=u(fd), PanelOperation=how,
                                         PanelWidth=share, PanelPosition=where) for i, (where, share) in enumerate(panels) if self.m.schema != "IFC4X3" or len(panels) == 1]
        t.HasPropertySets = list(t.HasPropertySets or ()) + [x for x in [lining] + leaves if x is not None]
        self.type_geometry(t, rep, w, h)

    def window_geometry(self, t, op):
        """A window type's PartitioningType (OperationType in IFC2X3; one of WINDOW_PARTITIONS), its lining properties and
        IfcOpenShell's window geometry in the type's coordinates, as a door's (door_geometry): the lining from y = 0 to its depth, the
        frames flush with y = depth, and the mullions and transoms dividing the width and the height evenly."""
        import ifcopenshell.api.geometry
        part = str(op.get("partitioning") or "SINGLE_PANEL").strip().upper()
        if part not in self.WINDOW_PARTITIONS:
            raise DataspatiumError("partitioning must be one of %s" % ", ".join(self.WINDOW_PARTITIONS))
        old = self.m.schema == "IFC2X3"
        attribute = "OperationType" if old else "PartitioningType"
        self.check_enum(t, part, attribute)
        setattr(t, attribute, part)
        if old:
            t.ConstructionType = "NOTDEFINED"
            t.Sizeable = False
        t.ParameterTakesPrecedence = False
        w, h, d = self.fill_size(op, 1.2, 1.2)
        lt, fd = self.fill_parts(op, w, d)
        u = self.u
        panels, cols, rows = self.WINDOW_PARTITIONS[part]
        lining = {"LiningDepth": u(d), "LiningThickness": u(lt), "LiningOffset": 0.0, "LiningToPanelOffsetX": u(self.PANEL_X),
                  "LiningToPanelOffsetY": 0.0, "MullionThickness": u(lt), "TransomThickness": u(lt),
                  "FirstMullionOffset": u(w / cols), "SecondMullionOffset": u(2.0 * w / 3.0), "FirstTransomOffset": u(h / rows), "SecondTransomOffset": u(2.0 * h / 3.0)}
        rep = ifcopenshell.api.geometry.add_window_representation(
            self.m, context=self.body(), overall_height=u(h), overall_width=u(w), partition_type=part, unit_scale=self.scale, lining_properties=lining,
            panel_properties=[{"FrameDepth": u(fd), "FrameThickness": u(fd)} for _ in range(panels)])
        # The lining properties give the mullions' and transoms' offsets as shares of the width and the height.
        extra = {}
        if cols > 1:
            extra.update(MullionThickness=u(lt), FirstMullionOffset=1.0 / cols, SecondMullionOffset=2.0 / 3.0 if cols == 3 else None)
        if rows > 1:
            extra.update(TransomThickness=u(lt), FirstTransomOffset=1.0 / rows, SecondTransomOffset=2.0 / 3.0 if rows == 3 else None)
        props = self.lining_properties(t, "IfcWindowLiningProperties", "Lining", LiningDepth=u(d), LiningThickness=u(lt), LiningOffset=0.0,
                                       LiningToPanelOffsetX=u(self.PANEL_X), LiningToPanelOffsetY=u(d - fd), **extra)
        if props is not None:
            t.HasPropertySets = list(t.HasPropertySets or ()) + [props]
        self.type_geometry(t, rep, w, h)

    FILL_TYPES = {"IfcDoorType": "door", "IfcDoorStyle": "door", "IfcWindowType": "window", "IfcWindowStyle": "window"}
    # The lining and panel properties of a door or window type: the definitions (IFC2X3, IFC4) and the standard sets (IFC4.3).
    FILL_DEFINITIONS = ("IfcDoorLiningProperties", "IfcDoorPanelProperties", "IfcWindowLiningProperties", "IfcWindowPanelProperties")
    FILL_SETS = ("Pset_DoorLiningProperties", "Pset_DoorPanelProperties", "Pset_WindowLiningProperties", "Pset_WindowPanelProperties")

    def fill_lining(self, t, kind):
        """A door or window type's lining as it states it: {depth, thickness, frame_depth} in metres, each None when not stated; the
        frame's depth is the lining's depth less the panel's offset in it (LiningToPanelOffsetY), as define_type writes it."""
        import ifcopenshell.util.element as el
        lining = next((p for p in (getattr(t, "HasPropertySets", None) or ()) if p.is_a() in ("IfcDoorLiningProperties", "IfcWindowLiningProperties")), None)
        if lining is not None:
            values = {k: getattr(lining, k, None) for k in ("LiningDepth", "LiningThickness", "LiningToPanelOffsetY")}
        else:
            values = el.get_pset(t, "Pset_DoorLiningProperties" if kind == "door" else "Pset_WindowLiningProperties") or {}
        num = lambda v: float(v) * self.scale if isinstance(v, (int, float)) and not isinstance(v, bool) else None  # noqa: E731
        depth, thick, offset = num(values.get("LiningDepth")), num(values.get("LiningThickness")), num(values.get("LiningToPanelOffsetY"))
        frame = round(depth - offset, 9) if depth is not None and offset is not None and depth - offset > 1e-9 else None
        return {"depth": depth, "thickness": thick, "frame_depth": frame}

    def fill_type_facts(self, t):
        """What edit_fill_type reads of a door or window type, in metres: {kind, operation or partitioning, width, height (None when
        neither this change set nor an occurrence gives them), lining_depth, lining_thickness, frame_depth, occurrences}; None for any
        other entity. A client shows it as the door's or window's lining and panels."""
        kind = self.FILL_TYPES.get(t.is_a())
        if kind is None:
            return None
        occ = [o for rel in (getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()) for o in (rel.RelatedObjects or ())]
        size = self.fill_sizes.get(t.id()) or next(((float(o.OverallWidth) * self.scale, float(o.OverallHeight) * self.scale) for o in occ
                                                     if getattr(o, "OverallWidth", None) and getattr(o, "OverallHeight", None)), None)
        lining = self.fill_lining(t, kind)
        attribute = "OperationType" if kind == "door" or self.m.schema == "IFC2X3" else "PartitioningType"
        out = {"kind": kind, "width": size[0] if size else None, "height": size[1] if size else None,
               "lining_depth": lining["depth"], "lining_thickness": lining["thickness"], "frame_depth": lining["frame_depth"], "occurrences": len(occ)}
        out["operation" if kind == "door" else "partitioning"] = str(getattr(t, attribute, None) or "") or None
        return out

    def op_edit_fill_type(self, op):
        """A door or window type's lining and panels changed in place, keeping its GlobalId: a door's operation (OperationType) or a
        window's partitioning (PartitioningType; OperationType in IFC2X3), the lining's depth and thickness and the panels' or
        frames' depth, each kept as the type states it when not given (else define_type's). The type's geometry is made anew in its
        Body map, which its doors or windows map, and its lining and panel properties are written anew; the doors and windows of the
        type stay flush with the face of the wall they stand at, so a deeper lining reaches further into the wall. width and height
        are only for a type without doors or windows whose size this change set does not know; otherwise they come from them."""
        t = self.entity(op.get("type"))
        facts = self.fill_type_facts(t)
        if facts is None:
            raise DataspatiumError("type must name a door or window type (IfcDoorType, IfcWindowType), not the %s %r" % (t.is_a(), _ifc_text(getattr(t, "Name", None))))
        kind = facts["kind"]
        other = "partitioning" if kind == "door" else "operation"
        if op.get(other) is not None:
            raise DataspatiumError("a %s type takes %s, not %s" % (kind, "operation" if kind == "door" else "partitioning", other))
        keys = ("operation" if kind == "door" else "partitioning", "lining_depth", "lining_thickness", "frame_depth")
        if not any(op.get(k) is not None for k in keys):
            raise DataspatiumError("nothing to change: give %s" % ", ".join(keys))
        if op.get("width") is not None or op.get("height") is not None:
            if facts["occurrences"] or facts["width"] is not None:
                raise DataspatiumError("type %r has its size from %s; change a door's or window's size with edit_element on its opening, and leave width and height null"
                                       % (_ifc_text(t.Name), "its %ss" % kind if facts["occurrences"] else "this change set"))
        elif facts["width"] is None:
            raise DataspatiumError("type %r has no %s in the model to take its size from; give width and height" % (_ifc_text(t.Name), kind))
        given = {k: op.get(k) for k in keys + ("width", "height")}
        merged = {"width": facts["width"], "height": facts["height"], keys[0]: facts.get(keys[0]),
                  "lining_depth": facts["lining_depth"], "lining_thickness": facts["lining_thickness"], "frame_depth": facts["frame_depth"]}
        merged.update({k: v for k, v in given.items() if v is not None})
        merged = {k: v for k, v in merged.items() if v is not None}
        old_depth = facts["lining_depth"] or 0.0
        # The old lining and panel properties go; the geometry functions write them anew.
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        defs = [p for p in (getattr(t, "HasPropertySets", None) or ()) if p.is_a() in self.FILL_DEFINITIONS]
        if defs:
            t.HasPropertySets = [p for p in t.HasPropertySets if p not in defs] or None
            for p in defs:
                self.m.remove(p)
        for name in self.FILL_SETS:
            got = el.get_pset(t, name)
            if got and got.get("id"):
                ifcopenshell.api.pset.remove_pset(self.m, product=t, pset=self.m.by_id(got["id"]))
        if kind == "door":
            self.door_geometry(t, merged)
        else:
            self.window_geometry(t, merged)
        new_depth = self.fill_lining(t, kind)["depth"] or merged.get("lining_depth") or self.LINING
        occ = [o for rel in (getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()) for o in (rel.RelatedObjects or ())]
        for o in occ:
            fills = list(getattr(o, "FillsVoids", None) or ())
            if fills and abs(new_depth - old_depth) > 1e-9 and o.ObjectPlacement is not None and o.ObjectPlacement.is_a("IfcLocalPlacement"):
                # place_typed_fill stands it at y = half - depth (left) or depth - half (turned to the right face).
                rp = self.own(o.ObjectPlacement, "RelativePlacement")
                loc = [float(c) for c in rp.Location.Coordinates]
                right = rp.RefDirection is not None and float(rp.RefDirection.DirectionRatios[0]) < 0
                loc[1] += self.u(new_depth - old_depth) * (1.0 if right else -1.0)
                self.set_point(rp, "Location", tuple(round(v, 9) for v in loc))
                wall = next((r.RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement for r in fills
                             if getattr(r.RelatingOpeningElement, "VoidsElements", None)), None)
                box = self.wall_box(wall) if wall is not None else None
                if box is not None and new_depth > float(box.SweptArea.YDim) * self.scale + 0.001:
                    self.notes.append("the lining of type %s (%.3g m) is deeper than wall %s (%.3g m), so %s %s stands out of its other face"
                                      % (_ifc_text(t.Name), new_depth, _ifc_text(wall.Name), float(box.SweptArea.YDim) * self.scale, kind, _ifc_text(o.Name)))
            self.touch(o)
        self.touch(t)
        if occ:
            self.notes.append("type %s: its %d %s%s follow%s it" % (_ifc_text(t.Name), len(occ), kind, "" if len(occ) == 1 else "s", "s" if len(occ) == 1 else ""))

    def fill_type(self, op, fill):
        """For create_opening with a type: {type, fill, width, height, depth, map}, the fill from the type's class (a fill given must
        match it), the size in metres from define_type, else from a door or window of the type in the file (OverallWidth and
        OverallHeight), else the op's width and height, which must otherwise equal it; the lining's depth from the type's lining
        properties (0 without them), and the type's Body representation map; None without a type."""
        ref = op.get("type")
        if ref is None or str(ref).strip() == "":
            return None
        t = self.entity(ref)
        kind = self.FILL_TYPES.get(t.is_a())
        if kind is None:
            raise DataspatiumError("type must name a door or window type (IfcDoorType, IfcWindowType), as define_type makes them, not the %s %r" % (t.is_a(), _ifc_text(getattr(t, "Name", None))))
        if fill and fill != kind:
            raise DataspatiumError("type %r is a %s type, so fill must be %s or null" % (_ifc_text(t.Name), kind, kind))
        size = self.fill_sizes.get(t.id())
        if size is None:
            for rel in getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ():
                size = next(((float(o.OverallWidth) * self.scale, float(o.OverallHeight) * self.scale) for o in rel.RelatedObjects or ()
                             if getattr(o, "OverallWidth", None) and getattr(o, "OverallHeight", None)), None)
        if size is None:
            if op.get("width") is None or op.get("height") is None:
                raise DataspatiumError("type %r has no %s in the model to take its size from; give width and height" % (_ifc_text(t.Name), kind))
            size = (_cs_num(op, "width", positive=True), _cs_num(op, "height", positive=True))
        for key, v in zip(("width", "height"), size):
            if op.get(key) is not None and abs(_cs_num(op, key, positive=True) - v) > 0.0005:
                raise DataspatiumError("%s %g m differs from the %g m of type %r; leave width and height null" % (key, _cs_num(op, key), v, _ifc_text(t.Name)))
        lining = next((p for p in (getattr(t, "HasPropertySets", None) or ()) if p.is_a() in ("IfcDoorLiningProperties", "IfcWindowLiningProperties")), None)
        depth = float(lining.LiningDepth) * self.scale if lining is not None and lining.LiningDepth else 0.0
        if lining is None:  # IFC4.3: the standard set that replaces the deprecated definition (lining_properties)
            import ifcopenshell.util.element as el
            value = el.get_pset(t, "Pset_DoorLiningProperties" if kind == "door" else "Pset_WindowLiningProperties", "LiningDepth")
            depth = float(value) * self.scale if value else 0.0
        maps = [r for r in (t.RepresentationMaps or ()) if (r.MappedRepresentation.RepresentationIdentifier or "") == "Body"]
        return {"type": t, "fill": kind, "width": size[0], "height": size[1], "depth": depth, "map": maps[0] if maps else None}

    def place_typed_fill(self, e, opening, wall, typed, thickness, side):
        """A typed door or window in its opening, which lies along the wall: flush with the wall's left face (seen from the wall's
        start toward its end; the inside of an outer wall drawn counter-clockwise), its axes the wall's, so that a door opens toward
        that face and a *_LEFT door's hinges are at the opening's side nearest the wall's start; side right turns it around, flush
        with the right face, opening toward it, the hinges of a *_LEFT door at the side nearest the wall's end. The type's
        representation map is mapped as it is; a type without one gets the plain panel of an untyped filling, with a note."""
        side = str(side or "left").strip().lower()
        if side not in ("left", "right"):
            raise DataspatiumError("side must be left or right (seen from the wall's start toward its end), or null for left")
        name = _ifc_text(typed["type"].Name)
        half, depth = thickness / 2.0, self.u(typed["depth"])
        if typed["depth"] <= 0:
            self.notes.append("type %s gives no lining depth (IfcDoorLiningProperties or IfcWindowLiningProperties), so it stands at the wall's face" % name)
        elif depth > thickness + self.u(0.001):
            self.notes.append("the lining of type %s (%.3g m) is deeper than wall %s (%.3g m), so it stands out of the wall's other face"
                              % (name, typed["depth"], _ifc_text(wall.Name), thickness * self.scale))
        if side == "left":
            e.ObjectPlacement = self.placement(opening.ObjectPlacement, 0.0, half - depth, 0.0)
        else:
            e.ObjectPlacement = self.placement(opening.ObjectPlacement, self.u(typed["width"]), depth - half, 0.0, -1.0, 0.0)
        rmap = typed["map"]
        if rmap is None:
            self.notes.append("type %s has no geometry to map, so the %s is drawn as a plain panel" % (name, typed["fill"]))
            leaf = self.u(0.05)
            e.Representation = self.box(self.u(typed["width"]), leaf, self.u(typed["height"]), 0, depth - leaf, 0)  # inside the wall's face
            return
        target = self.m.createIfcCartesianTransformationOperator3D(self.direction(1, 0, 0), self.direction(0, 1, 0), self.point(0, 0, 0), 1.0, self.direction(0, 0, 1))
        rep = self.m.createIfcShapeRepresentation(rmap.MappedRepresentation.ContextOfItems, "Body", "MappedRepresentation", [self.m.createIfcMappedItem(rmap, target)])
        e.Representation = self.m.createIfcProductDefinitionShape(None, None, [rep])

    # -- types and libraries (1.10.0, phase 4 of modelling)
    LIBRARY_TEXT = 2000  # the most characters of a library's name as a step gives it, as set_document's location

    def library(self, op):
        """The library a step names (op["library"]), as the host opened it: {file (an ifcopenshell.file), uri (its address, with its
        version when the address names it), name, version, date (YYYY-MM-DD)}; only file is required, and name is the one given."""
        given = op.get("library")
        if not isinstance(given, str) or not given.strip() or len(given) > self.LIBRARY_TEXT:
            raise DataspatiumError("library must name a library that is open here, a text of 1 to %d characters" % self.LIBRARY_TEXT)
        if self.libraries is None:
            raise DataspatiumError("no library is open here: the program that applies the change set opens the libraries (libraries)")
        name = given.strip()
        lib = self.libraries(name) if callable(self.libraries) else self.libraries.get(name)
        if not isinstance(lib, dict) or lib.get("file") is None:
            known = sorted(self.libraries) if isinstance(self.libraries, dict) else []
            raise DataspatiumError("no library named %r is open here%s" % (name, "; the open ones are " + ", ".join(known[:30]) if known else ""))
        if lib["file"].schema != self.m.schema:
            raise DataspatiumError("library %r is %s and the model %s: a type is taken from a library of the model's schema" % (name, lib["file"].schema, self.m.schema))
        text = lambda k, n=255: (str(lib.get(k)).strip()[:n] or None) if lib.get(k) not in (None, "") else None  # noqa: E731
        date = text("date", 10)
        if date is not None and not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            date = None
        return {"file": lib["file"], "library": text("name") or name[:255], "library_uri": text("uri", self.LIBRARY_TEXT), "version": text("version"), "date": date}

    def library_type(self, lib, given, guid=None):
        """The type a step names in a library: the one of the GlobalId guid, else of the GlobalId given, else the one of the name given,
        which must be unique among the library's types."""
        types = list(lib["file"].by_type("IfcTypeObject"))
        if guid is not None:
            t = next((x for x in types if x.GlobalId == guid), None)
            if t is None:
                raise DataspatiumError("library %r has no type with GlobalId %s: a type is updated from the library it came from" % (lib["library"], guid))
            return t
        name = str(given or "").strip()
        if not name:
            raise DataspatiumError("type must name a type of the library, by its GlobalId or its name")
        if len(name) == 22 and self.GUID_CHARS.issuperset(name):
            t = next((x for x in types if x.GlobalId == name), None)
            if t is not None:
                return t
        found = [x for x in types if str(x.Name or "") == name]
        if len(found) > 1:
            raise DataspatiumError("library %r has %d types named %r; give the one's GlobalId: %s" % (lib["library"], len(found), name, ", ".join(x.GlobalId for x in found[:10])))
        if not found:
            names = sorted({str(x.Name) for x in types if x.Name})
            raise DataspatiumError("library %r has no type %r; its types are %s" % (lib["library"], name, ", ".join(names[:30]) or "none"))
        return found[0]

    def library_cite(self, t, lib, lt):
        """The type's origin: the library's reference to it (Identification its GlobalId, Name its name) related to it by an
        IfcRelAssociatesLibrary, in place of its earlier reference to the same library."""
        import ifcopenshell.guid
        ref = self.library_reference(dict(lib, uri=None, code=lt.GlobalId, name=_ifc_text(lt.Name)))
        for rel in list(getattr(t, "HasAssociations", None) or ()):
            if not rel.is_a("IfcRelAssociatesLibrary"):
                continue
            old = rel.RelatingLibrary
            if old == ref or not old.is_a("IfcLibraryReference") or self.library_of(old) != lib["library"]:
                continue
            rest = [x for x in rel.RelatedObjects if x != t]
            if rest:
                rel.RelatedObjects = rest
            else:
                self.m.remove(rel)
            self.drop_unused(old)
        rel = next((x for x in self.m.by_type("IfcRelAssociatesLibrary") if x.RelatingLibrary == ref), None)
        if rel is None:
            self.m.create_entity("IfcRelAssociatesLibrary", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[t], RelatingLibrary=ref)
        elif t not in rel.RelatedObjects:
            rel.RelatedObjects = list(rel.RelatedObjects) + [t]

    def adopt(self, top):
        """What a copy from a library brought along (the STEP ids above top) made the model's own: its rooted entities get the change
        set's owner history, and owner histories, people, organisations and applications that came with it and nothing uses any more
        are removed, so that no personal data of the library comes into the model (owner_copies)."""
        self.owner_copies(top)

    def op_append_type(self, op):
        """A library's type copied into the model with what it has, keeping its GlobalId, and its origin (library_cite)."""
        import ifcopenshell.api.project
        lib = self.library(op)
        lt = self.library_type(lib, op.get("type"))
        try:
            held = self.m.by_guid(lt.GlobalId)
        except Exception:
            held = None
        if held is not None:
            raise DataspatiumError("the model holds %s %r (#%d) with the GlobalId of the library's type already; update_type takes the library's version of it"
                                   % (held.is_a(), _ifc_text(getattr(held, "Name", None)), held.id()))
        top = int(self.m.get_max_id() or 0)
        t = ifcopenshell.api.project.append_asset(self.m, library=lib["file"], element=lt)
        self.adopt(top)
        self.library_cite(t, lib, lt)
        self.register(t)

    def op_lift_type(self, op):
        """A type of another model (opened like a library, `library`) copied into this model, which is a library of types, keeping its
        GlobalId so that the model it came from can take updates of it later (update_type), and declared to this library's
        IfcProjectLibrary (project_library) instead of its project. No origin is written, since this library is where the type comes
        from now, and the references to other libraries it came with are left out."""
        import ifcopenshell.api.project
        lib = self.library(op)
        lt = self.library_type(lib, op.get("type"))
        try:
            held = self.m.by_guid(lt.GlobalId)
        except Exception:
            held = None
        if held is not None:
            raise DataspatiumError("this library holds %s %r (#%d) with the type's GlobalId already; update the type here with update_type, the model it came from named as its library"
                                   % (held.is_a(), _ifc_text(getattr(held, "Name", None)), held.id()))
        plib = self.project_library()
        top = int(self.m.get_max_id() or 0)
        t = ifcopenshell.api.project.append_asset(self.m, library=lib["file"], element=lt)
        self.adopt(top)
        for rel in list(getattr(t, "HasAssociations", None) or ()):
            if rel.is_a("IfcRelAssociatesLibrary"):
                ref = rel.RelatingLibrary
                rest = [x for x in rel.RelatedObjects if x != t]
                if rest:
                    rel.RelatedObjects = rest
                else:
                    self.m.remove(rel)
                self.drop_unused(ref)
        for rel in list(getattr(t, "HasContext", None) or ()):
            if rel.RelatingContext != plib:
                rest = [x for x in rel.RelatedDefinitions if x != t]
                if rest:
                    rel.RelatedDefinitions = rest
                else:
                    self.m.remove(rel)
        if not any(rel.RelatingContext == plib for rel in (getattr(t, "HasContext", None) or ())):
            ifcopenshell.api.project.assign_declaration(self.m, definitions=[t], relating_context=plib)
        self.register(t)

    def project_library(self, name=None, what="the type"):
        """The model's IfcProjectLibrary that a lifted type, or a template (`what`), is declared to: the one of the name given (made
        when there is none), else its first (with a note when it has more), else a new one named as the project, declared to the
        project. IFC2X3 has none."""
        if self.m.schema == "IFC2X3":
            raise DataspatiumError("an IFC2X3 file has no project library (IfcProjectLibrary) to declare %s to" % what)
        libs = sorted(self.m.by_type("IfcProjectLibrary"), key=lambda x: x.id())
        name = str(name or "").strip()[:self.IFC_TEXT] or None
        if name is not None:
            libs = [x for x in libs if str(x.Name or "") == name]
        if libs:
            if len(libs) > 1:
                self.note_once("the model has %d project libraries; %s is declared to the first, %r" % (len(libs), what, _ifc_text(libs[0].Name) or ""))
            return libs[0]
        import ifcopenshell.api.project
        projects = self.m.by_type("IfcProject")
        if not projects:
            raise DataspatiumError("the model has no project to declare a project library to")
        plib = self.root("IfcProjectLibrary", name or _ifc_text(projects[0].Name) or "Types")
        ifcopenshell.api.project.assign_declaration(self.m, definitions=[plib], relating_context=projects[0])
        self.register(plib, ref=False)
        return plib

    TYPE_ATTRIBUTES = ("Name", "Description", "ApplicableOccurrence", "Tag", "ElementType", "PredefinedType")

    def op_update_type(self, op):
        """The model's type made as the library's of the same GlobalId is now (see the class's notes), keeping its GlobalId."""
        import ifcopenshell.api.material
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        t = self.entity(op.get("id"))
        if not t.is_a("IfcTypeObject"):
            raise DataspatiumError("id must name a type, not the %s #%d" % (t.is_a(), t.id()))
        lib = self.library(op)
        lt = self.library_type(lib, None, guid=t.GlobalId)
        if lt.is_a() != t.is_a():
            raise DataspatiumError("the library's type is an %s and the model's an %s: append_type takes it as a new type" % (lt.is_a(), t.is_a()))
        for attr in self.TYPE_ATTRIBUTES:
            if hasattr(t, attr) and hasattr(lt, attr):
                setattr(t, attr, getattr(lt, attr))
        top = int(self.m.get_max_id() or 0)
        for p in list(getattr(t, "HasPropertySets", None) or ()):
            if p.is_a("IfcPropertySet"):
                ifcopenshell.api.pset.remove_pset(self.m, product=t, pset=p)
            else:
                t.HasPropertySets = [x for x in (t.HasPropertySets or ()) if x != p]
        t.HasPropertySets = list(t.HasPropertySets or ()) + [self.m.add(p) for p in (lt.HasPropertySets or ())] or None
        old = el.get_material(t)
        new = el.get_material(lt)
        # The type's own association only: IfcOpenShell's unassign_material and assign_material on a type also take away or add
        # the occurrences' usages, which are moved to the new layers below instead.
        for rel in [r for r in (getattr(t, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesMaterial")]:
            rest = [x for x in rel.RelatedObjects if x != t]
            if rest:
                rel.RelatedObjects = rest
            else:
                self.m.remove(rel)
        made = self.m.add(new) if new is not None else None
        if made is not None:
            import ifcopenshell.guid
            self.m.create_entity("IfcRelAssociatesMaterial", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[t], RelatingMaterial=made)
        self.adopt(top)
        occurrences = [o for rel in (getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()) for o in (rel.RelatedObjects or ())]
        if old is not None and old.is_a("IfcMaterialLayerSet"):
            total = lambda s: sum(float(x.LayerThickness or 0.0) for x in (s.MaterialLayers or ()))  # noqa: E731
            for usage in [u for u in self.m.by_type("IfcMaterialLayerSetUsage") if u.ForLayerSet == old]:
                if made is not None and made.is_a("IfcMaterialLayerSet"):
                    # The layers lie as they did about the reference line: a wall's centred layers stay centred.
                    if total(old) > 0 and usage.OffsetFromReferenceLine:
                        usage.OffsetFromReferenceLine = round(float(usage.OffsetFromReferenceLine) * total(made) / total(old), 9)
                    usage.ForLayerSet = made
            if not self.m.get_total_inverses(old):
                for layer in list(old.MaterialLayers or ()):
                    self.m.remove(layer)
                self.m.remove(old)
        for o in occurrences:
            if self.edit_kind(o) in ("wall", "slab") and made is not None and made.is_a("IfcMaterialLayerSet"):
                self.op_edit_element({"id": o.id(), "type": t.id()})
            self.touch(o)
        if lt.RepresentationMaps and len(lt.RepresentationMaps or ()) != len(t.RepresentationMaps or ()):
            self.notes.append("update_type: the representation maps of type %r were kept as they were" % _ifc_text(t.Name))
        self.library_cite(t, lib, lt)
        self.touch(t)

    def op_change_type(self, op):
        """Occurrences given another type of their class (see the class's notes), keeping their GlobalIds."""
        import ifcopenshell.util.element as el
        import ifcopenshell.util.type
        t = self.entity(op.get("type"))
        if not t.is_a("IfcTypeObject"):
            raise DataspatiumError("type must name a type, not the %s #%d" % (t.is_a(), t.id()))
        schema = self.m.schema_identifier if hasattr(self.m, "schema_identifier") else self.m.schema
        for e in self.elements(op):
            label = "%s #%d %r" % (e.is_a(), e.id(), _ifc_text(getattr(e, "Name", None)) or "")
            if not e.is_a("IfcObject") or self.spatial(e):
                raise DataspatiumError("%s is not an occurrence that takes a type" % label)
            try:
                applicable = ifcopenshell.util.type.get_applicable_types(e.is_a(), schema=schema)
            except Exception:
                applicable = []
            if t.is_a() not in applicable:
                raise DataspatiumError("%s takes a type of %s, not the %s %r" % (label, ", ".join(applicable) or "no class", t.is_a(), _ifc_text(t.Name)))
            if e.is_a("IfcDoor") or e.is_a("IfcWindow"):
                raise DataspatiumError("%s has its shape from its type: delete it and make it anew with create_opening and the type" % label)
            kind = self.edit_kind(e)
            if kind in ("wall", "slab"):
                self.op_edit_element({"id": e.id(), "type": t.id()})
                continue
            old = el.get_type(e)
            if old is not None and old.id() == t.id():
                continue
            if old is not None and old.RepresentationMaps and any(i.is_a("IfcMappedItem") for r in ((e.Representation.Representations if e.Representation else ()) or ()) for i in (r.Items or ())):
                raise DataspatiumError("%s has its shape from its type %r: delete it and make it anew with the type" % (label, _ifc_text(old.Name)))
            self.untype(e)
            rel = next(iter(getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()), None)
            if rel is None:
                import ifcopenshell.guid
                self.m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[e], RelatingType=t)
            else:
                rel.RelatedObjects = list(rel.RelatedObjects or ()) + [e]
            if getattr(e, "PredefinedType", None) is not None and getattr(t, "PredefinedType", None) not in (None, "NOTDEFINED"):
                e.PredefinedType = None
            self.touch(e)

    # -- another class for an element, in place (1.30.0, catalogue 1.26.0)
    # The predefined property sets (IfcPreDefinedPropertySet) that belong to doors and windows alone, by the classes they belong to.
    FILL_SETS = {"IfcDoorLiningProperties": ("IfcDoor", "IfcDoorType", "IfcDoorStyle"), "IfcDoorPanelProperties": ("IfcDoor", "IfcDoorType", "IfcDoorStyle"),
                 "IfcWindowLiningProperties": ("IfcWindow", "IfcWindowType", "IfcWindowStyle"), "IfcWindowPanelProperties": ("IfcWindow", "IfcWindowType", "IfcWindowStyle")}

    def op_define_type_from_element(self, op):
        """A type made from an element (Bonsai's conversion of an occurrence to a type; the course's section 058), with a ref: the
        class IFC gives the element's types (type_class_of), named name (null: the element's), with the element's PredefinedType
        (USERDEFINED with its ObjectType as the type's ElementType; a value the type's class lacks gives NOTDEFINED and a note).
        Its shape goes to the type: each representation of the element becomes a representation map of the type in the element's own
        coordinates, and the element, keeping its GlobalId and STEP id, maps it by an IfcMappedItem in an IfcShapeRepresentation
        MappedRepresentation of the same identifier and context. Its material goes to the type, the element's association moved; a
        material layer or profile set usage gives the type its set and stays the element's with the element's own shape, which IFC
        derives from them. The type relates the element by an IfcRelDefinesByType and carries the kind (OJT001), and in IFC4 and later
        it is declared to the project by the project's IfcRelDeclares (declare). Refused: an element typed already, an opening, a wall
        or slab of create_wall's or create_slab's form without layers, and a shape that is shared or maps one already."""
        import ifcopenshell.util.element as el
        e = self.entity(op.get("id"))
        label = "%s %s" % (e.is_a(), self.element_label(e))
        if not e.is_a("IfcElement") or e.is_a("IfcFeatureElement"):
            raise DataspatiumError("%s is not a building element: a type is made from an element, not from an opening, the spatial structure or a type" % label)
        old = el.get_type(e)
        if old is not None:
            raise DataspatiumError("%s has a type already, %s %r; change_type gives it another" % (label, old.is_a(), _ifc_text(old.Name) or ""))
        cls = self.type_class_of(e)
        name = str(op.get("name") or getattr(e, "Name", None) or "").strip()[:255]
        if not name:
            raise DataspatiumError("the type needs a name: give name, or name the element first")
        twin = next((t for t in self.m.by_type(cls) if str(t.Name or "").strip().lower() == name.lower()), None)
        if twin is not None:
            raise DataspatiumError("the model has an %s of the same name already (GlobalId %s, id %d); give the element that type with change_type, or choose another name"
                                   % (cls, twin.GlobalId, twin.id()))
        rels = [r for r in (getattr(e, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesMaterial")]
        material = rels[0].RelatingMaterial if rels else None
        usage = material if material is not None and (material.is_a("IfcMaterialLayerSetUsage") or material.is_a("IfcMaterialProfileSetUsage")) else None
        reps = list(e.Representation.Representations or ()) if getattr(e, "Representation", None) is not None else []
        if usage is None:
            if self.edit_kind(e) in ("wall", "slab", "roof slab"):
                raise DataspatiumError("%s keeps its own shape, which the app edits and IFC derives from material layers: give it a layered type with define_type and edit_element's type" % label)
            if not reps:
                raise DataspatiumError("%s has no shape of its own to give a type" % label)
            if len(getattr(e.Representation, "ShapeOfProduct", None) or ()) > 1:
                raise DataspatiumError("%s shares its shape with other elements" % label)
            for r in reps:
                if not r.is_a("IfcShapeRepresentation") or any(i.is_a("IfcMappedItem") for i in (r.Items or ())):
                    raise DataspatiumError("%s maps a shape already, or has a representation that is not a shape; its shape cannot become a type's" % label)
        value, values = getattr(e, "PredefinedType", None), _ifc_enum_items(self.check_class(cls))
        object_type = str(getattr(e, "ObjectType", None) or "").strip() if hasattr(e, "ObjectType") else ""
        if values is not None and (value not in values or (value == "USERDEFINED" and not object_type)):
            if value not in (None, "NOTDEFINED"):
                self.notes.append("type %s: %s is not a PredefinedType of %s in %s, so it is NOTDEFINED" % (name, value, cls, self.m.schema))
            value = "NOTDEFINED"
        # Made from here on: what is refused is refused above.
        t = self.root(cls, name)
        if values is not None:
            if value == "USERDEFINED":
                t.ElementType = object_type[:255]
            self.check_enum(t, value)
            t.PredefinedType = value
        self.fill_required(t, e)
        if usage is None and reps:
            maps, mapped = [], []
            for r in reps:
                m = self.m.createIfcRepresentationMap(self.axis3(0, 0, 0), r)
                maps.append(m)
                target = self.m.createIfcCartesianTransformationOperator3D(None, None, self.point(0, 0, 0), None, None)
                mapped.append(self.m.createIfcShapeRepresentation(r.ContextOfItems, r.RepresentationIdentifier, "MappedRepresentation",
                                                                  [self.m.createIfcMappedItem(m, target)]))
            e.Representation.Representations = mapped
            t.RepresentationMaps = maps
        if usage is not None:
            self.associate(t, usage.ForLayerSet if usage.is_a("IfcMaterialLayerSetUsage") else usage.ForProfileSet)
            self.note_once("%s keeps its own shape and its material usage, from which IFC derives it; type %s has its material set" % (label, name))
        elif material is not None:
            self.associate(t, material)
            for r in rels:
                if len(r.RelatedObjects) > 1:
                    r.RelatedObjects = [x for x in r.RelatedObjects if x.id() != e.id()]
                else:
                    self.m.remove(r)
        self.relate_type(e, t)
        self.declare(t)
        self.register(t)
        self.touch(e)

    def type_class_of(self, e):
        """The class of type IFC gives an element of e's class in the file's schema: its own name with Type when that is one of them
        (IfcFurnitureType for IfcFurniture), else the first (IfcDoorStyle for an IfcDoor in IFC2X3); refused when IFC gives none."""
        import ifcopenshell.util.type
        try:
            classes = list(ifcopenshell.util.type.get_applicable_types(e.is_a(), schema=getattr(self.m, "schema_identifier", None) or self.m.schema))
        except Exception:
            classes = []
        if not classes:
            raise DataspatiumError("IFC gives an %s no type in %s" % (e.is_a(), self.m.schema))
        return e.is_a() + "Type" if e.is_a() + "Type" in classes else classes[0]

    def fill_required(self, t, e):
        """A new type's attributes that its schema requires and that are still empty: an enumeration the element's attribute of the
        same name (such as a door's OperationType), else NOTDEFINED, else its first value; a boolean or logical false."""
        import ifcopenshell.util.attribute as at
        for a in self.check_class(t.is_a()).all_attributes():
            if a.optional() or getattr(t, a.name()) is not None:
                continue
            kind = at.get_primitive_type(a)
            if kind == "enum":
                items = list(at.get_enum_items(a))
                own = getattr(e, a.name(), None) if hasattr(e, a.name()) else None
                setattr(t, a.name(), own if own in items else "NOTDEFINED" if "NOTDEFINED" in items else items[0])
            elif kind in ("boolean", "logical"):
                setattr(t, a.name(), False)

    def declare(self, t):
        """Declare a type to the project by the project's IfcRelDeclares, made when it has none (IFC4 and later; IFC2X3 has none)."""
        import ifcopenshell.guid
        projects = self.m.by_type("IfcProject") if self.m.schema != "IFC2X3" else []
        if not projects:
            return
        rel = next(iter(getattr(projects[0], "Declares", None) or ()), None)
        if rel is None:
            self.m.create_entity("IfcRelDeclares", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingContext=projects[0], RelatedDefinitions=[t])
        else:
            rel.RelatedDefinitions = list(rel.RelatedDefinitions or ()) + [t]

    def op_change_class(self, op):
        """Elements given another class of IfcElement in place, keeping their STEP ids and GlobalIds, placement, representation,
        container or whole, material, classes and every other relationship (reclass). Only building elements change, and only
        into a concrete class of IfcElement: neither features such as openings nor the spatial structure. The type comes along as
        IFC 4.3 requires, since an occurrence takes only a type of its own class (the rule CorrectTypeAssigned of each class): a
        type of a class the new class takes stays; a type whose every occurrence the step names changes its class with them
        (keeping its ids); otherwise the step is refused, unless detach takes the elements off it (never one whose shape is its
        type's). predefined_type is checked against the new class's enumeration, on the type when the type changes with them, and
        object_type gives USERDEFINED its name. The standard sets of the old class that IFC does not apply to the new one are taken
        off (refit_sets): their properties go to the new class's set that has a property of the same name and kind, and the rest,
        and quantity sets, are left out with a note; sets of the model's own stay."""
        import ifcopenshell.util.element as el
        import ifcopenshell.util.type
        cls = str(op.get("ifc_class") or "").strip()
        if not cls:
            raise DataspatiumError("ifc_class is required: the class the elements become, such as IfcDoor")
        decl = self.check_class(cls)
        cls = decl.name()
        if not decl._is("IfcElement") or decl._is("IfcFeatureElement"):
            raise DataspatiumError("%s is not a building element: change_class gives elements another concrete class of IfcElement, "
                                   "neither an opening or another feature nor the spatial structure" % cls)
        predefined = str(op.get("predefined_type") or "").strip().upper() or None
        object_type = str(op.get("object_type") or "").strip()[:255] or None
        if object_type and predefined is None:
            predefined = "USERDEFINED"
        if object_type and predefined != "USERDEFINED":
            raise DataspatiumError("object_type names a user-defined type: it goes with predefined_type USERDEFINED or none")
        if predefined == "USERDEFINED" and not object_type:
            raise DataspatiumError("predefined_type USERDEFINED needs object_type, the name of the user-defined type")
        detach = op.get("detach")
        if detach not in (None, True, False):
            raise DataspatiumError("detach must be true, false or null")
        schema = getattr(self.m, "schema_identifier", None) or self.m.schema
        elements = list({e.id(): e for e in self.elements(op)}.values())
        ids = {e.id() for e in elements}
        try:
            type_classes = list(ifcopenshell.util.type.get_applicable_types(cls, schema=schema))
        except Exception:
            type_classes = []
        plan, follow = [], {}  # [(element, type or None, keep | follow | detach)], type id -> (type, its new class)
        for e in elements:
            label = "%s %s" % (e.is_a(), self.element_label(e))
            if self.spatial(e) or not e.is_a("IfcElement") or e.is_a("IfcFeatureElement"):
                raise DataspatiumError("%s is not a building element: change_class takes elements, neither openings or other features nor the spatial structure" % label)
            t = el.get_type(e)
            if t is None or any(t.is_a(c) for c in type_classes):
                plan.append((e, t, "keep"))
                continue
            others = [o for o in el.get_types(t) if o.id() not in ids]
            if not others and type_classes:
                follow[t.id()] = (t, type_classes[0])
                plan.append((e, t, "follow"))
                continue
            if not detach:
                why = ("%s takes no type" % cls if not type_classes else "its type %r types %d more elements that the step does not name (%s)"
                       % (_ifc_text(t.Name) or "", len(others), ", ".join("#%d" % o.id() for o in others[:10])))
                raise DataspatiumError("%s: %s, and an %s cannot keep a type of %s; name them all so that the type changes its class with them, or give detach true to take the element off its type"
                                       % (label, why, cls, t.is_a()))
            if self.mapped_from(e, t):
                raise DataspatiumError("%s has its shape from its type %r, so it cannot leave it: name every element of the type so that the type changes its class with them" % (label, _ifc_text(t.Name) or ""))
            plan.append((e, t, "detach"))
        if predefined is not None:
            for e, t, how in plan:
                target = self.schema_def().declaration_by_name(follow[t.id()][1]) if how == "follow" else decl
                self.class_value(target, predefined)
        gaps = [(decl, e) for e, _, _ in plan] + [(self.schema_def().declaration_by_name(c), t) for t, c in follow.values()]
        fills = {}
        for d, x in gaps:
            fills[x.id()] = self.class_fills(x, d)
        # The step is checked; now the model changes.
        for tid, (t, tcls) in list(follow.items()):
            t = self.reclass(t, tcls, fills[tid])
            follow[tid] = (t, tcls)
            if predefined is not None and hasattr(t, "PredefinedType") and _ifc_enum_items(self.schema_def().declaration_by_name(tcls)) is not None:
                t.PredefinedType = predefined
                if hasattr(t, "ElementType"):
                    t.ElementType = object_type if predefined == "USERDEFINED" else t.ElementType
            elif predefined is not None:
                self.note_once("%s has no PredefinedType in %s, so %s was left out" % (tcls, self.m.schema, predefined))
            self.refit_sets(t)
            self.touch(t)
        for e, t, how in plan:
            if how == "detach":
                self.leave_type(e, t)
            if e.is_a() != cls:
                e = self.reclass(e, cls, fills[e.id()])
            if predefined is not None and how != "follow":
                if _ifc_enum_items(decl) is None:
                    self.note_once("%s has no PredefinedType in %s, so %s was left out" % (cls, self.m.schema, predefined))
                else:
                    e.PredefinedType = predefined
                if predefined == "USERDEFINED":
                    e.ObjectType = object_type
            elif how == "follow" and predefined is not None and getattr(e, "PredefinedType", None) is not None:
                e.PredefinedType = None  # the type gives it (IFC: an occurrence's PredefinedType only when its type gives none)
            self.refit_sets(e)
            self.touch(e)

    def class_value(self, decl, value):
        """A PredefinedType checked against a class's enumeration, deprecated values refused; True when the class has one."""
        items = _ifc_enum_items(decl)
        if items is None:
            return False
        gone = DEPRECATED_VALUES.get(self.m.schema, {}).get(decl.name(), ())
        allowed = [i for i in items if i not in gone]
        if value not in allowed:
            raise DataspatiumError("%s is not a PredefinedType of %s in %s; it takes %s, or USERDEFINED with object_type"
                                   % (value, decl.name(), self.schema_def().name(), ", ".join(i for i in allowed if i != "USERDEFINED")))
        return True

    def class_fills(self, e, decl):
        """{attribute: value} that an instance of decl needs and e does not give: NOTDEFINED for a required enumeration whose value
        e lacks or the class does not take; a DataspatiumError for any other required attribute e cannot give."""
        import ifcopenshell.util.attribute as at
        info = e.get_info(recursive=False)
        out = {}
        for a in decl.all_attributes():
            if a.optional():
                continue
            value = info.get(a.name())
            enum = at.get_primitive_type(a) == "enum"
            items = list(at.get_enum_items(a)) if enum else ()
            if value is not None and (not enum or value in items):
                continue
            if enum and "NOTDEFINED" in items:
                out[a.name()] = "NOTDEFINED"
                continue
            raise DataspatiumError("%s #%d cannot become an %s: it requires %s, which the element does not have" % (e.is_a(), e.id(), decl.name(), a.name()))
        return out

    def reclass(self, e, cls, fills=None):
        """The instance e as one of class cls with the same STEP id: the attributes both classes have (an enumeration's value only
        when the new class takes it) and fills, and every reference to e, in its place in an ordered list too, to the new one. The
        refs of the change set follow. IfcOpenShell's reassign_class would change the type's other occurrences as well."""
        import ifcopenshell
        import ifcopenshell.util.attribute as at
        decl = self.schema_def().declaration_by_name(cls)
        old_id, old_class = e.id(), e.is_a()
        info = e.get_info(recursive=False)
        attrs = {}
        for a in decl.all_attributes():
            value = info.get(a.name())
            if value is None or (at.get_primitive_type(a) == "enum" and value not in at.get_enum_items(a)):
                continue
            attrs[a.name()] = value
        attrs.update(fills or {})
        held, seen = [], set()
        for inverse, index in self.m.get_inverse(e, allow_duplicate=True, with_attribute_indices=True):
            if (inverse.id(), index) in seen:
                continue
            seen.add((inverse.id(), index))
            value = inverse[index]
            if isinstance(value, tuple):
                held.append((inverse, index, list(value), [isinstance(x, ifcopenshell.entity_instance) and x.id() == old_id for x in value]))
            else:
                held.append((inverse, index, None, None))
        refs = []
        for k, v in self.refs.items():
            try:
                if v.id() == old_id:
                    refs.append(k)
            except Exception:
                continue  # deleted earlier in the change set
        self.m.remove(e)
        try:
            new = self.m.create_entity(cls, id=old_id, **attrs)
        except Exception as exc:
            new = self.m.create_entity(old_class, id=old_id, **{k: v for k, v in info.items() if k not in ("id", "type")})
            cls = None
            failure = exc
        for inverse, index, items, marks in held:
            inverse[index] = new if items is None else [new if m else x for x, m in zip(items, marks)]
        for k in refs:
            self.refs[k] = new
        for rec in self.created:
            if rec["id"] == old_id and cls is not None:
                rec["ifc_class"] = cls
        if cls is None:
            raise DataspatiumError("#%d could not become an %s: %s" % (old_id, decl.name(), failure))
        return new

    @staticmethod
    def mapped_from(e, t):
        """Whether an element's shape maps one of its type's representation maps."""
        maps = {m.id() for m in (getattr(t, "RepresentationMaps", None) or ())}
        reps = (e.Representation.Representations if getattr(e, "Representation", None) else ()) or ()
        return any(i.is_a("IfcMappedItem") and i.MappingSource.id() in maps for r in reps for i in (r.Items or ()))

    def leave_type(self, e, t):
        """An element taken off its type for change_class's detach: out of the type's IfcRelDefinesByType (which goes when it
        relates nothing more), the type's material its own when it has none, and a note naming the type's sets it no longer has."""
        import ifcopenshell.guid
        import ifcopenshell.util.element as el
        for rel in [r for r in (getattr(e, "IsTypedBy", None) or getattr(e, "IsDefinedBy", None) or ()) if r.is_a("IfcRelDefinesByType")]:
            rest = [o for o in (rel.RelatedObjects or ()) if o.id() != e.id()]
            if rest:
                rel.RelatedObjects = rest
            else:
                self.m.remove(rel)
        own = [r for r in (getattr(e, "HasAssociations", None) or ()) if r.is_a("IfcRelAssociatesMaterial")]
        material = el.get_material(t)
        if not own and material is not None:
            self.m.create_entity("IfcRelAssociatesMaterial", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=[e], RelatingMaterial=material)
        sets = sorted(str(p.Name) for p in (getattr(t, "HasPropertySets", None) or ()) if getattr(p, "Name", None))
        if sets:
            self.note_once("%s %s left its type %r and no longer has its sets %s" % (e.is_a(), self.element_label(e), _ifc_text(t.Name) or "", ", ".join(sets)))

    def own_sets(self, x):
        """The property and quantity sets an element or a type has of its own: [(set, the relationship or None for a type's)]."""
        if x.is_a("IfcTypeObject"):
            return [(p, None) for p in (x.HasPropertySets or ())]
        return [(r.RelatingPropertyDefinition, r) for r in (getattr(x, "IsDefinedBy", None) or ())
                if r.is_a("IfcRelDefinesByProperties") and hasattr(r.RelatingPropertyDefinition, "is_a")]

    def own_set(self, x, name):
        """The element's or type's own property set of the name, made its own when it shares it; a new one when it has none."""
        import ifcopenshell.api.pset
        for p, rel in self.own_sets(x):
            if p.is_a("IfcPropertySet") and str(p.Name or "") == name:
                if rel is not None and len(rel.RelatedObjects or ()) > 1:
                    p = ifcopenshell.api.pset.unshare_pset(self.m, products=[x], pset=p)[0]
                return p
        return ifcopenshell.api.pset.add_pset(self.m, product=x, name=name)

    @staticmethod
    def property_fits(prop, template):
        """Whether a property can stand as the template's property of its name: the same kind, and for a single value the template's
        measure, for an enumerated value values of its enumeration."""
        kind = str(template.TemplateType or "P_SINGLEVALUE")
        if prop.is_a("IfcPropertySingleValue"):
            value = prop.NominalValue
            return kind == "P_SINGLEVALUE" and (value is None or not template.PrimaryMeasureType or value.is_a() == str(template.PrimaryMeasureType))
        if prop.is_a("IfcPropertyEnumeratedValue"):
            items = {str(getattr(v, "wrappedValue", v)) for v in ((template.Enumerators.EnumerationValues or ()) if template.Enumerators else ())}
            return kind == "P_ENUMERATEDVALUE" and all(str(getattr(v, "wrappedValue", v)) in items for v in (prop.EnumerationValues or ()))
        return False

    def refit_sets(self, x):
        """change_class's sets: an element's or type's own standard sets (IfcOpenShell's templates of the file's schema) that IFC
        does not apply to its new class and PredefinedType are taken off. A property goes to the set IFC applies to the new class
        that has a property of the same name, kind and measure (a common set's to a common set), when exactly one has; the rest and
        quantity sets are left out, with a note that names them and their values. Sets of the model's own and sets IFC does not know
        stay; so do a door's and a window's lining and panel properties on a door or window."""
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        import ifcopenshell.util.pset
        schema = getattr(self.m, "schema_identifier", None) or self.m.schema
        known = _cs_pset_templates(schema)
        try:
            library = ifcopenshell.util.pset.get_template(schema)
            applicable = library.get_applicable(x.is_a(), str(el.get_predefined_type(x) or ""), schema=self.m.schema)
        except Exception:
            return
        names = {str(t.Name) for t in applicable}
        label = "%s %s" % (x.is_a(), self.element_label(x))
        for p, rel in self.own_sets(x):
            if p.is_a("IfcPreDefinedPropertySet"):
                classes = self.FILL_SETS.get(p.is_a())
                if classes and not any(x.is_a(c) for c in classes if _ifc_declaration(self.schema_def(), c) is not None):
                    self.note_once("%s: its %s, which only a door or a window has, was left out" % (label, p.is_a()))
                    ifcopenshell.api.pset.remove_pset(self.m, product=x, pset=p)
                continue
            name = str(getattr(p, "Name", None) or "")
            template = known.get(name.lower())
            if template is None or str(template.Name) in names:
                continue
            if rel is not None and len(rel.RelatedObjects or ()) > 1:
                p = ifcopenshell.api.pset.unshare_pset(self.m, products=[x], pset=p)[0]
            if p.is_a("IfcElementQuantity"):
                self.note_once("%s: %s is not a quantity set of %s, so it was left out" % (label, name, x.is_a()))
                ifcopenshell.api.pset.remove_pset(self.m, product=x, pset=p)
                continue
            moved, dropped = {}, []
            for prop in list(p.HasProperties or ()) if p.is_a("IfcPropertySet") else ():
                key = str(prop.Name)
                hits = [t for t in applicable if str(t.Name).startswith("Pset_") and (not name.endswith("Common") or str(t.Name).endswith("Common"))
                        and any(str(q.Name) == key and self.property_fits(prop, q) for q in (t.HasPropertyTemplates or ()))]
                target = str(hits[0].Name) if len(hits) == 1 else None
                dest = self.own_set(x, target) if target else None
                if dest is None or any(str(q.Name) == key for q in (dest.HasProperties or ())):
                    dropped.append("%s=%s" % (key, self.property_text(prop)))
                    continue
                p.HasProperties = [q for q in (p.HasProperties or ()) if q.id() != prop.id()]
                dest.HasProperties = list(dest.HasProperties or ()) + [prop]
                moved.setdefault(target, []).append(key)
            ifcopenshell.api.pset.remove_pset(self.m, product=x, pset=p)
            said = ["%s moved to %s" % (", ".join(keys), target) for target, keys in moved.items()]
            if dropped:
                said.append("%s left out, since IFC has no place for %s on an %s" % (", ".join(dropped), "it" if len(dropped) == 1 else "them", x.is_a()))
            self.note_once("%s: %s is not a set of %s%s" % (label, name, x.is_a(), ": " + "; ".join(said) if said else ""))

    @staticmethod
    def property_text(prop):
        """A property's value as a note writes it."""
        if prop.is_a("IfcPropertySingleValue"):
            value = getattr(prop.NominalValue, "wrappedValue", None)
        elif prop.is_a("IfcPropertyEnumeratedValue"):
            value = "/".join(str(getattr(v, "wrappedValue", v)) for v in (prop.EnumerationValues or ()))
        else:
            value = prop.is_a()
        return repr(value) if isinstance(value, str) and prop.is_a("IfcPropertySingleValue") else str(value)

    def op_purge_unused(self, op):
        """What nothing uses removed (see the class's notes); the person confirms it, as delete_elements."""
        import ifcopenshell.api.material
        import ifcopenshell.api.root
        if op.get("confirm") is not True:
            raise DataspatiumError("purging needs confirm: true, which the person gives")
        counts = {"types": 0, "material sets": 0, "materials": 0, "profiles": 0}
        ports, empty = self.purge_ports_and_relations()  # first (1.36.0), so that a type whose relationship was empty has no occurrence

        def declared(x):
            return any(r.RelatingContext.is_a("IfcProjectLibrary") for r in (getattr(x, "HasContext", None) or ()))

        for t in list(self.m.by_type("IfcTypeObject")):
            if any(rel.RelatedObjects for rel in (getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ())) or declared(t):
                continue
            self.deleted.append(self.record(t))
            self.changed.pop(t.id(), None)
            for rel in list(getattr(t, "HasAssociations", None) or ()):
                if rel.is_a("IfcRelAssociatesLibrary"):
                    ref = rel.RelatingLibrary
                    rest = [x for x in rel.RelatedObjects if x != t]
                    if rest:
                        rel.RelatedObjects = rest
                    else:
                        self.m.remove(rel)
                    if ref.is_a("IfcLibraryReference"):
                        self.drop_unused(ref)
            ifcopenshell.api.root.remove_product(self.m, product=t)
            counts["types"] += 1
        sets = ("IfcMaterialLayerSet", "IfcMaterialProfileSet", "IfcMaterialConstituentSet", "IfcMaterialList")
        own = ("IfcMaterialLayer", "IfcMaterialProfile", "IfcMaterialConstituent", "IfcMaterialProperties", "IfcMaterialDefinitionRepresentation", "IfcExternalReferenceRelationship")

        for cls in sets:
            try:
                found = list(self.m.by_type(cls))
            except RuntimeError:  # IFC2X3 has no IfcMaterialProfileSet nor IfcMaterialConstituentSet
                continue
            for x in found:
                if self.m.get_inverse(x) and any(not any(i.is_a(k) for k in own) for i in self.m.get_inverse(x)):
                    continue
                if cls == "IfcMaterialList":
                    self.m.remove(x)
                else:
                    ifcopenshell.api.material.remove_material_set(self.m, material=x)
                counts["material sets"] += 1
        for x in list(self.m.by_type("IfcMaterial")):
            if any(not any(i.is_a(k) for k in own) for i in self.m.get_inverse(x)):
                continue
            if any(i.is_a(k) for i in self.m.get_inverse(x) for k in ("IfcMaterialLayer", "IfcMaterialProfile", "IfcMaterialConstituent")):
                continue
            ifcopenshell.api.material.remove_material(self.m, material=x)
            counts["materials"] += 1
        for x in list(self.m.by_type("IfcProfileDef")):
            if not self.m.get_total_inverses(x):
                self.m.remove(x)
                counts["profiles"] += 1
        self.notes.append("purge_unused removed %d types, %d material sets, %d materials and %d profiles"
                          % (counts["types"], counts["material sets"], counts["materials"], counts["profiles"])
                          + (", and %d distribution ports and %d relationships without objects" % (ports, empty) if ports or empty else ""))

    # The relationships purge_unused removes when they relate no object (1.36.0), with the attribute that holds the objects.
    EMPTY_RELATIONS = (("IfcRelNests", "RelatedObjects"), ("IfcRelAggregates", "RelatedObjects"),
                       ("IfcRelContainedInSpatialStructure", "RelatedElements"), ("IfcRelDefinesByType", "RelatedObjects"),
                       ("IfcRelDefinesByProperties", "RelatedObjects"), ("IfcRelAssociates", "RelatedObjects"))

    def purge_ports_and_relations(self):
        """purge_unused's first part (1.36.0): distribution ports that nothing nests (IfcRelNests), connects to another port
        (IfcRelConnectsPorts) or to an element (IfcRelConnectsPortToElement), removed with their placement, shape and property sets,
        each listed as deleted; then the relationships of EMPTY_RELATIONS that relate no object, such as a program leaves when it
        deletes what they related, and the property set an empty IfcRelDefinesByProperties held when nothing else has it. Returns
        (ports, relationships) removed."""
        import ifcopenshell.api.root
        ports = 0
        for p in list(self.m.by_type("IfcDistributionPort")):
            if any(r.is_a(k) for r in self.m.get_inverse(p) for k in ("IfcRelNests", "IfcRelConnectsPorts", "IfcRelConnectsPortToElement")):
                continue
            self.deleted.append(self.record(p))
            self.changed.pop(p.id(), None)
            ifcopenshell.api.root.remove_product(self.m, product=p)
            ports += 1
        empty, held = 0, {}
        for cls, attribute in self.EMPTY_RELATIONS:
            for rel in list(self.m.by_type(cls)):
                if getattr(rel, attribute, None):
                    continue
                if rel.is_a("IfcRelDefinesByProperties"):
                    d = rel.RelatingPropertyDefinition
                    held.update((p.id(), p) for p in (d if isinstance(d, (list, tuple)) else [d]) if p is not None)
                self.remove_relation(rel)
                empty += 1
        for pset in held.values():  # once no empty relationship is left to read, so that none is read once it is removed
            if not self.pset_used(pset):
                self.drop_pset(pset)
        return ports, empty

    def remove_relation(self, rel):
        """A relationship removed, and its owner history when nothing else has it (never the change set's own)."""
        history = getattr(rel, "OwnerHistory", None)
        self.m.remove(rel)
        self.drop_history(history)

    def drop_history(self, history):
        """An owner history nothing has any more removed with what only it uses (its user, application, people and organisations),
        unless it is the change set's own (self.owner)."""
        if history is not None and history != self.owner and not self.m.get_total_inverses(history):
            import ifcopenshell.util.element
            ifcopenshell.util.element.remove_deep2(self.m, history, do_not_delete={self.owner} if self.owner is not None else set())

    def pset_used(self, pset):
        """Whether an object or a type still has the property set (an IfcRelDefinesByProperties relating objects, a type's
        HasPropertySets)."""
        for x in self.m.get_inverse(pset):
            if x.is_a("IfcRelDefinesByProperties") and x.RelatedObjects:
                return True
            if x.is_a("IfcTypeObject") and pset in (x.HasPropertySets or ()):
                return True
        return False

    def drop_pset(self, pset):
        """A property set (or quantity set) nothing has any more removed with its properties (those no other set has), taken out of
        the IfcRelDefinesByTemplate that related it to its template (removed when it relates nothing else), and its owner history
        when nothing else has it. The template itself stays: it is the project's definition."""
        import ifcopenshell.util.element
        for x in list(self.m.get_inverse(pset)):
            if x.is_a("IfcRelDefinesByTemplate"):
                rest = [p for p in x.RelatedPropertySets if p != pset]
                if rest:
                    x.RelatedPropertySets = rest
                else:
                    self.remove_relation(x)
            elif x.is_a("IfcRelDefinesByProperties"):
                d = x.RelatingPropertyDefinition
                rest = [p for p in d if p != pset] if isinstance(d, (list, tuple)) else []
                if rest:
                    x.RelatingPropertyDefinition = rest
                else:
                    self.remove_relation(x)
            elif x.is_a("IfcTypeObject"):
                x.HasPropertySets = [p for p in (x.HasPropertySets or ()) if p != pset] or None
        if not self.m.get_total_inverses(pset):
            ifcopenshell.util.element.remove_deep2(self.m, pset, do_not_delete={self.owner} if self.owner is not None else set())

    # -- tidying what another program wrote (1.36.0, catalogue 1.32.0; phase K8: the faults the course's Bonsai files showed)
    MAX_PSETS = 50  # remove_psets' names in one step

    def op_remove_psets(self, op):
        """Property sets (and quantity sets) of the names given taken off objects and types, such as a program's own set once what it
        held is written the standard's way (BBIM_Array, EPset_Status): from the objects and types of ids, or with ids null from every
        object and type that has one. A set that no other object or type has goes with its properties (drop_pset); one shared with
        others stays theirs. A standard set (Pset_, Qto_) is taken only off the objects named, never off the whole model at once. The
        person confirms it, as delete_elements. The objects are changed, and a note gives the counts."""
        if op.get("confirm") is not True:
            raise DataspatiumError("removing property sets needs confirm: true, which the person gives")
        names = op.get("psets")
        if not isinstance(names, (list, tuple)) or not names or len(names) > self.MAX_PSETS:
            raise DataspatiumError("psets must be a list of 1 to %d names of property sets" % self.MAX_PSETS)
        if any(not isinstance(n, str) or not n.strip() or len(n) > self.IFC_TEXT for n in names):
            raise DataspatiumError("each name in psets is a text of 1 to %d characters" % self.IFC_TEXT)
        wanted = {n.strip() for n in names}
        objects = None
        if op.get("ids") is not None:
            objects = self.elements(op)
            for e in objects:
                if not e.is_a("IfcObjectDefinition"):
                    raise DataspatiumError("#%d is an %s: property sets are taken off objects and types" % (e.id(), e.is_a()))
        else:
            standard = sorted(n for n in wanted if n.startswith(("Pset_", "Qto_")))
            if standard:
                raise DataspatiumError("%s %s buildingSMART's standard; name the objects to take it off in ids, never the whole model at once"
                                       % (", ".join(standard), "is" if len(standard) == 1 else "are"))
        found, owners = {}, {}
        for pset in self.m.by_type("IfcPropertySetDefinition"):
            if str(getattr(pset, "Name", None) or "") not in wanted:
                continue
            for x in self.m.get_inverse(pset):
                holders = list(x.RelatedObjects or ()) if x.is_a("IfcRelDefinesByProperties") else [x] if x.is_a("IfcTypeObject") and pset in (x.HasPropertySets or ()) else []
                for o in holders:
                    if objects is None or o in objects:
                        found[pset.id()] = pset
                        owners.setdefault(pset.id(), {})[o.id()] = o
        if not found:
            raise DataspatiumError("no %s has a property set named %s" % ("object" if objects is None else "object of ids", ", ".join(sorted(wanted))))
        removed = 0
        changed = {}
        for pid, pset in found.items():
            gone = owners[pid]
            for x in list(self.m.get_inverse(pset)):
                if x.is_a("IfcTypeObject") and x.id() in gone:
                    x.HasPropertySets = [p for p in (x.HasPropertySets or ()) if p != pset] or None
                elif x.is_a("IfcRelDefinesByProperties") and any(o.id() in gone for o in x.RelatedObjects or ()):
                    keep = [o for o in x.RelatedObjects if o.id() not in gone]
                    taken = [o for o in x.RelatedObjects if o.id() in gone]
                    d = x.RelatingPropertyDefinition
                    others = [p for p in d if p != pset] if isinstance(d, (list, tuple)) else []
                    if keep:
                        x.RelatedObjects = keep
                        if others:  # the objects taken off keep the other sets of the relationship's set of sets
                            import ifcopenshell.guid
                            self.m.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner,
                                                 RelatedObjects=taken, RelatingPropertyDefinition=others)
                    elif others:
                        x.RelatingPropertyDefinition = others
                    else:
                        self.remove_relation(x)
            changed.update(gone)
            if not self.pset_used(pset):
                self.drop_pset(pset)
                removed += 1
        for o in changed.values():
            self.touch(o)
        self.notes.append("remove_psets took %s off %d objects and types and removed %d sets that nothing else had"
                          % (", ".join(sorted(wanted)), len(changed), removed))

    # The classes of the owner histories, from what refers to nothing of them to what refers to the others, in the order
    # tidy_owner_history merges them, so that what they refer to is merged first.
    OWNER_MERGE = ("IfcActorRole", "IfcAddress", "IfcOrganization", "IfcPerson", "IfcPersonAndOrganization", "IfcApplication", "IfcOwnerHistory")
    ANONYMOUS = ("user", "User")  # an anonymised person's Identification and FamilyName: the neutral user of stamp_history (neutral_user)

    def op_tidy_owner_history(self, op):
        """The owner histories and what they name made one of each (1.36.0): IfcActorRole, IfcAddress, IfcOrganization, IfcPerson,
        IfcPersonAndOrganization, IfcApplication and IfcOwnerHistory instances that are alike in every attribute (what they refer to
        merged first, owner_key) become the first of them, as a program that writes a new history for every change leaves thousands
        of the same. Applications that share an identifier and a version, or a full name and a version, are one application, as IFC's
        rules UR1 and UR2 of IfcApplication make them; one that shares only its identifier, with another version, is identified with
        its version too ("Bonsai 0.8.1"), as history_application identifies the change set's own. An owner history is kept for each
        change, its user, application, dates and action, since they are the model's record of who changed what and when: only alike
        ones merge, and none is taken off an object (IFC4's OwnerHistory is optional, but dropping it would lose that record). With
        anonymise every person becomes the neutral user the core writes itself (Identification "user", FamilyName "User", no other
        names), which IfcPerson's rule IdentifiablePerson takes, and loses its addresses (telephone, e-mail, post), so that the
        persons merge into one; organisations stay as they are. Last, what of these nothing refers to any more is removed. The person
        confirms it. A note gives the counts."""
        if op.get("confirm") is not True:
            raise DataspatiumError("tidying the owner histories needs confirm: true, which the person gives")
        anonymise = op.get("anonymise")
        if anonymise is not None and not isinstance(anonymise, bool):
            raise DataspatiumError("anonymise must be true or false")
        before = {c: len(self.m.by_type(c)) for c in ("IfcOwnerHistory", "IfcApplication", "IfcPerson", "IfcOrganization")}
        people = addresses = 0
        if anonymise:
            people, addresses = self.anonymise_people()
        for cls in self.OWNER_MERGE:
            if cls == "IfcApplication":
                self.merge_applications()
            self.merge_alike(cls)
        self.drop_unowned()
        after = {c: len(self.m.by_type(c)) for c in before}
        self.notes.append("tidy_owner_history kept %d of %d owner histories, %d of %d applications, %d of %d persons and %d of %d organisations%s"
                          % (after["IfcOwnerHistory"], before["IfcOwnerHistory"], after["IfcApplication"], before["IfcApplication"],
                             after["IfcPerson"], before["IfcPerson"], after["IfcOrganization"], before["IfcOrganization"],
                             "; it anonymised %d persons and removed %d of their addresses" % (people, addresses) if anonymise else ""))

    def anonymise_people(self):
        """Every IfcPerson as the neutral user (ANONYMOUS): Identification (Id in IFC2X3) and FamilyName those of the neutral user, its
        other names and titles none, its addresses taken off and removed when nothing else has them. Returns (persons, addresses)."""
        people = addresses = 0
        for p in self.m.by_type("IfcPerson"):
            gone = list(p.Addresses or ())
            p[0], p.FamilyName = self.ANONYMOUS
            for attribute in ("GivenName", "MiddleNames", "PrefixTitles", "SuffixTitles", "Addresses"):
                setattr(p, attribute, None)
            for a in gone:
                if not self.m.get_total_inverses(a):
                    self.m.remove(a)
                    addresses += 1
            people += 1
        return people, addresses

    def owner_key(self, x):
        """What makes an instance of OWNER_MERGE the same as another: its class and every attribute, an instance it refers to by its
        id (merged before it), a list by its items."""
        def plain(v):
            if isinstance(v, (list, tuple)):
                return tuple(plain(y) for y in v)
            if hasattr(v, "is_a") and hasattr(v, "id"):
                return ("#", v.id())
            return v
        return (x.is_a(),) + tuple(plain(v) for v in x)

    def merge_into(self, old, new):
        """Every reference to old made to new, and old removed (an owner history's, a person's, an application's)."""
        def same(y):
            return hasattr(y, "is_a") and y == old
        for inverse in self.m.get_inverse(old):
            for i, v in enumerate(inverse):
                if isinstance(v, (list, tuple)) and any(same(y) for y in v):
                    out = []
                    for y in v:  # a set (an organisation's roles, say) holds new once
                        y = new if same(y) else y
                        if not (hasattr(y, "is_a") and any(hasattr(z, "is_a") and z == y for z in out)):
                            out.append(y)
                    inverse[i] = out
                elif same(v):
                    inverse[i] = new
        if self.owner is not None and old == self.owner:
            self.owner = new
        self.m.remove(old)

    def merge_alike(self, cls):
        """The instances of cls (with its subtypes) alike in every attribute (owner_key) merged into the first of them."""
        first = {}
        for x in sorted(self.m.by_type(cls), key=lambda e: e.id()):
            key = self.owner_key(x)
            if key in first:
                self.merge_into(x, first[key])
            else:
                first[key] = x

    def merge_applications(self):
        """IfcApplication's rules made to hold: applications of the same identifier and version, or of the same full name and version,
        merged into the first (UR1, UR2); then each further one of an identifier, with another version, identified as "<identifier>
        <version>" (as history_application identifies the change set's own)."""
        apps = sorted(self.m.by_type("IfcApplication"), key=lambda e: e.id())
        by_id, by_name, kept = {}, {}, []
        for a in apps:
            one = by_id.get((a.ApplicationIdentifier, a.Version)) or by_name.get((a.ApplicationFullName, a.Version))
            if one is not None:
                self.merge_into(a, one)
                continue
            by_id[(a.ApplicationIdentifier, a.Version)] = by_name[(a.ApplicationFullName, a.Version)] = a
            kept.append(a)
        taken = set()
        for a in kept:
            identifier = a.ApplicationIdentifier
            if identifier in taken:
                identifier = ("%s %s" % (identifier, a.Version))[:self.HISTORY_TEXT]
                n = 2
                while identifier in taken:
                    identifier = ("%s %s (%d)" % (a.ApplicationIdentifier, a.Version, n))[:self.HISTORY_TEXT]
                    n += 1
                a.ApplicationIdentifier = identifier
            taken.add(identifier)

    def drop_unowned(self):
        """What of OWNER_MERGE nothing refers to any more removed, from the owner histories down, but never the change set's own
        history (self.owner)."""
        for cls in reversed(self.OWNER_MERGE):
            for x in list(self.m.by_type(cls)):
                if x != self.owner and not self.m.get_total_inverses(x):
                    self.m.remove(x)

    def op_tidy_relations(self, op):
        """The spatial relationships made as IFC prescribes them (1.36.0): a part of a whole (IfcRelAggregates, its whole an element,
        such as a stair's flight or an assembly's member) is in its storey through its whole alone, so it is taken out of a spatial
        container of its own (IfcRelContainedInSpatialStructure, removed when it contains nothing else); a whole that is in none, and
        is no part itself, is contained where its first such part was. A reference to a structure (IfcRelReferencedInSpatialStructure)
        stays. The person confirms it. The parts and wholes are changed, and a note gives the count."""
        import ifcopenshell.api.spatial
        if op.get("confirm") is not True:
            raise DataspatiumError("tidying the relationships needs confirm: true, which the person gives")
        parts = 0
        for rel in sorted(self.m.by_type("IfcRelAggregates"), key=lambda r: r.id()):
            whole = rel.RelatingObject
            if whole is None or not whole.is_a("IfcElement"):
                continue
            for part in rel.RelatedObjects or ():
                held = [r for r in (getattr(part, "ContainedInStructure", None) or ()) if r.is_a("IfcRelContainedInSpatialStructure")]
                if not part.is_a("IfcElement") or not held:
                    continue
                structure = held[0].RelatingStructure
                for r in held:
                    rest = [x for x in r.RelatedElements if x != part]
                    if rest:
                        r.RelatedElements = rest
                    else:
                        self.remove_relation(r)
                if not getattr(whole, "ContainedInStructure", None) and not getattr(whole, "Decomposes", None):
                    ifcopenshell.api.spatial.assign_container(self.m, products=[whole], relating_structure=structure)
                    self.touch(whole)
                self.touch(part)
                parts += 1
        self.notes.append("tidy_relations took %d parts out of a spatial container of their own; their wholes hold them" % parts)

    def op_create_element(self, op):
        """A building element of ELEMENT_CLASSES with a ref: its class (element_class), PredefinedType and ObjectType checked against
        the schema (element_predefined), a SweptSolid body (element_body) placed at `at` and z in the storey's plane, turned by
        rotation (element_placement), and contained in the storey, or for a part (part_of) aggregated in its whole and on the whole's
        storey, never both; a covering with a host is, in IFC4 and later, a part of that element (IfcRelAggregates) or contained in
        that space, and only in IFC2X3 gets IfcRelCoversBldgElements or IfcRelCoversSpaces (cover); and a type gets its
        IfcRelDefinesByType (relate_type). IfcStair goes to create_stair, IfcRamp to create_ramp, IfcCurtainWall to
        create_curtain_wall."""
        import ifcopenshell.api.aggregate
        cls = self.element_class(op.get("ifc_class"))
        if op.get("ramp") is not None and cls != "IfcRamp":
            raise DataspatiumError("ramp is for IfcRamp; %s takes %s" % (cls, "stair" if cls == "IfcStair" else "curtain" if cls == "IfcCurtainWall" else "shape"))
        if cls == "IfcStair":
            return self.create_stair(op)
        if cls == "IfcRamp":
            return self.create_ramp(op)
        if cls == "IfcCurtainWall":
            return self.create_curtain_wall(op)
        if op.get("railing") is not None:
            if cls != "IfcRailing":
                raise DataspatiumError("railing is for IfcRailing; %s takes shape" % cls)
            return self.create_railing(op)
        if op.get("stair") is not None:
            raise DataspatiumError("stair is for IfcStair; %s takes shape" % cls)
        shape = self.element_shape(op.get("shape"))
        whole, storey = self.element_storey(op)
        typ = self.element_type(op, cls)
        depth = shape["depth"]
        layers = self.type_layers(typ) if typ is not None and cls == "IfcCovering" else None
        if layers is not None:
            total = round(sum(float(x.LayerThickness or 0.0) for x in layers.MaterialLayers or ()) * self.scale, 9)
            if depth is not None and abs(depth - total) > 0.0005:
                raise DataspatiumError("depth %g m differs from the %g m of the layers of type %r; leave depth null" % (depth, total, _ifc_text(typ.Name)))
            depth = total
        if depth is None or depth <= 0:
            raise DataspatiumError("shape.depth is required (metres)")
        if op.get("host") not in (None, "") and cls != "IfcCovering":
            raise DataspatiumError("host is for IfcCovering: the element or space it covers; a part of a whole is part_of")
        e = self.root(cls, str(op.get("name") or "").strip()[:255] or cls[3:])
        object_type = str(op.get("object_type") or "").strip()[:255]
        if object_type:
            e.ObjectType = object_type
        self.element_predefined(e, typ, op.get("predefined_type"))
        e.ObjectPlacement = self.element_placement(op, shape, storey, whole)
        profiles = self.type_material(typ, "IfcMaterialProfileSet") if typ is not None and self.m.schema != "IFC2X3" else None
        if shape["profile"] == "type":
            if profiles is None or len(profiles.MaterialProfiles or ()) != 1 or profiles.MaterialProfiles[0].Profile is None:
                raise DataspatiumError("shape.profile type takes the profile of a column or beam type with one; this element's type has none, so give its shape")
            e.Representation = self.element_body(shape, depth, profiles.MaterialProfiles[0].Profile)
        else:  # a shape of its own, also for a type with a profile (a library's types often have one)
            e.Representation = self.element_body(shape, depth)
        if whole is not None:
            ifcopenshell.api.aggregate.assign_object(self.m, products=[e], relating_object=whole)
            self.touch(whole)
        else:
            self.contain(e, storey)
        self.cover(op.get("host"), e)
        self.register(e, storey)
        if typ is not None:
            self.relate_type(e, typ)
        if shape["profile"] == "type":
            self.associate(e, self.m.create_entity("IfcMaterialProfileSetUsage", ForProfileSet=profiles, CardinalPoint=5))
            self.profile_axis(e, shape["along"], depth)

    def profile_axis(self, e, along, depth):
        """The 'Axis' (Curve3D) IFC4.3 asks of an element with an IfcMaterialProfileSetUsage, beside its body: the line its profile's
        centre is extruded along (CardinalPoint 5), up from its placement or along its x."""
        end = self.point(0.0, 0.0, self.u(depth)) if along == "z" else self.point(self.u(depth), 0.0, 0.0)
        line = self.m.createIfcPolyline([self.point(0.0, 0.0, 0.0), end])
        rep = e.Representation
        rep.Representations = list(rep.Representations) + [self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve3D", [line])]

    def element_class(self, value):
        """The class create_element writes, checked against the file's schema: IfcFurniture and IfcFurnishingElement are IfcFurniture
        in IFC4 and later and IfcFurnishingElement in IFC2X3; a class the schema lacks (IfcChimney in IFC2X3) is an error."""
        name = str(value or "").strip()
        cls = next((c for c in self.ELEMENT_CLASSES if c.lower() == name.lower()), None)
        if cls is None:
            raise DataspatiumError("ifc_class must be one of %s; walls, slabs, roofs, openings with their doors and windows, and spaces have tools of their own"
                                   % ", ".join(self.ELEMENT_CLASSES))
        if cls in ("IfcFurniture", "IfcFurnishingElement"):
            cls = "IfcFurnishingElement" if self.m.schema == "IFC2X3" else "IfcFurniture"
            if cls.lower() != name.lower():
                self.notes.append("%s is written as %s in %s" % (name, cls, self.m.schema))
        try:
            self.check_class(cls)
        except DataspatiumError as exc:
            raise DataspatiumError("%s; create_element cannot make it in this file's schema, so leave it out or ask the person" % exc)
        return cls

    def element_shape(self, shape):
        """create_element's shape, checked: {profile, x, y, radius, outline, depth, along} in metres, depth None when not given."""
        if not isinstance(shape, dict):
            raise DataspatiumError("shape must be {profile, x, y, radius, outline, depth, along}")
        profile = str(shape.get("profile") or "").strip().lower()
        along = str(shape.get("along") or "z").strip().lower()
        if along not in ("z", "x"):
            raise DataspatiumError("shape.along must be z (standing, extruded up) or x (lying, extruded along the rotation)")
        out = {"profile": profile, "along": along, "depth": None if shape.get("depth") is None else _cs_num(shape, "depth", positive=True)}
        if out["depth"] is not None and out["depth"] > self.MAX_DEPTH:
            raise DataspatiumError("shape.depth is at most %g m" % self.MAX_DEPTH)
        if profile == "rectangle":
            out.update(x=_cs_num(shape, "x", positive=True), y=_cs_num(shape, "y", positive=True))
        elif profile == "circle":
            out.update(radius=_cs_num(shape, "radius", positive=True))
        elif profile in self.SECTIONS:
            out.update(self.element_section(shape, profile))
        elif profile == "type":
            pass  # the type's profile (create_element, type_profile_set)
        elif profile == "polygon":
            if along != "z":
                raise DataspatiumError("a polygon is an outline in the plan, so shape.along must be z")
            outline = shape.get("outline")
            if not isinstance(outline, (list, tuple)) or len(outline) < 3 or len(outline) > self.MAX_OUTLINE:
                raise DataspatiumError("shape.outline must be three to %d [x, y] corners in metres" % self.MAX_OUTLINE)
            out.update(outline=[_cs_xy(p, "shape.outline") for p in outline])
        else:
            raise DataspatiumError("shape.profile must be rectangle, circle, polygon, i, l, u, t, rectangle_hollow, circle_hollow or type")
        return out

    SECTIONS = ("i", "l", "u", "t", "rectangle_hollow", "circle_hollow")

    def element_section(self, shape, profile):
        """The sizes of a profile section of create_element's shape, in metres, checked so that IFC's parameterized profile is
        whole: x, y (radius for a round tube), wall, flange for I, U and T, fillet or None, and section, the designation or None."""
        g = lambda key: None if shape.get(key) is None else _cs_num(shape, key, positive=True)
        out = {"wall": _cs_num(shape, "wall", positive=True), "flange": None, "fillet": g("fillet"),
               "section": str(shape.get("section") or "").strip()[:60] or None}
        wall, fillet = out["wall"], out["fillet"]
        if profile == "circle_hollow":
            out["radius"] = _cs_num(shape, "radius", positive=True)
            if wall >= out["radius"]:
                raise DataspatiumError("shape.wall %g m must be less than the radius %g m" % (wall, out["radius"]))
            if fillet is not None:
                raise DataspatiumError("a round tube has no fillet; leave shape.fillet null")
            return out
        x, y = _cs_num(shape, "x", positive=True), _cs_num(shape, "y", positive=True)
        out.update(x=x, y=y)
        if profile in ("i", "u", "t"):
            flange = out["flange"] = _cs_num(shape, "flange", positive=True)
            flanges = 1 if profile == "t" else 2
            if flanges * flange >= y:
                raise DataspatiumError("shape.flange %g m is too thick for the depth y %g m" % (flange, y))
            if wall >= x:
                raise DataspatiumError("shape.wall (the web) %g m must be less than the width x %g m" % (wall, x))
            room = min((x - wall) / (1.0 if profile == "u" else 2.0), (y - flanges * flange) / 2.0)
        elif profile == "l":
            if shape.get("flange") is not None:
                raise DataspatiumError("an L shape has one thickness, wall; leave shape.flange null")
            if wall >= min(x, y):
                raise DataspatiumError("shape.wall %g m must be less than both legs, %g and %g m" % (wall, x, y))
            room = min(x, y) - wall
        else:  # rectangle_hollow
            if shape.get("flange") is not None:
                raise DataspatiumError("a tube has one thickness, wall; leave shape.flange null")
            if 2 * wall >= min(x, y):
                raise DataspatiumError("shape.wall %g m leaves no hollow in %g × %g m" % (wall, x, y))
            room = min(x, y) / 2.0 - wall
        if fillet is not None and fillet > room + 1e-9:
            raise DataspatiumError("shape.fillet %g m does not fit; at most %g m" % (fillet, room))
        return out

    def element_storey(self, op):
        """(whole, storey): without part_of no whole and the named storey; with part_of the whole, an element that can have parts (a
        stair, a roof, a railing ...), and its storey, which a storey given must be."""
        ref = op.get("part_of")
        if ref is None or str(ref).strip() == "":
            return None, self.storey(op.get("storey"))
        whole = self.entity(ref)
        if not whole.is_a("IfcElement") or whole.is_a("IfcFeatureElement") or whole.is_a("IfcDoor") or whole.is_a("IfcWindow"):
            raise DataspatiumError("part_of must name an element that has parts, such as a stair or a roof, not the %s %r" % (whole.is_a(), _ifc_text(getattr(whole, "Name", None))))
        storey = self.container(whole)
        if storey is None or not storey.is_a("IfcBuildingStorey"):
            raise DataspatiumError("the whole %s %r lies on no storey, so its parts cannot be placed" % (whole.is_a(), _ifc_text(whole.Name)))
        if op.get("storey") not in (None, "") and self.storey(op.get("storey")).id() != storey.id():
            raise DataspatiumError("a part lies on its whole's storey %r; leave storey null" % _ifc_text(storey.Name))
        return whole, storey

    def element_type(self, op, cls):
        """The type of a create_element step (a ref, id or GlobalId), which must be of the class's type class in the file's schema
        (IfcColumnType for IfcColumn ...; furniture in IFC2X3 also IfcFurnitureType); None without one."""
        ref = op.get("type")
        if ref is None or str(ref).strip() == "":
            return None
        t = self.entity(ref)
        schema = self.schema_def()
        names = [cls + "Type"] + (["IfcFurnitureType", "IfcSystemFurnitureElementType"] if cls == "IfcFurnishingElement" else [])
        allowed = [n for n in names if _ifc_declaration(schema, n) is not None]
        if not allowed:
            raise DataspatiumError("%s has no type class in %s; leave type null" % (cls, schema.name()))
        if not any(t.is_a(n) for n in allowed):
            raise DataspatiumError("type must name an %s, as define_type makes them, not the %s %r" % (" or ".join(allowed), t.is_a(), _ifc_text(getattr(t, "Name", None))))
        return t

    def element_predefined(self, e, typ, value):
        """The element's PredefinedType: none when its type has one other than NOTDEFINED (OJT001), and a value given must then be
        the type's; otherwise the value, checked against the class's list (USERDEFINED needs ObjectType), or NOTDEFINED. A class
        without PredefinedType in the file's schema (columns in IFC2X3) takes none, with a note when one was given."""
        value = str(value or "").strip().upper() or None
        if _ifc_enum_items(self.check_class(e.is_a())) is None:
            if value:
                self.notes.append("%s %s: %s has no PredefinedType in %s, so %s was left out" % (e.is_a(), _ifc_text(e.Name), e.is_a(), self.m.schema, value))
            return
        own = str(getattr(typ, "PredefinedType", None) or "") if typ is not None else ""
        if own and own != "NOTDEFINED":
            if value and value != own:
                raise DataspatiumError("its type %r is %s, which the element takes; leave predefined_type null or give %s" % (_ifc_text(typ.Name), own, own))
            return
        self.predefined(e, value or "NOTDEFINED")

    def local_placement(self, storey, whole, x, y, z, dx, dy):
        """A placement at (x, y, z) metres in the storey's plane with its x axis along (dx, dy): under the storey's placement, or for a
        part under its whole's, with the same place expressed in the whole's coordinates."""
        if whole is None:
            return self.placement(storey.ObjectPlacement, self.u(x), self.u(y), self.u(z), dx, dy)
        s, w = _cs_placement(storey.ObjectPlacement), _cs_placement(whole.ObjectPlacement)
        if s is None or w is None:
            raise DataspatiumError("the placement of the whole %r cannot be read, so its part cannot be placed in it" % _ifc_text(whole.Name))
        here = _cs_compose(s, [[dx, dy, 0.0], [-dy, dx, 0.0], [0.0, 0.0, 1.0], [self.u(x), self.u(y), self.u(z)]])
        m = _cs_compose(_cs_invert(w), here)
        r = [[round(c, 9) + 0.0 for c in v] for v in m]
        return self.m.createIfcLocalPlacement(whole.ObjectPlacement, self.m.createIfcAxis2Placement3D(self.point(*r[3]), self.direction(*r[2]), self.direction(*r[0])))

    def element_placement(self, op, shape, storey, whole):
        """create_element's placement: at [x, y] and z metres in the storey's plane, its x axis turned rotation degrees counter-clockwise
        from the storey's; a polygon's at the storey's origin, z up, unturned, since its outline is in the storey's plane."""
        z = _cs_num(op, "z", 0.0)
        if shape["profile"] == "polygon":
            return self.local_placement(storey, whole, 0.0, 0.0, z, 1.0, 0.0)
        x, y = _cs_xy(op.get("at"), "at")
        a = math.radians(_cs_num(op, "rotation", 0.0, unit="degrees"))
        return self.local_placement(storey, whole, x, y, z, round(math.cos(a), 12) + 0.0, round(math.sin(a), 12) + 0.0)

    def profile_def(self, shape, centre, name=None):
        """The IfcProfileDef of a rectangle, circle or section of create_element's shape at `centre`, in file units."""
        u = self.u
        if shape["profile"] == "rectangle":
            return self.m.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName=name, Position=centre, XDim=u(shape["x"]), YDim=u(shape["y"]))
        if shape["profile"] == "circle":
            return self.m.create_entity("IfcCircleProfileDef", ProfileType="AREA", ProfileName=name, Position=centre, Radius=u(shape["radius"]))
        return self.section_profile(dict(shape, section=name or shape.get("section")), centre)

    def element_body(self, shape, depth, profile=None):
        """The SweptSolid body of create_element's shape, depth metres: along z the profile in the element's plan, centred on its
        placement (a polygon's outline as given), extruded up; along x the profile across the element's x axis, x its width along y
        and y its height along z, centred on the axis, extruded along x."""
        u = self.u
        if profile is not None:
            pass  # the type's profile, shared (IfcMaterialProfileSet)
        elif shape["profile"] == "polygon":
            profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed([(u(px), u(py)) for px, py in shape["outline"]]))
        else:
            profile = self.profile_def(shape, self.m.createIfcAxis2Placement2D(self.point(0.0, 0.0), None), shape.get("section"))
        if shape["along"] == "z":
            position = self.axis3(0, 0, 0)
        else:  # the profile's x across (the element's y), its y up (z), extruded along the element's x
            position = self.m.createIfcAxis2Placement3D(self.point(0, 0, 0), self.direction(1, 0, 0), self.direction(0, 1, 0))
        return self.shape(self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), u(depth)))

    def section_profile(self, shape, centre):
        """IFC's parameterized profile of a profile section (element_section), centred on its bounding box at `centre`, in file
        units, with the designation as its ProfileName."""
        u = self.u
        p, r = shape["profile"], (None if shape.get("fillet") is None else u(shape["fillet"]))
        common = {"ProfileType": "AREA", "ProfileName": shape.get("section"), "Position": centre}
        if p == "i":
            return self.m.create_entity("IfcIShapeProfileDef", OverallWidth=u(shape["x"]), OverallDepth=u(shape["y"]), WebThickness=u(shape["wall"]),
                                        FlangeThickness=u(shape["flange"]), FilletRadius=r, **common)
        if p == "u":
            return self.m.create_entity("IfcUShapeProfileDef", Depth=u(shape["y"]), FlangeWidth=u(shape["x"]), WebThickness=u(shape["wall"]),
                                        FlangeThickness=u(shape["flange"]), FilletRadius=r, **common)
        if p == "t":
            return self.m.create_entity("IfcTShapeProfileDef", Depth=u(shape["y"]), FlangeWidth=u(shape["x"]), WebThickness=u(shape["wall"]),
                                        FlangeThickness=u(shape["flange"]), FilletRadius=r, **common)
        if p == "l":
            return self.m.create_entity("IfcLShapeProfileDef", Depth=u(shape["y"]), Width=u(shape["x"]), Thickness=u(shape["wall"]), FilletRadius=r, **common)
        if p == "rectangle_hollow":
            return self.m.create_entity("IfcRectangleHollowProfileDef", XDim=u(shape["x"]), YDim=u(shape["y"]), WallThickness=u(shape["wall"]), InnerFilletRadius=r, **common)
        return self.m.create_entity("IfcCircleHollowProfileDef", Radius=u(shape["radius"]), WallThickness=u(shape["wall"]), **common)

    def cover(self, host_ref, covering):
        """The covering covers its host: IfcRelCoversBldgElements for a building element, IfcRelCoversSpaces for a space (RelatedSpace
        in IFC2X3), one relationship per host; nothing without a host. IFC4 deprecates both relationships (buildingSMART's rule
        IFC102): there the covering is part of the element it covers (IfcRelAggregates, and so in no storey of its own, SPS007), or
        contained in the space it covers."""
        if host_ref is None or str(host_ref).strip() == "":
            return
        self.cover_host(self.entity(host_ref), covering)

    def cover_host(self, host, covering):
        """cover with the host itself (create_element's host, create_coverings' spaces and walls)."""
        import ifcopenshell.guid
        if self.m.schema != "IFC2X3" and (host.is_a("IfcSpace") or (host.is_a("IfcElement") and not host.is_a("IfcFeatureElement") and not host.is_a("IfcCovering"))):
            import ifcopenshell.api.aggregate
            import ifcopenshell.api.spatial
            if host.is_a("IfcSpace"):
                self.contain(covering, host)
            else:
                if getattr(covering, "ContainedInStructure", None):
                    ifcopenshell.api.spatial.unassign_container(self.m, products=[covering])
                ifcopenshell.api.aggregate.assign_object(self.m, products=[covering], relating_object=host)
            self.touch(host)
            return
        if host.is_a("IfcSpace"):
            rel_class, relating = "IfcRelCoversSpaces", "RelatedSpace" if self.m.schema == "IFC2X3" else "RelatingSpace"
        elif host.is_a("IfcElement") and not host.is_a("IfcFeatureElement") and not host.is_a("IfcCovering"):
            rel_class, relating = "IfcRelCoversBldgElements", "RelatingBuildingElement"
        else:
            raise DataspatiumError("host must name a building element or a space, not the %s %r" % (host.is_a(), _ifc_text(getattr(host, "Name", None))))
        rel = next((r for r in self.m.by_type(rel_class) if getattr(r, relating, None) == host), None)
        if rel is None:
            self.m.create_entity(rel_class, GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedCoverings=[covering], **{relating: host})
        else:
            rel.RelatedCoverings = list(rel.RelatedCoverings or ()) + [covering]
        self.touch(host)

    def create_stair(self, op):
        """create_element's IfcStair: a straight stair (STRAIGHT_RUN_STAIR; ShapeType in IFC2X3) with a ref, contained in the storey at
        `at` and z, rising in the direction of rotation, that aggregates one sloped IfcStairFlight STRAIGHT (flight_solid) with its
        number of risers and treads, riser height and tread length as attributes and in Pset_StairFlightCommon, and with a landing
        an IfcSlab LANDING at the top: the flight's width, `landing` metres long, its top at the stair's height and as thick as the
        flight. With turn (1.17.0) it is a quarter-turn stair (QUARTER_TURN_STAIR): its first `first` risers (half, rounded down, when
        not given; at least two in each flight) rise to a square landing as wide as the flights, its top at their height, and the
        rest rise from the landing's left or right side, turned a quarter that way; the top landing, if any, follows the second
        flight. With angle 180 (1.20.0) it is a half-turn stair (HALF_TURN_STAIR): the landing is as long as the flights are wide and
        twice as wide, and the second flight rises from its near edge back beside the first, on its left or right. The parts get no
        refs, and their base quantities follow (qto_flight, qto_slab); a railing is create_element's part_of the stair."""
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.pset
        if op.get("shape") is not None:
            raise DataspatiumError("an IfcStair takes stair, not shape")
        if op.get("part_of") not in (None, "") or op.get("host") not in (None, ""):
            raise DataspatiumError("a stair is not part_of another element and covers nothing, so part_of and host must be null")
        st = op.get("stair")
        if not isinstance(st, dict):
            raise DataspatiumError("an IfcStair needs stair: {risers, riser_height, tread_length, width, thickness, landing}")
        turn = str(st.get("turn") or "").strip().lower() or None
        if turn not in (None, "left", "right"):
            raise DataspatiumError("stair.turn must be left, right or null (straight)")
        storey = self.storey(op.get("storey"))
        x, y = _cs_xy(op.get("at"), "at")
        z = _cs_num(op, "z", 0.0)
        a, run = math.radians(_cs_num(op, "rotation", 0.0, unit="degrees")), None
        if st.get("end") is not None:  # catalogue 1.34.0: a straight stair from at to end
            if turn is not None:
                raise DataspatiumError("stair.end is for a straight stair; a stair that turns takes at and rotation")
            ex, ey = _cs_xy(st.get("end"), "stair.end")
            run = math.hypot(ex - x, ey - y)
            if run < 0.1:
                raise DataspatiumError("stair.end must lie at least 0.1 m from at")
            towards = math.atan2(ey - y, ex - x)
            if op.get("rotation") is not None and abs((math.degrees(towards - a) + 180.0) % 360.0 - 180.0) > 0.01:
                raise DataspatiumError("rotation %g degrees is not the direction from at to stair.end (%.2f degrees); leave rotation null" % (math.degrees(a), math.degrees(towards) % 360.0))
            a = towards
        n, h, g, rise = self.stair_measures(st, storey, z, run)
        width = _cs_num(st, "width", 1.0, positive=True)
        t = _cs_num(st, "thickness", max(0.2, h), positive=True)
        if t < h - 1e-9:
            raise DataspatiumError("stair.thickness (%g m, the waist at right angles to the slope) must be at least the riser height (%g m)" % (t, h))
        landing = None if st.get("landing") is None else _cs_num(st, "landing", positive=True)
        first = st.get("first")
        if turn is None and first is not None:
            raise DataspatiumError("stair.first is the risers before the turn; leave it null for a straight stair")
        angle = st.get("angle")
        if isinstance(angle, float) and angle.is_integer():
            angle = int(angle)
        if turn is None and angle is not None:
            raise DataspatiumError("stair.angle is how far the stair turns; leave it null for a straight stair")
        if angle is None:
            angle = 90
        if angle not in (90, 180) or isinstance(angle, bool):
            raise DataspatiumError("stair.angle must be 90 (a quarter turn), 180 (a half turn) or null")
        if turn is not None:
            if first is None:
                first = n // 2
            if isinstance(first, float) and first.is_integer():
                first = int(first)
            if not isinstance(first, int) or isinstance(first, bool) or not 2 <= first <= n - 2:
                raise DataspatiumError("stair.first must be a whole number from 2 to %d, so that each flight has at least two risers" % (n - 2))
        straight = "STRAIGHT_RUN_STAIR" if turn is None else "QUARTER_TURN_STAIR" if angle == 90 else "HALF_TURN_STAIR"
        value = str(op.get("predefined_type") or "").strip().upper() or straight
        if value != straight:
            raise DataspatiumError("create_element makes straight stairs of one flight and, with stair.turn, quarter-turn and half-turn stairs of two: predefined_type %s or null" % straight)
        typ = self.element_type(op, "IfcStair")
        name = str(op.get("name") or "").strip()[:255] or "Stair"
        stair = self.root("IfcStair", name)
        object_type = str(op.get("object_type") or "").strip()[:255]
        if object_type:
            stair.ObjectType = object_type
        stair.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(x), self.u(y), self.u(z), round(math.cos(a), 12) + 0.0, round(math.sin(a), 12) + 0.0)
        if self.m.schema == "IFC2X3":
            if self.check_enum(stair, value, "ShapeType"):
                stair.ShapeType = value
        else:
            self.element_predefined(stair, typ, value if typ is None or str(getattr(typ, "PredefinedType", None) or "NOTDEFINED") == "NOTDEFINED" else None)
        self.contain(stair, storey)
        self.register(stair, storey)
        # IFC4 deprecates the flight's own counts and measures (buildingSMART's rule IFC102); Pset_StairFlightCommon below has them.
        names = {d.name() for d in self.check_class("IfcStairFlight").all_attributes()} if self.m.schema == "IFC2X3" else set()
        parts, flights = [], []
        def add_flight(k, x0, y0, z0, dx, dy):
            """A flight of k risers from its first riser's foot at (x0, y0, z0) in the stair's coordinates, rising along (dx, dy)."""
            flight = self.root("IfcStairFlight", "%s %d" % (name, len(parts) + 1))
            flight.ObjectPlacement = self.placement(stair.ObjectPlacement, self.u(x0), self.u(y0), self.u(z0), dx, dy)
            flight.Representation = self.shape(self.flight_solid(k, h, g, width, t))
            self.predefined(flight, "STRAIGHT")
            for key, v in (("NumberOfRisers", k), ("NumberOfRiser", k), ("NumberOfTreads", k - 1), ("RiserHeight", self.u(h)), ("TreadLength", self.u(g))):
                if key in names:
                    setattr(flight, key, v)
            parts.append(flight)
            flights.append((flight, k))
        def add_landing(length, x0, y0, z_top, dx=1.0, dy=0.0, across=None):
            """A landing `length` along (dx, dy) and `across` (the flights' width) across, from the middle of its near edge at (x0, y0), its top at z_top."""
            across = width if across is None else across
            slab = self.root("IfcSlab", "%s %d" % (name, len(parts) + 1))
            slab.ObjectPlacement = self.placement(stair.ObjectPlacement, self.u(x0), self.u(y0), 0, dx, dy)
            slab.Representation = self.box(self.u(length), self.u(across), self.u(t), 0.0, -self.u(across) / 2.0, self.u(z_top - t))
            self.predefined(slab, "LANDING")
            parts.append(slab)
        if turn is None:
            add_flight(n, 0, 0, 0, 1.0, 0.0)
            top = ((n - 1) * g, 0.0, 1.0, 0.0)
        elif angle == 90:
            run = (first - 1) * g  # the first flight's last riser is the turning landing's front edge
            add_flight(first, 0, 0, 0, 1.0, 0.0)
            add_landing(width, run, 0.0, first * h)
            side = 1.0 if turn == "left" else -1.0
            add_flight(n - first, run + width / 2.0, side * width / 2.0, first * h, 0.0, side)
            top = (run + width / 2.0, side * (width / 2.0 + (n - first - 1) * g), 0.0, side)
        else:
            # A half turn: the landing spans both flights, and the second flight rises from its near edge back along -x, beside the
            # first on its left or right (its middle a flight's width away).
            run = (first - 1) * g
            side = 1.0 if turn == "left" else -1.0
            add_flight(first, 0, 0, 0, 1.0, 0.0)
            add_landing(width, run, side * width / 2.0, first * h, across=2.0 * width)
            add_flight(n - first, run, side * width, first * h, -1.0, 0.0)
            top = (run - (n - first - 1) * g, side * width, -1.0, 0.0)
        if landing is not None:
            add_landing(landing, top[0], top[1], n * h, top[2], top[3])
        ifcopenshell.api.aggregate.assign_object(self.m, products=parts, relating_object=stair)
        for part in parts:
            self.register(part, storey, ref=False)
        for flight, k in flights:
            pset = ifcopenshell.api.pset.add_pset(self.m, product=flight, name="Pset_StairFlightCommon")
            ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={"NumberOfRiser": k, "NumberOfTreads": k - 1, "RiserHeight": self.u(h), "TreadLength": self.u(g),
                                                                           "WaistThickness": self.u(t)})
        # The whole stair's counts and measures (catalogue 1.34.0), as IFC's Pset_StairCommon has them in the file's schema.
        template = _cs_pset_templates(getattr(self.m, "schema_identifier", None) or self.m.schema).get("pset_staircommon")
        known = {p.Name for p in (getattr(template, "HasPropertyTemplates", None) or ())}
        values = {"NumberOfRiser": n, "NumberOfTreads": n - len(flights), "RiserHeight": self.u(h), "TreadLength": self.u(g), "WaistThickness": self.u(t)}
        pset = ifcopenshell.api.pset.add_pset(self.m, product=stair, name="Pset_StairCommon")
        ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={k: v for k, v in values.items() if k in known})
        self.notes.append("stair %s: %d risers of %.4g m and %d treads of %.4g m rise %.4g m over a run of %.4g m; 2R+G %.4g m, pitch %.1f degrees"
                          % (name, n, h, n - len(flights), g, rise, (n - len(flights)) * g, 2.0 * h + g, math.degrees(math.atan2(h, g))))
        if typ is not None:
            self.relate_type(stair, typ)

    STAIR_MAX_RISER = 0.18  # metres: the highest riser when a stair's risers are found from its rise (stair.max_riser null)
    STAIR_STEP = 0.63  # metres: 2R + G, Blondel's step, which gives a stair's tread_length when neither it nor stair.end is given

    def stair_measures(self, st, storey, z, run):
        """(risers, riser height, tread length, rise) in metres of create_element's stair (catalogue 1.34.0): risers and riser_height as
        given, a rise given then being their product; else from the rise (stair.rise, or the storey's height above z, storey_height)
        either risers alone, riser_height alone (which must divide it), or the fewest risers no higher than max_riser
        (STAIR_MAX_RISER). tread_length as given; else the run from at to stair.end over the treads, for a straight stair; else
        Blondel's step, STAIR_STEP - 2 riser_height."""
        def whole(key):
            v = st.get(key)
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 2 <= v <= self.MAX_RISERS):
                raise DataspatiumError("stair.%s must be a whole number from 2 to %d, or null" % (key, self.MAX_RISERS))
            return v
        n = whole("risers")
        h = None if st.get("riser_height") is None else _cs_num(st, "riser_height", positive=True)
        given = None if st.get("rise") is None else _cs_num(st, "rise", positive=True)
        if st.get("max_riser") is not None and (n is not None or h is not None):
            raise DataspatiumError("stair.max_riser chooses the risers when risers and riser_height are null; leave it null")
        if n is not None and h is not None:
            rise = n * h
            if given is not None and abs(given - rise) > 0.001:
                raise DataspatiumError("stair.rise %g m is not risers × riser_height (%d × %g = %g m); give two of the three" % (given, n, h, rise))
        else:
            rise = given if given is not None else self.storey_height(storey) - z
            if rise < 0.1:
                raise DataspatiumError("the stair has %.3g m to rise to the storey above; give stair.rise" % rise)
            if n is not None:
                h = rise / n
            elif h is not None:
                n = max(1, int(round(rise / h)))
                if abs(n * h - rise) > 0.001:
                    low, high = int(rise // h), int(rise // h) + 1
                    raise DataspatiumError("stair.riser_height %g m does not divide the rise %g m into whole risers; give risers (%d make %.4g m, %d make %.4g m) or max_riser"
                                           % (h, rise, low, rise / max(low, 1), high, rise / high))
            else:
                most = _cs_num(st, "max_riser", self.STAIR_MAX_RISER, positive=True)
                n = int(math.ceil(rise / most - 1e-9))
                h = rise / n
            if not 2 <= n <= self.MAX_RISERS:
                raise DataspatiumError("the stair would have %d risers to rise %g m; from 2 to %d" % (n, rise, self.MAX_RISERS))
        if st.get("tread_length") is not None:
            g = _cs_num(st, "tread_length", positive=True)
            if run is not None and abs((n - 1) * g - run) > 0.001:
                raise DataspatiumError("stair.end lies %.4g m from at, but %d treads of %g m run %.4g m; leave tread_length null to fit them" % (run, n - 1, g, (n - 1) * g))
        elif run is not None:
            g = run / (n - 1)
        else:
            g = round(self.STAIR_STEP - 2.0 * h, 4)
            if g < 0.1:
                raise DataspatiumError("risers of %.4g m leave no tread by 2R + G = %g m; give tread_length" % (h, self.STAIR_STEP))
        return n, h, g, rise

    def stair_facts(self, stair):
        """What a client shows of a stair (catalogue 1.34.0), from its flights' Pset_StairFlightCommon as create_element writes it,
        in metres and degrees: {risers, treads, riser_height, tread_length, rise, run, step (2R + G), pitch, width, flights: [{name,
        risers, treads}]}; None for a stair without such flights, or whose flights' risers or treads differ."""
        import ifcopenshell.util.element as el
        flights = sorted((p for p in self.stair_parts(stair) if p.is_a("IfcStairFlight")), key=lambda f: (_cs_placement(f.ObjectPlacement) or [[0.0, 0.0, 0.0]] * 4)[3][2])
        out = []
        for f in flights:
            ps = el.get_pset(f, "Pset_StairFlightCommon") or {}
            k, hk, gk = ps.get("NumberOfRiser"), ps.get("RiserHeight"), ps.get("TreadLength")
            if isinstance(k, float) and k.is_integer():
                k = int(k)  # IfcCountMeasure is a NUMBER, a REAL in IFC4
            if not isinstance(k, int) or isinstance(k, bool) or hk is None or gk is None:
                return None
            out.append((f, k, float(hk) * self.scale, float(gk) * self.scale))
        if not out or any(abs(o[2] - out[0][2]) > 1e-6 or abs(o[3] - out[0][3]) > 1e-6 for o in out):
            return None
        h, g = out[0][2], out[0][3]
        n = sum(o[1] for o in out)
        _, item = self.body_item(out[0][0])
        width = float(item.Depth) * self.scale if item is not None and item.is_a("IfcExtrudedAreaSolid") else None
        r = lambda v: round(v, 6)
        return {"risers": n, "treads": n - len(out), "riser_height": r(h), "tread_length": r(g), "rise": r(n * h), "run": r((n - len(out)) * g),
                "step": r(2.0 * h + g), "pitch": round(math.degrees(math.atan2(h, g)), 3), "width": None if width is None else r(width),
                "flights": [{"name": _ifc_text(o[0].Name), "risers": o[1], "treads": o[1] - 1} for o in out]}

    def create_ramp(self, op):
        """create_element's IfcRamp: a straight ramp (STRAIGHT_RUN_RAMP; ShapeType in IFC2X3) with a ref, contained in the storey at
        `at` and z, rising in the direction of rotation, that aggregates one sloped IfcRampFlight (STRAIGHT in IFC4 and later;
        ramp_solid) with Pset_RampFlightCommon (Slope in the file's angle unit, ClearWidth), and with a landing an IfcSlab LANDING at
        the top: the flight's width, `landing` metres long, its top at the ramp's rise and as thick as the flight. The parts get no
        refs, and the flight's base quantities follow (qto_flight). The core states the slope; whether it is allowed is the checks'."""
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.pset
        if op.get("shape") is not None or op.get("stair") is not None:
            raise DataspatiumError("an IfcRamp takes ramp, not shape or stair")
        if op.get("part_of") not in (None, "") or op.get("host") not in (None, ""):
            raise DataspatiumError("a ramp is not part_of another element and covers nothing, so part_of and host must be null")
        rp = op.get("ramp")
        if not isinstance(rp, dict):
            raise DataspatiumError("an IfcRamp needs ramp: {length, rise, width, thickness, landing}")
        length = _cs_num(rp, "length", positive=True)
        rise = _cs_num(rp, "rise", positive=True)
        if length > self.MAX_RAMP_LENGTH:
            raise DataspatiumError("ramp.length is at most %g m on the plan, not %g" % (self.MAX_RAMP_LENGTH, length))
        if rise >= length:
            raise DataspatiumError("ramp.rise (%g m) must be less than its length (%g m): a steeper way up is a stair" % (rise, length))
        width = _cs_num(rp, "width", 1.2, positive=True)
        t = _cs_num(rp, "thickness", 0.2, positive=True)
        landing = None if rp.get("landing") is None else _cs_num(rp, "landing", positive=True)
        value = str(op.get("predefined_type") or "").strip().upper() or "STRAIGHT_RUN_RAMP"
        if value != "STRAIGHT_RUN_RAMP":
            raise DataspatiumError("create_element makes straight ramps of one flight: predefined_type STRAIGHT_RUN_RAMP or null")
        storey = self.storey(op.get("storey"))
        x, y = _cs_xy(op.get("at"), "at")
        z = _cs_num(op, "z", 0.0)
        a = math.radians(_cs_num(op, "rotation", 0.0, unit="degrees"))
        typ = self.element_type(op, "IfcRamp")
        name = str(op.get("name") or "").strip()[:255] or "Ramp"
        ramp = self.root("IfcRamp", name)
        object_type = str(op.get("object_type") or "").strip()[:255]
        if object_type:
            ramp.ObjectType = object_type
        ramp.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(x), self.u(y), self.u(z), round(math.cos(a), 12) + 0.0, round(math.sin(a), 12) + 0.0)
        if self.m.schema == "IFC2X3":
            if self.check_enum(ramp, value, "ShapeType"):
                ramp.ShapeType = value
        else:
            self.element_predefined(ramp, typ, value if typ is None or str(getattr(typ, "PredefinedType", None) or "NOTDEFINED") == "NOTDEFINED" else None)
        self.contain(ramp, storey)
        self.register(ramp, storey)
        flight = self.root("IfcRampFlight", "%s 1" % name)
        flight.ObjectPlacement = self.placement(ramp.ObjectPlacement, 0, 0, 0)
        flight.Representation = self.shape(self.ramp_solid(length, rise, width, t))
        if self.m.schema != "IFC2X3":
            self.predefined(flight, "STRAIGHT")
        parts = [flight]
        if landing is not None:
            slab = self.root("IfcSlab", "%s 2" % name)
            slab.ObjectPlacement = self.placement(ramp.ObjectPlacement, 0, 0, 0)
            slab.Representation = self.box(self.u(landing), self.u(width), self.u(t), self.u(length), -self.u(width) / 2.0, self.u(rise - t))
            self.predefined(slab, "LANDING")
            parts.append(slab)
        ifcopenshell.api.aggregate.assign_object(self.m, products=parts, relating_object=ramp)
        for part in parts:
            self.register(part, storey, ref=False)
        pset = ifcopenshell.api.pset.add_pset(self.m, product=flight, name="Pset_RampFlightCommon")
        slope = math.atan2(rise, length) / self.unit_scale("PLANEANGLEUNIT")
        ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={"Slope": round(slope, 9), "ClearWidth": self.u(width)})
        if typ is not None:
            self.relate_type(ramp, typ)

    def element_railing(self, rl):
        """create_element's railing, checked: path, two to MAX_OUTLINE [x, y] points in metres in the storey's plane with no two in
        a row the same (closed when the last is the first, then at least four), height (default 1.1, at most MAX_RAILING_HEIGHT), rail
        (the top rail's width and depth, default 0.05, less than half the height), spacing (the most between posts, default 1.2, at
        least the rail) and panel (a panel's thickness, at most the rail's, or None). Since catalogue 1.34.0 path may be null, for a
        railing along a stair (stair_rails), whose sides are left, right or both (the default) and whose inset is the distance from
        a flight's side to the rail's centre (default RAILING_INSET); both are None with a path."""
        if not isinstance(rl, dict):
            raise DataspatiumError("an IfcRailing along an edge needs railing: {path, height, rail, spacing, panel}")
        path = rl.get("path")
        pts, sides, inset = None, None, None
        if path is None:
            sides = str(rl.get("sides") or "both").strip().lower()
            if sides not in ("left", "right", "both"):
                raise DataspatiumError("railing.sides must be left, right or both (the default) of the stair, seen as it rises")
            inset = _cs_num(rl, "inset", self.RAILING_INSET)
            if inset < 0:
                raise DataspatiumError("railing.inset must be zero or more (metres from the flight's side to the rail's centre)")
        else:
            if rl.get("sides") is not None or rl.get("inset") is not None:
                raise DataspatiumError("railing.sides and railing.inset are for a railing along a stair, with path null")
            if not isinstance(path, (list, tuple)) or len(path) < 2 or len(path) > self.MAX_OUTLINE:
                raise DataspatiumError("railing.path must be two to %d [x, y] points in metres in the storey's plane, or null along a stair (part_of)" % self.MAX_OUTLINE)
            pts = [_cs_xy(p, "railing.path") for p in path]
            for i, (a, b) in enumerate(zip(pts, pts[1:])):
                if math.hypot(b[0] - a[0], b[1] - a[1]) < 0.01:
                    raise DataspatiumError("railing.path's points %d and %d are the same; give each corner once" % (i + 1, i + 2))
            if pts[0] == pts[-1] and len(pts) < 4:
                raise DataspatiumError("a closed railing.path needs at least three corners and its first point again at the end")
        height = _cs_num(rl, "height", 1.1, positive=True)
        if height > self.MAX_RAILING_HEIGHT:
            raise DataspatiumError("railing.height is at most %g m, not %g" % (self.MAX_RAILING_HEIGHT, height))
        rail = _cs_num(rl, "rail", 0.05, positive=True)
        if 2 * rail >= height:
            raise DataspatiumError("railing.rail (%g m) must be less than half the height (%g m)" % (rail, height))
        spacing = _cs_num(rl, "spacing", 1.2, positive=True)
        if spacing < rail:
            raise DataspatiumError("railing.spacing (%g m) must be at least the rail's width (%g m)" % (spacing, rail))
        panel = None if rl.get("panel") is None else _cs_num(rl, "panel", positive=True)
        if panel is not None and panel > rail:
            raise DataspatiumError("railing.panel (%g m) must be at most the rail's width (%g m), so that it stands under the rail" % (panel, rail))
        if panel is not None and height - rail - self.RAILING_PANEL_GAP <= 0.01:
            raise DataspatiumError("railing.height leaves no room for a panel under the rail")
        return {"path": pts, "height": height, "rail": rail, "spacing": spacing, "panel": panel, "sides": sides, "inset": inset}

    def create_railing(self, op):
        """create_element's IfcRailing along an edge (element_railing): placed at the storey's origin and z, unturned, since its path
        is in the storey's plane, contained in the storey or a part of a whole (part_of). Its body (SweptSolid) is a top rail, rail by
        rail, along each segment, lengthened by half the rail at both ends so that the corners close, its top at the height; a post
        rail by rail at every point and between them (_cs_railing_posts), up to the rail; and with a panel, panel thick, centred on
        the path along each segment from RAILING_PANEL_GAP above the base to the rail. The path is its 'Axis' (Curve3D) at its base,
        and Pset_RailingCommon has its Height and Qto_RailingBaseQuantities its Length (qto_railing)."""
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.pset
        if op.get("shape") is not None or op.get("stair") is not None:
            raise DataspatiumError("an IfcRailing along an edge takes railing, not shape or stair; for a straight railing give shape and leave railing null")
        if op.get("host") not in (None, ""):
            raise DataspatiumError("host is for IfcCovering; a railing on a stair or a slab is its part_of")
        rl = self.element_railing(op.get("railing"))
        whole, storey = self.element_storey(op)
        typ = self.element_type(op, "IfcRailing")
        runs = None
        if rl["path"] is None:
            if whole is None or not whole.is_a("IfcStair"):
                raise DataspatiumError("railing.path is null only for a railing along a stair: give part_of the stair, or give the path")
            if _cs_num(op, "z", 0.0) != 0:
                raise DataspatiumError("a railing along a stair follows its flights, so z must be null or 0")
            runs = self.stair_runs(whole, rl)
        e = self.root("IfcRailing", str(op.get("name") or "").strip()[:255] or "Railing")
        object_type = str(op.get("object_type") or "").strip()[:255]
        if object_type:
            e.ObjectType = object_type
        self.element_predefined(e, typ, op.get("predefined_type"))
        if runs is not None:  # along a stair (catalogue 1.34.0), in the stair's coordinates
            e.ObjectPlacement = self.m.createIfcLocalPlacement(whole.ObjectPlacement, self.axis3(0, 0, 0))
            e.Representation = self.stair_railing_shape(runs, rl)
        else:
            e.ObjectPlacement = self.local_placement(storey, whole, 0.0, 0.0, _cs_num(op, "z", 0.0), 1.0, 0.0)
            e.Representation = self.edge_railing_shape(rl)
        if whole is not None:
            ifcopenshell.api.aggregate.assign_object(self.m, products=[e], relating_object=whole)
            self.touch(whole)
        else:
            self.contain(e, storey)
        self.register(e, storey)
        pset = ifcopenshell.api.pset.add_pset(self.m, product=e, name="Pset_RailingCommon")
        ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties={"Height": self.u(rl["height"])} if runs is None else {"Height": self.u(rl["height"]), "Diameter": self.u(rl["rail"])})
        if typ is not None:
            self.relate_type(e, typ)

    def edge_railing_shape(self, rl):
        """The shape of a railing along a path in the storey's plane (create_railing), in its placement at the storey's origin."""
        u, h, r, pts = self.u, rl["height"], rl["rail"], rl["path"]
        def bar(x, y, z, dx, dy, length, width, depth, up=False):
            """A width by depth rectangle extruded `length` from (x, y, z): along (dx, dy) lying, its depth up, or straight up."""
            profile = self.m.createIfcRectangleProfileDef("AREA", None, self.m.createIfcAxis2Placement2D(self.point(0.0, 0.0), None), u(width), u(depth))
            if up:
                position = self.m.createIfcAxis2Placement3D(self.point(u(x), u(y), u(z)), self.direction(0, 0, 1), self.direction(dx, dy, 0))
            else:  # the profile's x up, its y across, extruded along (dx, dy)
                position = self.m.createIfcAxis2Placement3D(self.point(u(x), u(y), u(z)), self.direction(dx, dy, 0), self.direction(0, 0, 1))
            return self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), u(length))
        items = []
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            dx, dy = (x1 - x0) / seg, (y1 - y0) / seg
            items.append(bar(x0 - dx * r / 2.0, y0 - dy * r / 2.0, h - r / 2.0, dx, dy, seg + r, r, r))
            if rl["panel"] is not None:
                bottom = self.RAILING_PANEL_GAP
                items.append(bar(x0, y0, bottom + (h - r - bottom) / 2.0, dx, dy, seg, h - r - bottom, rl["panel"]))
        posts, length = _cs_railing_posts(pts, rl["spacing"])
        items += [bar(x, y, 0.0, dx, dy, h - r, r, r, up=True) for x, y, dx, dy in posts]
        body = self.m.createIfcShapeRepresentation(self.body(), "Body", "SweptSolid", items)
        line = self.m.createIfcPolyline([self.point(u(x), u(y), 0.0) for x, y in pts])
        axis = self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve3D", [line])
        return self.m.createIfcProductDefinitionShape(None, None, [axis, body])

    def stair_layout(self, stair):
        """The flights and landings of a stair of create_element's form in the stair's coordinates (metres): (flights, landings), the
        flights [{"o": (x, y, z) of the first riser's foot in the middle of the flight, "d": (dx, dy) the way it rises, "n", "h", "g",
        "width"}] in the order they rise and the landings [{"corners": [(x, y)] * 4, "top": z}]; a refusal for a stair of another
        form (catalogue 1.34.0)."""
        import ifcopenshell.util.element as el
        s = self.scale
        T = _cs_placement(stair.ObjectPlacement)
        why, flights, landings = None, [], []
        for part in self.stair_parts(stair) if T is not None else ():
            P = _cs_placement(part.ObjectPlacement)
            M = _cs_compose(_cs_invert(T), P) if P is not None else None
            _, item = self.body_item(part)
            if M is None or abs(M[2][2] - 1.0) > 1e-6 or item is None or not item.is_a("IfcExtrudedAreaSolid"):
                why = "its part #%d is not a flight or landing of create_element's form" % part.id()
                break
            if part.is_a("IfcStairFlight"):
                ps = el.get_pset(part, "Pset_StairFlightCommon") or {}
                k = ps.get("NumberOfRiser")
                if isinstance(k, float) and k.is_integer():
                    k = int(k)
                if not isinstance(k, int) or isinstance(k, bool) or k < 2 or not ps.get("RiserHeight") or not ps.get("TreadLength"):
                    why = "its flight #%d does not state its risers, riser height and tread length in Pset_StairFlightCommon" % part.id()
                    break
                flights.append({"o": tuple(c * s for c in M[3]), "d": (M[0][0], M[0][1]), "n": k, "h": float(ps["RiserHeight"]) * s,
                                "g": float(ps["TreadLength"]) * s, "width": float(item.Depth) * s})
            elif item.SweptArea.is_a("IfcRectangleProfileDef"):
                c = [float(v) for v in item.SweptArea.Position.Location.Coordinates]
                X, Y = float(item.SweptArea.XDim) / 2.0, float(item.SweptArea.YDim) / 2.0
                z0 = float(item.Position.Location.Coordinates[2]) if item.Position is not None else 0.0
                corners = [_cs_at(M, (c[0] + a * X, c[1] + b * Y, 0.0)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                landings.append({"corners": [(q[0] * s, q[1] * s) for q in corners], "top": (M[3][2] + z0 + float(item.Depth)) * s})
        if why is None and not flights:
            why = "it has no flights of create_element's form"
        if why:
            raise DataspatiumError("a railing cannot follow stair #%d %r: %s; give railing.path instead" % (stair.id(), _ifc_text(stair.Name) or "", why))
        flights.sort(key=lambda f: f["o"][2])
        return flights, landings

    def stair_runs(self, stair, rl):
        """The runs of a railing along a stair (stair_layout), one for each side of rl's sides: each a list of segments (p, q,
        flight), p and q (x, y, z) in metres in the stair's coordinates on the walking line that the rail follows at its height (the
        nosings' line on a flight, flight the flight; the landing's top between flights, flight None), rl's inset in from the
        flights' sides. From one flight to the next the run goes round the landing's outer edges, or straight across where the
        flights' sides meet (the inner side of a turn)."""
        flights, landings = self.stair_layout(stair)
        inset, eps = rl["inset"], 1e-6
        if any(inset >= f["width"] / 2.0 for f in flights):
            raise DataspatiumError("railing.inset %g m must be less than half the flight's width (%g m)" % (inset, min(f["width"] for f in flights) / 2.0))
        sides = {"left": (1.0,), "right": (-1.0,), "both": (1.0, -1.0)}[rl["sides"]]
        runs = []
        for side in sides:
            segs = []
            for f in flights:
                (ox, oy, oz), (dx, dy) = f["o"], f["d"]
                off = side * (f["width"] / 2.0 - inset)
                run = (f["n"] - 1) * f["g"]
                p = (ox - dy * off, oy + dx * off, oz + f["h"])
                q = (p[0] + dx * run, p[1] + dy * run, oz + f["n"] * f["h"])
                if segs:
                    e, d0 = segs[-1][1], segs[-1][2]["d"]
                    way = [e]
                    if math.hypot(p[0] - e[0], p[1] - e[1]) > 2.0 * inset + eps:
                        if abs(d0[0] * dy - d0[1] * dx) > 0.5:  # a quarter turn: the corner where the two sides' lines cross
                            t = ((p[0] - e[0]) * dy - (p[1] - e[1]) * dx) / (d0[0] * dy - d0[1] * dx)
                            way.append((e[0] + d0[0] * t, e[1] + d0[1] * t, e[2]))
                        else:  # a half turn: round the landing's far side
                            landing = next((x for x in landings if abs(x["top"] - e[2]) < 1e-6), None)
                            reach = max(((c[0] - e[0]) * d0[0] + (c[1] - e[1]) * d0[1] for c in landing["corners"]), default=0.0) - inset if landing else 0.0
                            if reach > eps:
                                way += [(e[0] + d0[0] * reach, e[1] + d0[1] * reach, e[2]), (p[0] + d0[0] * reach, p[1] + d0[1] * reach, e[2])]
                    way.append(p)
                    segs += [(a, b, None) for a, b in zip(way, way[1:]) if math.dist(a, b) > eps]
                segs.append((p, q, f))
            runs.append(segs)
        return runs

    def stair_railing_shape(self, runs, rl):
        """The shape of a railing along a stair (stair_runs), in the stair's coordinates: its rail a round bar rl's rail across, its
        top at the height above the walking line, swept along each run (IfcSweptDiskSolidPolygonal; IfcSweptDiskSolid in IFC2X3);
        a post rail by rail at every corner and between them at most rl's spacing apart, from the tread or landing it stands on up to
        the rail's centre; and with a panel, panel thick, under the rail along each segment from RAILING_PANEL_GAP above the walking
        line. Its body is an AdvancedSweptSolid (a SolidModel in IFC2X3), and its 'Axis' (Curve3D) the walking line of each run."""
        u, H, r = self.u, rl["height"], rl["rail"]
        centre = H - r / 2.0
        items, lines = [], []

        def tread(f, x, y):
            """The top of the tread or landing a post at (x, y) on flight f stands on."""
            along = (x - f["o"][0]) * f["d"][0] + (y - f["o"][1]) * f["d"][1]
            return f["o"][2] + min(f["n"], int(math.floor(along / f["g"] + 1e-6)) + 1) * f["h"]

        for segs in runs:
            walk = [segs[0][0]] + [q for _, q, _ in segs]
            rail = self.m.createIfcPolyline([self.point(u(x), u(y), u(z + centre)) for x, y, z in walk])
            if self.m.schema == "IFC2X3":
                # IFC2X3 requires the parameters: a polyline's run from its first point (0) to its last (one per segment).
                items.append(self.m.create_entity("IfcSweptDiskSolid", Directrix=rail, Radius=u(r / 2.0), StartParam=0.0, EndParam=float(len(walk) - 1)))
            else:
                items.append(self.m.create_entity("IfcSweptDiskSolidPolygonal", Directrix=rail, Radius=u(r / 2.0)))
            lines.append(self.m.createIfcPolyline([self.point(u(x), u(y), u(z)) for x, y, z in walk]))
            for i, (p, q, f) in enumerate(segs):
                seg = math.hypot(q[0] - p[0], q[1] - p[1])
                dx, dy = ((q[0] - p[0]) / seg, (q[1] - p[1]) / seg) if seg > 1e-9 else (1.0, 0.0)
                k = max(1, int(math.ceil(seg / rl["spacing"] - 1e-9)))
                for j in range(k + 1 if i == len(segs) - 1 else k):
                    x, y, z = (p[c] + (q[c] - p[c]) * j / k for c in range(3))
                    base = tread(f, x, y) if f is not None else p[2]  # between flights the landing's top, where the segment begins
                    profile = self.m.createIfcRectangleProfileDef("AREA", None, self.m.createIfcAxis2Placement2D(self.point(0.0, 0.0), None), u(r), u(r))
                    position = self.m.createIfcAxis2Placement3D(self.point(u(x), u(y), u(base)), self.direction(0, 0, 1), self.direction(dx, dy, 0))
                    items.append(self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), u(z + centre - base)))
                if rl["panel"] is not None and seg > 1e-9:
                    gap, top = self.RAILING_PANEL_GAP, H - r
                    outline = [(0.0, p[2] + gap), (seg, q[2] + gap), (seg, q[2] + top), (0.0, p[2] + top)]
                    profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed([(u(a), u(b)) for a, b in outline]))
                    t = rl["panel"]
                    # The panel's plane is the segment's vertical plane: its x along the segment, its y up, extruded across.
                    position = self.m.createIfcAxis2Placement3D(self.point(u(p[0] - dy * t / 2.0), u(p[1] + dx * t / 2.0), 0.0), self.direction(dy, -dx, 0), self.direction(dx, dy, 0))
                    items.append(self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), u(t)))
        # IFC2X3's AdvancedSweptSolid takes swept disks but no extrusions, which its SolidModel takes together with them.
        kind = "SolidModel" if self.m.schema == "IFC2X3" else "AdvancedSweptSolid"
        body = self.m.createIfcShapeRepresentation(self.body(), "Body", kind, items)
        axis = self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve3D", lines)
        return self.m.createIfcProductDefinitionShape(None, None, [axis, body])

    def ramp_solid(self, length, rise, width, t):
        """A straight ramp's flight in its ramp's coordinates (metres in, file units out): its outline in the vertical plane of the
        walking line, x the run and z the rise from the foot at (0, 0) to the top at (length, rise), extruded across the width
        centred on that line. Its underside runs parallel to the walking surface, t below it at right angles, and meets the floor;
        a short, thick flight is one wedge."""
        drop = t * math.hypot(length, rise) / length  # the thickness measured vertically
        if rise - drop <= 1e-9:
            pts = [(0.0, 0.0), (length, rise), (length, 0.0)]
        else:
            pts = [(0.0, 0.0), (length, rise), (length, rise - drop), (drop * length / rise, 0.0)]
        u = self.u
        profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed([(u(px), u(pz)) for px, pz in pts]))
        position = self.m.createIfcAxis2Placement3D(self.point(0.0, u(width) / 2.0, 0.0), self.direction(0, -1, 0), self.direction(1, 0, 0))
        return self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), u(width))

    def flight_solid(self, n, h, g, width, t):
        """A straight flight in its stair's coordinates (metres in, file units out): the steps' profile in the vertical plane of the
        walking line, x the run and z the rise from the first riser's foot at (0, 0), extruded across the width centred on that line.
        It has the first n - 1 risers of h and the n - 1 treads of g; the last riser is the front edge of the landing or the floor
        above, which begins at x = (n - 1) g, where the flight ends in a vertical cut. Its underside runs parallel to the nosings' line,
        t below it at right angles, and meets the floor, on which the first step stands."""
        drop = t * math.hypot(g, h) / g  # the waist measured vertically, more than h since t >= h
        run, rise = (n - 1) * g, n * h
        pts = [(0.0, 0.0)]
        for i in range(n - 1):
            pts += [(i * g, (i + 1) * h), ((i + 1) * g, (i + 1) * h)]
        if rise - drop <= 1e-9:
            pts.append((run, 0.0))  # a short, thick flight is one block
        else:
            pts += [(run, rise - drop), ((drop - h) * g / h, 0.0)]
        u = self.u
        profile = self.m.createIfcArbitraryClosedProfileDef("AREA", None, self.closed([(u(px), u(pz)) for px, pz in pts]))
        position = self.m.createIfcAxis2Placement3D(self.point(0.0, u(width) / 2.0, 0.0), self.direction(0, -1, 0), self.direction(1, 0, 0))
        return self.m.createIfcExtrudedAreaSolid(profile, position, self.direction(0, 0, 1), u(width))

    # -- glass façades: a curtain wall of panels between mullions and transoms on an even grid, and its type with its parts' types
    CURTAIN_SIZES = (0.05, 0.15, 0.03)  # metres: a member's width in the façade's plane and depth across it, and a panel's thickness
    CURTAIN_SPACING = 1.5  # metres: the most a bay is wide, or a row high, when neither a count nor a spacing is given
    MAX_BAYS = 100
    MAX_ROWS = 40
    MAX_PANELS = 200
    CURTAIN_WORDS = {"panel": "Panel", "mullion": "Mullion", "transom": "Transom"}  # the parts' names when part_names gives none
    CURTAIN_MATERIALS = (("Glass", "glass"), ("Aluminium", "aluminium"))  # the panels' and the members' when no type gives them

    def curtain_memo(self):
        """This change set's curtain walls: {"sizes": {type id: (member width, member depth, panel thickness, transom width, transom
        depth)}, "facts": {curtain wall id: (length, height, depth)}}, in metres."""
        if getattr(self, "_curtain", None) is None:
            self._curtain = {"sizes": {}, "facts": {}}
        return self._curtain

    def curtain_sizes(self, op):
        """(member width, member depth, panel thickness, transom width, transom depth) in metres of a curtain wall type's step,
        checked, CURTAIN_SIZES for those not given and the members' for the transoms' (1.24.0): a panel stands in the middle of the
        members' depth, so it is thinner than both."""
        w0, d0, t0 = self.CURTAIN_SIZES
        w = _cs_num(op, "member_width", w0, positive=True)
        d = _cs_num(op, "member_depth", d0, positive=True)
        t = _cs_num(op, "panel_thickness", t0, positive=True)
        wt = _cs_num(op, "transom_width", w, positive=True)
        dt = _cs_num(op, "transom_depth", d, positive=True)
        if not 0.02 <= w <= 0.5 or not 0.02 <= d <= 1.0:
            raise DataspatiumError("member_width must be 0.02 to 0.5 m and member_depth 0.02 to 1 m")
        if not 0.02 <= wt <= 0.5 or not 0.02 <= dt <= 1.0:
            raise DataspatiumError("transom_width must be 0.02 to 0.5 m and transom_depth 0.02 to 1 m")
        if not 0.004 <= t < min(d, dt):
            raise DataspatiumError("panel_thickness must be at least 0.004 m and less than member_depth and transom_depth (%g m)" % min(d, dt))
        return w, d, t, wt, dt

    @staticmethod
    def type_material(t, cls):
        """The material of a class (IfcMaterialProfileSet ...) that the type's own IfcRelAssociatesMaterial gives; None without one."""
        for rel in getattr(t, "HasAssociations", None) or ():
            if rel.is_a("IfcRelAssociatesMaterial") and rel.RelatingMaterial.is_a(cls):
                return rel.RelatingMaterial
        return None

    def curtain_types(self, t, op, category):
        """A curtain wall type's parts' types, of the type's name: an IfcPlateType CURTAIN_PANEL whose IfcMaterialLayerSet is one layer
        of the panels' material (panel_material, by default Glass of the category glass) as thick as panel_thickness, and an
        IfcMemberType MULLION for the mullions and the transoms alike, since IFC's MULLION is any frame member between panels and
        IfcMemberTypeEnum has no TRANSOM, whose IfcMaterialProfileSet is one rectangle of member_width by member_depth in the frame's
        material (material and material_category, by default Aluminium of the category aluminium); IFC2X3, without profile sets, gives
        the member type the material alone. Transoms of another size (transom_width, transom_depth, 1.24.0) get a second
        IfcMemberType MULLION of the name, told by its ElementType TRANSOM, with their rectangle in the same material. A plate or
        member type of the name in the file is an error."""
        name = str(t.Name)
        for cls in ("IfcPlateType", "IfcMemberType"):
            twin = next((x for x in self.m.by_type(cls) if str(x.Name or "").strip().lower() == name.lower()), None)
            if twin is not None:
                raise DataspatiumError("the model has an %s of the same name already (GlobalId %s, id %d), which the curtain wall type's parts would get; choose another name"
                                       % (cls, twin.GlobalId, twin.id()))
        w, d, thick, wt, dt = self.curtain_sizes(op)
        old = self.m.schema == "IFC2X3"
        (glass_name, glass_category), (frame_name, frame_category) = self.CURTAIN_MATERIALS
        panel_material = str(op.get("panel_material") or "").strip()[:255]
        material = str(op.get("material") or "").strip()[:255]
        if old and category:
            self.notes.append("type %s: IFC2X3 has no material categories, so it was left out" % name)
        glass = self.named_material(panel_material or glass_name, None if old else glass_category)
        frame = self.named_material(material or frame_name, None if old else category or (None if material else frame_category))
        plate = self.root("IfcPlateType", name)
        self.predefined(plate, "CURTAIN_PANEL")
        layer = self.m.create_entity("IfcMaterialLayer", Material=glass, LayerThickness=round(self.u(thick), 9))
        self.associate(plate, self.m.create_entity("IfcMaterialLayerSet", MaterialLayers=[layer], LayerSetName=name))
        made = [plate]
        for width, depth, element_type in ((w, d, None), (wt, dt, self.TRANSOM)):
            if element_type and (abs(wt - w) < 1e-9 and abs(dt - d) < 1e-9):
                continue  # transoms as the mullions share their type, as before 1.24.0
            member = self.root("IfcMemberType", name)
            self.predefined(member, "MULLION")
            if element_type:
                member.ElementType = element_type
            if old:
                self.associate(member, frame)
            else:
                profile_name = name if not element_type else "%s %s" % (name, element_type.lower())
                profile = self.m.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName=profile_name, XDim=round(self.u(width), 9), YDim=round(self.u(depth), 9))
                item = self.m.create_entity("IfcMaterialProfile", Material=frame, Profile=profile)
                self.associate(member, self.m.create_entity("IfcMaterialProfileSet", Name=profile_name, MaterialProfiles=[item]))
            made.append(member)
        for x in made:
            self.register(x, ref=False)
        self.curtain_memo()["sizes"][t.id()] = (w, d, thick, wt, dt)

    TRANSOM = "TRANSOM"  # the ElementType of a curtain wall type's second member type, its transoms' (1.24.0)

    def member_size(self, member, w, d):
        """(width, depth) in metres of a member type's rectangle profile; (w, d), with a note, when it gives none."""
        profiles = self.type_material(member, "IfcMaterialProfileSet") if self.m.schema != "IFC2X3" else None
        profile = next((p.Profile for p in (profiles.MaterialProfiles or ()) if p.Profile is not None and p.Profile.is_a("IfcRectangleProfileDef")), None) if profiles is not None else None
        if profile is not None:
            return float(profile.XDim) * self.scale, float(profile.YDim) * self.scale
        self.note_once("member type %s gives no rectangle profile, so the members of its curtain walls are %g × %g m" % (_ifc_text(member.Name), w, d))
        return w, d

    def curtain_parts(self, typ):
        """(plate type, member type, (member width, member depth, panel thickness, transom width, transom depth), transom type or None)
        of a curtain wall type: its parts' types of its name (curtain_types), the transoms' told by ElementType TRANSOM, with the sizes
        this change set gave them or that their layer and profile sets give, the transoms' as the mullions' without a type of their
        own; None, with a note, when the file has no plate and member pair, and the curtain wall's parts are then made as without a
        type."""
        name = str(typ.Name or "")
        plate = next((x for x in self.m.by_type("IfcPlateType") if str(x.Name or "") == name and str(x.PredefinedType or "") == "CURTAIN_PANEL"), None)
        mine = [x for x in self.m.by_type("IfcMemberType") if str(x.Name or "") == name and str(x.PredefinedType or "") == "MULLION"]
        member = next((x for x in mine if str(getattr(x, "ElementType", None) or "").upper() != self.TRANSOM), None)
        transom = next((x for x in mine if str(getattr(x, "ElementType", None) or "").upper() == self.TRANSOM), None)
        if plate is None or member is None:
            self.note_once("curtain wall type %s has no IfcPlateType CURTAIN_PANEL and IfcMemberType MULLION of its name, so the parts of its curtain walls are untyped, "
                           "with the default sizes and materials" % _ifc_text(typ.Name))
            return None
        sizes = self.curtain_memo()["sizes"].get(typ.id())
        if sizes is None:
            w, d, thick = self.CURTAIN_SIZES
            layers = self.type_layers(plate)
            if layers is not None and layers.MaterialLayers:
                thick = sum(float(x.LayerThickness or 0.0) for x in layers.MaterialLayers) * self.scale
            w, d = self.member_size(member, w, d)
            wt, dt = self.member_size(transom, w, d) if transom is not None else (w, d)
            sizes = (w, d, thick, wt, dt)
        return plate, member, sizes, transom

    def curtain_count(self, c, count_key, spacing_key, span, most):
        """How many bays (or rows) divide `span` metres evenly: curtain's count, else as many as keep each within its spacing (by
        default CURTAIN_SPACING), 1 to `most`."""
        count, spacing = c.get(count_key), c.get(spacing_key)
        if count is not None and spacing is not None:
            raise DataspatiumError("give curtain.%s or curtain.%s, not both" % (count_key, spacing_key))
        if count is None:
            s = _cs_num(c, spacing_key, self.CURTAIN_SPACING, positive=True)
            count = max(1, int(math.ceil(span / s - 1e-9)))
            if count > most:
                raise DataspatiumError("curtain.%s %g m divides %g m into %d; at most %d, so give a larger spacing" % (spacing_key, s, span, count, most))
            return count
        if isinstance(count, float) and count.is_integer():
            count = int(count)
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= most:
            raise DataspatiumError("curtain.%s must be a whole number from 1 to %d" % (count_key, most))
        return count

    def create_curtain_wall(self, op):
        """create_element's IfcCurtainWall, a glass façade with a ref: along its axis from curtain.start to curtain.end in the storey's
        plane, curtain.height high from curtain.base above the storey, contained in the storey, with its axis as its 'Axis' (Curve2D)
        so that the topology reads it as a wall, and no body of its own: it aggregates its parts, each placed relative to it, on an
        even grid of bays along the axis and rows up (curtain_count). The mullions stand on the bays' lines from the base to the top,
        the outer ones flush with the ends; the transoms lie between the mullions on the rows' lines, the lowest on the base and the
        highest under the top; and a panel fills each field between them in the middle of the members' depth (curtain_member,
        curtain_panel). A type (an IfcCurtainWallType of define_type) gives the parts their types, sizes and materials (curtain_parts,
        curtain_materials). The parts get no refs and are named by the curtain wall, their kind (part_names, in the person's language)
        and their place: a mullion by its line from the start, a transom by its bay and its line from the base, a panel by its bay and
        row. Qto_CurtainWallQuantities follows (qto_curtain_wall), the parts' base quantities (qto_profile, qto_plate), and IsExternal
        from the topology (write_external)."""
        import ifcopenshell.guid
        if op.get("shape") is not None or op.get("stair") is not None:
            raise DataspatiumError("an IfcCurtainWall takes curtain, not shape or stair")
        if op.get("at") is not None or _cs_num(op, "z", 0.0) != 0 or _cs_num(op, "rotation", 0.0, unit="degrees") != 0:
            raise DataspatiumError("a curtain wall runs along its axis as a wall does: give curtain.start, curtain.end and curtain.base, and at, z and rotation null")
        if op.get("part_of") not in (None, "") or op.get("host") not in (None, ""):
            raise DataspatiumError("a curtain wall is not part_of another element and covers nothing, so part_of and host must be null")
        c = op.get("curtain")
        if not isinstance(c, dict):
            raise DataspatiumError("an IfcCurtainWall needs curtain: {start, end, height, base, bays, bay_width, rows, row_height}")
        storey = self.storey(op.get("storey"))
        x1, y1 = _cs_xy(c.get("start"), "curtain.start")
        x2, y2 = _cs_xy(c.get("end"), "curtain.end")
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 0.3:
            raise DataspatiumError("curtain.start and curtain.end must be at least 0.3 m apart")
        height = _cs_num(c, "height", 3.0, positive=True)
        if height > self.MAX_DEPTH:
            raise DataspatiumError("curtain.height is at most %g m" % self.MAX_DEPTH)
        base = _cs_num(c, "base", 0.0)
        typ = self.element_type(op, "IfcCurtainWall")
        parts = self.curtain_parts(typ) if typ is not None else None
        w, d, thick, wt, dt = parts[2] if parts is not None else self.CURTAIN_SIZES + self.CURTAIN_SIZES[:2]
        n = self.curtain_count(c, "bays", "bay_width", length, self.MAX_BAYS)
        m = self.curtain_count(c, "rows", "row_height", height, self.MAX_ROWS)
        if n * m > self.MAX_PANELS:
            raise DataspatiumError("%d bays by %d rows are %d panels; at most %d in one curtain wall, so give fewer or make several" % (n, m, n * m, self.MAX_PANELS))
        step, rise = (length - w) / n, (height - wt) / m  # between the mullions' and the transoms' centre lines
        pw, ph = step - w, rise - wt  # a panel between the members
        if pw < 0.05 or ph < 0.05:
            raise DataspatiumError("the panels would be %.3g m wide and %.3g m high between mullions %g m and transoms %g m wide; give fewer bays or rows" % (pw, ph, w, wt))
        name = str(op.get("name") or "").strip()[:255] or "Curtain wall"
        cw = self.root("IfcCurtainWall", name)
        object_type = str(op.get("object_type") or "").strip()[:255]
        if object_type:
            cw.ObjectType = object_type
        self.element_predefined(cw, typ, op.get("predefined_type"))
        cw.ObjectPlacement = self.placement(storey.ObjectPlacement, self.u(x1), self.u(y1), self.u(base), (x2 - x1) / length, (y2 - y1) / length)
        axis = self.m.createIfcPolyline([self.point(0, 0), self.point(self.u(length), 0)])
        cw.Representation = self.m.createIfcProductDefinitionShape(None, None, [self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve2D", [axis])])
        self.contain(cw, storey)
        self.register(cw, storey)
        given = op.get("part_names") if isinstance(op.get("part_names"), dict) else {}
        words = {k: str(given.get(k) or "").strip()[:60] or v for k, v in self.CURTAIN_WORDS.items()}
        xs = [w / 2.0 + i * step for i in range(n + 1)]
        zs = [wt / 2.0 + j * rise for j in range(m + 1)]
        members = [self.curtain_member(cw, "%s %s %d" % (name, words["mullion"], i + 1), xs[i], 0.0, True, height, w, d) for i in range(n + 1)]
        transoms = [self.curtain_member(cw, "%s %s %d.%d" % (name, words["transom"], i + 1, j + 1), xs[i] + w / 2.0, zs[j], False, pw, wt, dt)
                    for j in range(m + 1) for i in range(n)]
        panels = [self.curtain_panel(cw, "%s %s %d.%d" % (name, words["panel"], i + 1, j + 1), xs[i] + w / 2.0, zs[j] + wt / 2.0, pw, ph, thick)
                  for j in range(m) for i in range(n)]
        # One IfcRelAggregates of new parts placed relative to the whole already: aggregate.assign_object would place each anew.
        self.m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatingObject=cw, RelatedObjects=members + transoms + panels)
        for p in members + transoms + panels:
            self.register(p, storey, ref=False)
        self.curtain_materials(cw, typ, parts, members, panels, transoms)
        self.curtain_memo()["facts"][cw.id()] = (length, height, max(d, dt))

    def curtain_member(self, cw, name, x, z, upright, length, w, d):
        """An IfcMember at (x, 0, z) metres in its curtain wall's coordinates: a mullion (upright) with its placement's z up and x
        along the axis, or a transom with its z along the axis and x up; its body a w by d rectangle centred on its placement, w in
        the façade's plane and d across it, extruded `length` metres along its z, as IFC4's IfcMemberStandardCase is drawn (the
        deprecated class itself is never written, IFC102)."""
        e = self.root("IfcMember", name)
        axis, ref = ((0, 0, 1), (1, 0, 0)) if upright else ((1, 0, 0), (0, 0, 1))
        e.ObjectPlacement = self.m.createIfcLocalPlacement(cw.ObjectPlacement, self.m.createIfcAxis2Placement3D(self.point(self.u(x), 0.0, self.u(z)), self.direction(*axis), self.direction(*ref)))
        profile = self.m.createIfcRectangleProfileDef("AREA", None, self.m.createIfcAxis2Placement2D(self.point(0.0, 0.0), None), self.u(w), self.u(d))
        e.Representation = self.shape(self.m.createIfcExtrudedAreaSolid(profile, self.axis3(0, 0, 0), self.direction(0, 0, 1), self.u(length)))
        return e

    def curtain_panel(self, cw, name, x, z, width, height, thick):
        """An IfcPlate whose lower corner nearest the curtain wall's start is at (x, z) metres along and up its curtain wall: its
        placement's z across the façade toward the axis's right side (-y), its x along the axis and its y up, and its body the panel's
        face, width by height, extruded `thick` metres along that z from y = thick / 2, so that it lies in the middle of the members'
        depth and its layer set usage (AXIS3) runs through its thickness."""
        e = self.root("IfcPlate", name)
        e.ObjectPlacement = self.m.createIfcLocalPlacement(cw.ObjectPlacement, self.m.createIfcAxis2Placement3D(
            self.point(self.u(x), self.u(thick / 2.0), self.u(z)), self.direction(0, -1, 0), self.direction(1, 0, 0)))
        position = self.m.createIfcAxis2Placement2D(self.point(self.u(width / 2.0), self.u(height / 2.0)), None)
        profile = self.m.createIfcRectangleProfileDef("AREA", None, position, self.u(width), self.u(height))
        e.Representation = self.shape(self.m.createIfcExtrudedAreaSolid(profile, self.axis3(0, 0, 0), self.direction(0, 0, 1), self.u(thick)))
        return e

    def relate_all(self, es, t):
        """Type many occurrences at once, as relate_type types one: the type's IfcRelDefinesByType (one per type) gets them all."""
        import ifcopenshell.guid
        rel = next(iter(getattr(t, "Types", None) or getattr(t, "ObjectTypeOf", None) or ()), None)
        if rel is None:
            self.m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=list(es), RelatingType=t)
        else:
            rel.RelatedObjects = list(rel.RelatedObjects or ()) + list(es)

    def curtain_materials(self, cw, typ, parts, members, panels, transoms=()):
        """The kinds and materials of a curtain wall and its parts. A type types the curtain wall. With its parts' types
        (curtain_parts) the panels are typed by the plate type and share one IfcMaterialLayerSetUsage of its layers (AXIS3, through
        their thickness), and the mullions by the member type, the transoms by the transom type when it has one (else the member
        type), each with, in IFC4 and later, one IfcMaterialProfileSetUsage of its type's profiles (CardinalPoint 5: the profile's
        centre on the member's axis) and their 'Axis' (member_axis); the kinds are then the types' (OJT001). Without them the panels
        are IfcPlate CURTAIN_PANEL of Glass and the members IfcMember MULLION of Aluminium (CURTAIN_MATERIALS), one
        IfcRelAssociatesMaterial each for all of them; IFC2X3 has no PredefinedType on plates and members, which a note says."""
        import ifcopenshell.guid

        def associate_all(products, material):
            self.m.create_entity("IfcRelAssociatesMaterial", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner, RelatedObjects=list(products), RelatingMaterial=material)

        if typ is not None:
            self.relate_type(cw, typ)
        if parts is not None:
            plate, member, _, transom = parts
            self.relate_all(panels, plate)
            layers = self.type_layers(plate)
            if layers is not None:
                associate_all(panels, self.m.create_entity("IfcMaterialLayerSetUsage", ForLayerSet=layers, LayerSetDirection="AXIS3", DirectionSense="POSITIVE", OffsetFromReferenceLine=0.0))
            groups = [(list(members), member), (list(transoms), transom)] if transom is not None else [(list(members) + list(transoms), member)]
            for group, member_type in groups:
                if not group:
                    continue
                self.relate_all(group, member_type)
                profiles = self.type_material(member_type, "IfcMaterialProfileSet") if self.m.schema != "IFC2X3" else None
                if profiles is not None:
                    associate_all(group, self.m.create_entity("IfcMaterialProfileSetUsage", ForProfileSet=profiles, CardinalPoint=5))
                    for e in group:
                        self.member_axis(e)
            return
        old = self.m.schema == "IFC2X3"
        if old:
            self.note_once("IFC2X3 has no PredefinedType on IfcPlate and IfcMember, so the panels (CURTAIN_PANEL) and the mullions and transoms (MULLION) of "
                           "the curtain walls are told by their classes alone; a curtain wall type (define_type curtain_wall) gives them types that say it")
        else:
            for parts_of_kind, value in ((panels, "CURTAIN_PANEL"), (list(members) + list(transoms), "MULLION")):
                if self.check_enum(parts_of_kind[0], value):
                    for p in parts_of_kind:
                        p.PredefinedType = value
        (glass_name, glass_category), (frame_name, frame_category) = self.CURTAIN_MATERIALS
        associate_all(panels, self.named_material(glass_name, None if old else glass_category))
        associate_all(list(members) + list(transoms), self.named_material(frame_name, None if old else frame_category))

    def member_axis(self, e):
        """The 'Axis' (Curve3D) that IFC4.3 asks of a member with an IfcMaterialProfileSetUsage, added after its body as a wall's is:
        the line its body (curtain_member's) is extruded along, from its placement's origin up its z through the profile's centre
        (CardinalPoint 5)."""
        rep = e.Representation
        depth = float(rep.Representations[0].Items[0].Depth)
        line = self.m.createIfcPolyline([self.point(0.0, 0.0, 0.0), self.point(0.0, 0.0, depth)])
        rep.Representations = list(rep.Representations) + [self.m.createIfcShapeRepresentation(self.axis_context(), "Axis", "Curve3D", [line])]

    def qto_curtain_wall(self, e):
        """A curtain wall that create_element made in this change set (curtain_memo): Length along its axis, Height, Width the members'
        depth, and its side, gross and net alike since it has no openings; none for another."""
        facts = self.curtain_memo()["facts"].get(e.id())
        if facts is None:
            return None
        length, height, depth = facts
        return {"Length": ("length", length), "Height": ("length", height), "Width": ("length", depth),
                "GrossSideArea": ("area", length * height), "NetSideArea": ("area", length * height)}

    def finish(self):
        """After the operations: the joins of the walls the change set created (join_walls), the openings of the walls joined anew
        (check_openings) and the spaces along the walls it moved (fit_spaces), then the base quantities of what it created or changed
        (base_quantities) and last the space boundaries near it (space_boundaries), after the spaces have been fitted. A fault in any
        becomes a note in the report, and the operations stand."""
        for step, what in ((self.join_walls, "the wall joins"), (self.check_openings, "the check of the openings in the joined walls"),
                           (self.fit_spaces, "the spaces along the moved walls"), (self.base_quantities, "the base quantities"),
                           (self.space_boundaries, "the space boundaries")):
            try:
                step()
            except Exception as exc:
                if getattr(exc, "global_id", None):
                    raise  # a derived GlobalId the model holds already refuses the change set, not this part of it
                self.notes.append("%s could not be made: %s: %s" % (what, type(exc).__name__, exc))
        self.finish_properties()
        self.drop_template_links()

    def drop_template_links(self):
        """An IfcRelDefinesByTemplate left without property sets (their elements deleted or their sets removed) goes, since IFC
        requires one set at least (1.30.0)."""
        if self.m.schema == "IFC2X3":
            return
        for rel in list(self.m.by_type("IfcRelDefinesByTemplate")):
            if not rel.RelatedPropertySets:
                self.m.remove(rel)

    def finish_properties(self):
        """After the base quantities: LoadBearing and Status as the create steps gave them (write_marked) and IsExternal from the
        topology (write_external). A fault becomes a note in the report, and the operations stand."""
        for step, what in ((lambda: self.write_marked("LoadBearing"), "LoadBearing"), (lambda: self.write_marked("Status"), "Status"),
                           (self.write_external, "IsExternal")):
            try:
                step()
            except Exception as exc:
                self.note_once("%s could not be set: %s: %s" % (what, type(exc).__name__, exc))

    JOIN_RIGHT = 0.02  # |cos| of the angle between two walls below which they meet at right angles (about one degree)
    JOIN_LINE = 0.98  # and above which they run in line or side by side (about eleven degrees)

    @staticmethod
    def end_type(k):
        return "ATSTART" if k == 0 else "ATEND"

    def join_walls(self):
        """IfcRelConnectsPathElements where the axis of a wall the change set created meets another wall's on its storey, within the
        topology's tolerance (half the storey's thickest wall plus 0.05 m): two ends at one point are an L, ATSTART or ATEND on both
        with the main wall relating, and an end on another wall's axis between its ends a T, ATSTART or ATEND on the abutting wall,
        which relates, and ATPATH on the through wall, as IfcOpenShell's connect_wall writes them. Three or more ends at one point
        join when two of them continue each other in a line, which the others then abut. The bodies are cut square and the axes stay
        as drawn: at an L the main wall (the thicker, then the longer, then the older) reaches half the other's thickness past the
        corner and the other stops half the main wall's thickness short of it, so that the corner has neither a gap outside nor an
        overlap inside, and at a T the abutting wall stops at the through wall's face, so that no volume is counted twice. Only
        bodies of create_wall's form are cut (wall_box); walls at another angle are joined as drawn, and ends the app cannot sort
        out are left alone, both with a note. Walls joined before keep their joint; walls whose joins an edit or a move undid (rejoin)
        count as new."""
        new = {r["id"] for r in self.created if r.get("ifc_class") == "IfcWall"} | self.rejoin
        storeys = {}
        for i in sorted(new):
            try:
                s = self.container(self.m.by_id(i))
            except Exception:
                continue  # deleted later in the change set
            if s is not None:
                storeys.setdefault(s.id(), s)
        if not storeys:
            return
        done = {frozenset((r.RelatingElement.id(), r.RelatedElement.id())) for r in self.m.by_type("IfcRelConnectsPathElements")
                if r.RelatingElement is not None and r.RelatedElement is not None}
        for s in storeys.values():
            walls = [self.join_wall(e, e.id() in new) for e in _storey_walls(s)]
            walls = sorted((w for w in walls if w is not None), key=lambda w: w["id"])
            if len(walls) > 1:
                self.join_storey(walls, max([w["t"] for w in walls if w["t"] <= 1.0] or [0.2]) / 2.0 + 0.05, done)

    def join_now(self):
        """Join the walls this change set has created or moved so far (join_walls) before a step reads their bodies, as
        create_coverings does, rather than at the end of apply: a corner of two walls drawn in the same change set is then closed
        when the step reads it. Walls joined are not joined again at the end; a fault becomes a note, as in finish (1.33.0)."""
        if not any(r.get("ifc_class") == "IfcWall" for r in self.created) and not self.rejoin:
            return
        try:
            self.join_walls()
        except Exception as exc:
            if getattr(exc, "global_id", None):
                raise
            self.note_once("the wall joins could not be made before the coverings: %s: %s" % (type(exc).__name__, exc))

    def join_wall(self, wall, new):
        """A wall as join_walls reads it: its axis in the world's plan in metres, the axis's direction and length, its thickness, its
        placement (a matrix in file units) and its body when create_wall drew it; None without a straight axis of two points."""
        try:
            m = _cs_placement(getattr(wall, "ObjectPlacement", None))
            rep = getattr(wall, "Representation", None)
            line = next((pts for r in (rep.Representations if rep is not None and m is not None else ()) if (r.RepresentationIdentifier or "") == "Axis"
                         for pts in (_topo_curve(item) for item in (r.Items or ())) if pts and len(pts) == 2), None)
            if line is None:
                return None
            s = self.scale
            a, b = [(q[0] * s, q[1] * s) for q in (_cs_at(m, (x, y, 0.0)) for x, y in line)]
            length = math.dist(a, b)
            box = self.wall_box(wall)
            t = float(box.SweptArea.YDim) * s if box is not None else _topo_thickness(wall, s)
        except Exception:
            return None
        if length <= 1e-6 or not t:
            return None
        return {"e": wall, "id": wall.id(), "new": new, "a": a, "b": b, "u": ((b[0] - a[0]) / length, (b[1] - a[1]) / length),
                "len": length, "t": float(t), "m": m, "line": line, "box": box}

    @staticmethod
    def wall_box(element):
        """The body of a wall or an opening when it is one IfcExtrudedAreaSolid of an IfcRectangleProfileDef along the element's x,
        extruded straight up from a position that only lifts it, as create_wall and create_opening draw them, also under the clipping of
        a wall that extend_walls fitted under a roof (_cs_clip_chain); else None."""
        rep = getattr(element, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        item = _cs_clip_chain(items[0])[0] if len(items) == 1 else None  # a wall that extend_walls fitted under a roof: its box
        if item is None or not item.is_a("IfcExtrudedAreaSolid") or not item.SweptArea.is_a("IfcRectangleProfileDef") or item.SweptArea.Position is None:
            return None
        p = _cs_axes(item.SweptArea.Position)
        return item if _ChangeSet.upright(item) and abs(p[0][0] - 1.0) < 1e-9 else None

    @staticmethod
    def upright(item):
        """Whether an IfcExtrudedAreaSolid is extruded straight up from a position that only lifts it (wall_box, wall_quad)."""
        m = _cs_axes(item.Position)
        d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
        return (abs(m[0][0] - 1.0) < 1e-9 and abs(m[2][2] - 1.0) < 1e-9 and abs(m[3][0]) < 1e-9 and abs(m[3][1]) < 1e-9
                and d is not None and abs(d[2] - 1.0) < 1e-9)

    def wall_quad(self, element):
        """The body of a wall as Bonsai draws it (1.41.0): one IfcExtrudedAreaSolid, upright as wall_box wants it, of an
        IfcArbitraryClosedProfileDef whose outer curve (an IfcPolyline, or an IfcIndexedPolyCurve of straight segments) is a polygon of
        four corners with two edges along x at different y, the wall's faces, and two ends joining them, square or mitred; (item, x0,
        x1, y0, y1) in the item's coordinates (file units), x0 and x1 the corners' extreme x and y0 < y1 the faces'; else None."""
        rep = getattr(element, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        item = items[0] if len(items) == 1 else None
        if item is None or not item.is_a("IfcExtrudedAreaSolid") or item.SweptArea.is_a() != "IfcArbitraryClosedProfileDef" or not self.upright(item):
            return None
        curve = item.SweptArea.OuterCurve
        if curve.is_a("IfcIndexedPolyCurve") and any(not s.is_a("IfcLineIndex") for s in (curve.Segments or ())):
            return None
        pts = _topo_curve(curve) if curve.is_a("IfcPolyline") or curve.is_a("IfcIndexedPolyCurve") else None
        tol = self.u(1e-6)
        if pts and len(pts) > 1 and math.dist(pts[0], pts[-1]) <= tol:
            pts = pts[:-1]
        if not pts or len(pts) != 4 or any(math.dist(pts[i], pts[i - 1]) <= tol for i in range(4)):
            return None
        for k in (0, 1):  # the faces are the edges k to k + 1 and k + 2 to k + 3, which run opposite ways
            a, b, c, d = pts[k], pts[k + 1], pts[k + 2], pts[(k + 3) % 4]
            if (abs(a[1] - b[1]) <= tol and abs(c[1] - d[1]) <= tol and abs(a[1] - c[1]) > tol
                    and (b[0] - a[0]) * (d[0] - c[0]) < 0 and abs(b[0] - a[0]) > tol and abs(d[0] - c[0]) > tol):
                xs = [p[0] for p in pts]
                return item, min(xs), max(xs), min(a[1], c[1]), max(a[1], c[1])
        return None

    def square_wall(self, wall):
        """Give a wall that Bonsai drew (wall_quad) the body create_wall draws, before a write tool changes the wall itself: its
        extrusion's profile becomes the IfcRectangleProfileDef over its corners' extreme x and between its faces, so that its mitred
        ends become square and the tools read it (wall_box). The extrusion is the wall's own, and its old profile, which no other
        element's body changes with, is dropped when the step is done (drop_squared), or put back should the step fail (unsquare).
        Nothing for a wall of create_wall's form or of another."""
        if self.wall_box(wall) is not None:
            return
        quad = self.wall_quad(wall)
        if quad is None:
            return
        item, x0, x1, y0, y1 = quad
        if sum(1 for r in self.m.get_inverse(item) if r.is_a("IfcRepresentation")) != 1:
            return  # its shape is shared: wall_frame refuses it
        old = item.SweptArea
        position = self.m.createIfcAxis2Placement2D(self.point(round((x0 + x1) / 2.0, 9), round((y0 + y1) / 2.0, 9)), None)
        item.SweptArea = self.m.createIfcRectangleProfileDef("AREA", None, position, round(x1 - x0, 9), round(y1 - y0, 9))
        note = "wall %s was drawn by another program with ends that may be mitred; they are square now, as create_wall draws them" % self.element_label(wall)
        fresh = note not in self.notes
        self.note_once(note)
        self._squared.append((item, old, note if fresh else None))

    def unsquare(self):
        """Put back the profiles square_wall replaced in a step that failed, and take back its notes."""
        while self._squared:
            item, old, note = self._squared.pop()
            new, item.SweptArea = item.SweptArea, old
            self.drop(new)
            if note in self.notes:
                self.notes.remove(note)

    def drop_squared(self):
        """Drop the profiles square_wall replaced in a step that is done, when nothing uses them any more."""
        for _item, old, _note in self._squared:
            try:
                self.drop(old)
            except RuntimeError:  # removed already, with its wall (merge_walls)
                pass
        self._squared = []

    def cut_end(self, w, end, q):
        """Move the end of a wall's body on the side of its axis's start (end 0) or end (1) to the plan point q (metres, world) along
        the wall; False, with nothing moved, when the body would be shorter than a centimetre."""
        item, m, s = w["box"], w["m"], self.scale
        profile = item.SweptArea
        x = (q[0] / s - m[3][0]) * m[0][0] + (q[1] / s - m[3][1]) * m[0][1]  # q along the wall's x, in file units
        cx, cy = [float(c) for c in profile.Position.Location.Coordinates][:2]
        x0, x1 = cx - float(profile.XDim) / 2.0, cx + float(profile.XDim) / 2.0
        if (end == 1) == (w["line"][1][0] >= w["line"][0][0]):
            x1 = x
        else:
            x0 = x
        if x1 - x0 < self.u(0.01):
            return False
        profile.XDim = round(x1 - x0, 9)
        point, centre = profile.Position.Location, round((x0 + x1) / 2.0, 9)
        if self.m.get_total_inverses(point) > 1:
            profile.Position.Location = self.point(centre, cy)
        else:
            point.Coordinates = (centre, cy)
        return True

    def join_storey(self, walls, tol, done):
        """The joins on one storey: wall ends within tol of each other meet at one point (union-find), which is a T for each of them
        when it lies on another wall's axis between that wall's ends, else an L of two ends or a meeting of three or more."""
        ends = [(w, k) for w in walls for k in (0, 1)]
        where = [w["a"] if k == 0 else w["b"] for w, k in ends]
        parent = list(range(len(ends)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for _, i, j in _topo_pairs(where, tol):
            if ends[i][0] is not ends[j][0]:
                parent[find(i)] = find(j)
        groups = {}
        for i in range(len(ends)):
            groups.setdefault(find(i), []).append(i)
        for members in sorted(groups.values()):
            group = [ends[i] for i in members]
            if len({w["id"] for w, _ in group}) < len(group):
                continue  # both ends of one short wall
            p = (sum(where[i][0] for i in members) / len(members), sum(where[i][1] for i in members) / len(members))
            through = self.through(walls, group, p, tol)
            if through is not None:
                for e in group:
                    self.abut(e, through, "ATPATH", through["t"], done)
            elif len(group) == 2:
                self.join_l(group[0], group[1], done)
            elif len(group) > 2:
                self.join_node(group, p, done)

    @staticmethod
    def through(walls, group, p, tol):
        """The wall, not one of the group's, whose axis passes within tol of the point p between its ends (farther than tol from
        both), the nearest; None."""
        own = {w["id"] for w, _ in group}
        best = None
        for w in walls:
            if w["id"] in own:
                continue
            dx, dy = p[0] - w["a"][0], p[1] - w["a"][1]
            along, off = dx * w["u"][0] + dy * w["u"][1], abs(dx * w["u"][1] - dy * w["u"][0])
            if tol < along < w["len"] - tol and off <= tol and (best is None or off < best[0]):
                best = (off, w)
        return best[1] if best else None

    def label(self, w):
        """A wall of join_walls as the notes name it: its ref in this change set, else its id, and its name."""
        ref = next((r["ref"] for r in self.created if r["id"] == w["id"] and r.get("ref")), None)
        return "%s %r" % (ref or "#%d" % w["id"], _ifc_text(getattr(w["e"], "Name", None)) or "")

    def note_join(self, a, b, cos, angled):
        if angled:
            self.notes.append("walls %s and %s meet at %.0f degrees and were joined as drawn: the app cuts corners at right angles only"
                              % (self.label(a), self.label(b), math.degrees(math.acos(min(1.0, cos)))))
        else:
            self.notes.append("walls %s and %s were joined as drawn: the app cuts only bodies drawn by create_wall" % (self.label(a), self.label(b)))

    def abut(self, end, a, a_type, thickness, done):
        """The end `end` (a wall and 0 or 1) against the side of wall a, `thickness` metres thick: the abutting wall relates with
        ATSTART or ATEND and a with a_type (ATPATH at a T), and the abutting wall's body stops at a's face."""
        b, k = end
        pair = frozenset((a["id"], b["id"]))
        cos = abs(a["u"][0] * b["u"][0] + a["u"][1] * b["u"][1])
        if pair in done or not (a["new"] or b["new"]) or cos >= self.JOIN_LINE:
            return  # joined before, both old, or side by side as the layers of a wall
        p = _topo_cross(b["a"], b["u"], a["a"], a["b"])[1]  # where b's axis meets a's
        if cos <= self.JOIN_RIGHT and b["box"] is not None:
            into = b["u"] if k == 0 else (-b["u"][0], -b["u"][1])
            if self.cut_end(b, k, (p[0] + into[0] * thickness / 2.0, p[1] + into[1] * thickness / 2.0)):
                self.touch(b["e"])
        else:
            self.note_join(a, b, cos, cos > self.JOIN_RIGHT)
        self.connect(b, self.end_type(k), a, a_type)
        done.add(pair)

    def join_l(self, e1, e2, done):
        """Two wall ends at one point: an L at right angles, cut so that the corner has neither a gap nor an overlap (join_walls); in
        line a straight joint, ATEND to ATSTART, as drawn; at another angle joined as drawn, with a note."""
        (w1, k1), (w2, k2) = e1, e2
        pair = frozenset((w1["id"], w2["id"]))
        if pair in done or not (w1["new"] or w2["new"]):
            return
        out1 = w1["u"] if k1 == 1 else (-w1["u"][0], -w1["u"][1])
        out2 = w2["u"] if k2 == 1 else (-w2["u"][0], -w2["u"][1])
        dot = out1[0] * out2[0] + out1[1] * out2[1]
        if abs(dot) >= self.JOIN_LINE:
            if dot < 0:  # one continues the other; side by side is no joint
                self.connect(w1, self.end_type(k1), w2, self.end_type(k2))
                done.add(pair)
            return
        (wm, km), (wo, ko) = sorted((e1, e2), key=lambda e: (-round(e[0]["t"], 6), -round(e[0]["len"], 6), e[0]["id"]))
        if abs(dot) <= self.JOIN_RIGHT and wm["box"] is not None and wo["box"] is not None:
            p = _topo_cross(wm["a"], wm["u"], wo["a"], wo["b"])[1]  # where the axes cross
            om = wm["u"] if km == 1 else (-wm["u"][0], -wm["u"][1])  # out of the main wall at the corner
            oo = wo["u"] if ko == 1 else (-wo["u"][0], -wo["u"][1])
            if self.cut_end(wm, km, (p[0] + om[0] * wo["t"] / 2.0, p[1] + om[1] * wo["t"] / 2.0)):
                self.touch(wm["e"])
                if self.cut_end(wo, ko, (p[0] - oo[0] * wm["t"] / 2.0, p[1] - oo[1] * wm["t"] / 2.0)):
                    self.touch(wo["e"])
        else:
            self.note_join(wm, wo, abs(dot), abs(dot) > self.JOIN_RIGHT)
        self.connect(wm, self.end_type(km), wo, self.end_type(ko))
        done.add(pair)

    def join_node(self, group, p, done):
        """Three or more wall ends at one point: two that continue each other in a line get a straight joint and every other end
        abuts that line, the thicker of the two relating, then the older (at a cross the line of the thicker, then the longer,
        walls); without such a line the walls are left as drawn, with a note."""
        def out(e):
            return e[0]["u"] if e[1] == 1 else (-e[0]["u"][0], -e[0]["u"][1])
        lines = [(e1, e2) for i, e1 in enumerate(group) for e2 in group[i + 1:] if out(e1)[0] * out(e2)[0] + out(e1)[1] * out(e2)[1] <= -self.JOIN_LINE]
        if not lines:
            self.notes.append("walls %s meet at (%.2f, %.2f) in a way the app does not join, so they were left as drawn" % (", ".join(self.label(w) for w, _ in group), p[0], p[1]))
            return
        e1, e2 = min(lines, key=lambda l: (-round(max(l[0][0]["t"], l[1][0]["t"]), 6), -round(l[0][0]["len"] + l[1][0]["len"], 6), min(l[0][0]["id"], l[1][0]["id"])))
        self.join_l(e1, e2, done)
        line = min((e1, e2), key=lambda e: (-round(e[0]["t"], 6), e[0]["id"]))
        for e in group:
            if e is not e1 and e is not e2:
                self.abut(e, line[0], self.end_type(line[1]), max(e1[0]["t"], e2[0]["t"]), done)

    def connect(self, relating, relating_type, related, related_type):
        """An IfcRelConnectsPathElements between two walls of join_walls, without priorities or connection geometry."""
        import ifcopenshell.guid
        self.m.create_entity("IfcRelConnectsPathElements", GlobalId=ifcopenshell.guid.new(), OwnerHistory=self.owner,
                             RelatingElement=relating["e"], RelatedElement=related["e"], RelatingPriorities=[], RelatedPriorities=[],
                             RelatingConnectionType=relating_type, RelatedConnectionType=related_type)

    QUANTITIES = (("IfcWall", "Qto_WallBaseQuantities", "qto_wall"), ("IfcSlab", "Qto_SlabBaseQuantities", "qto_slab"),
                  ("IfcRoof", "Qto_RoofBaseQuantities", "qto_roof"), ("IfcDoor", "Qto_DoorBaseQuantities", "qto_filling"),
                  ("IfcWindow", "Qto_WindowBaseQuantities", "qto_filling"), ("IfcCurtainWall", "Qto_CurtainWallQuantities", "qto_curtain_wall"),
                  ("IfcColumn", "Qto_ColumnBaseQuantities", "qto_profile"), ("IfcBeam", "Qto_BeamBaseQuantities", "qto_profile"),
                  ("IfcMember", "Qto_MemberBaseQuantities", "qto_profile"), ("IfcPlate", "Qto_PlateBaseQuantities", "qto_plate"),
                  ("IfcFooting", "Qto_FootingBaseQuantities", "qto_footing"), ("IfcStairFlight", "Qto_StairFlightBaseQuantities", "qto_flight"),
                  ("IfcRampFlight", "Qto_RampFlightBaseQuantities", "qto_flight"), ("IfcRailing", "Qto_RailingBaseQuantities", "qto_railing"))

    def base_quantities(self):
        """The base quantities of the walls, slabs, roofs, doors, windows, curtain walls, columns, beams, members, plates, footings and
        stair flights the change set created or changed, from their parameters without a geometry kernel, in the file's units and with
        MethodOfMeasurement BaseQuantities (add_qto): a set the element has of its own is updated, one it shares is left alone. Each
        quantity has the name in IfcOpenShell's template for the file's schema (IFC4X3 spells the wall's footprint areas
        GrossFootPrintArea and NetFootPrintArea), and one the template lacks is left out; IFC2X3 has no templates and gets IFC4's
        names. An element of another form gets none."""
        for i in dict.fromkeys([r["id"] for r in self.created] + list(self.changed)):
            try:
                e = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            for ifc_class, name, method in self.QUANTITIES:
                if e.is_a(ifc_class):
                    values = getattr(self, method)(e)
                    if values:
                        self.write_qto(e, name, values)
                    break

    def unit_scale(self, kind):
        """The file's unit of a kind (AREAUNIT, VOLUMEUNIT) in SI units."""
        import ifcopenshell.util.unit
        try:
            return float(ifcopenshell.util.unit.calculate_unit_scale(self.m, kind) or 1.0)
        except Exception:
            return 1.0

    def write_qto(self, e, name, values):
        """values {quantity: (length | area | volume, metres, m² or m³)} as the element's quantity set `name`."""
        import ifcopenshell.api.pset
        names = _cs_qto_names(getattr(self.m, "schema_identifier", None) or self.m.schema, name)
        per = {"length": self.scale, "area": self.unit_scale("AREAUNIT"), "volume": self.unit_scale("VOLUMEUNIT")}
        props = {}
        for key, (kind, value) in values.items():
            spelled = key if names is None else names.get(key.lower())
            if spelled is not None:
                props[spelled] = round(float(value) / per[kind], 9)
        rels = [r for r in (getattr(e, "IsDefinedBy", None) or ()) if r.is_a("IfcRelDefinesByProperties") and hasattr(r.RelatingPropertyDefinition, "is_a")
                and r.RelatingPropertyDefinition.is_a("IfcElementQuantity") and r.RelatingPropertyDefinition.Name == name]
        if not props or any(len(r.RelatedObjects or ()) > 1 for r in rels):
            return
        qto = rels[0].RelatingPropertyDefinition if rels else ifcopenshell.api.pset.add_qto(self.m, product=e, name=name)
        if not getattr(qto, "MethodOfMeasurement", None):
            qto.MethodOfMeasurement = "BaseQuantities"  # add_qto sets it only for names that end so, and QTY001 asks it of every Qto_ set
        ifcopenshell.api.pset.edit_qto(self.m, qto=qto, properties=props)

    def qto_wall(self, wall):
        """A wall of create_wall's form (wall_box): Length along its body's centreline as joined, Width, Height, the footprint, the
        side of its middle plane and the volume, gross and, less the openings of create_opening's form within the body, net (the
        footprint loses only an opening through the whole height); without the net values when an opening has another form."""
        item = self.wall_box(wall)
        if item is None:
            return None
        s, p = self.scale, item.SweptArea
        cx = float(p.Position.Location.Coordinates[0])
        x0, x1 = cx - float(p.XDim) / 2.0, cx + float(p.XDim) / 2.0
        z0 = _cs_axes(item.Position)[3][2]
        z1 = z0 + float(item.Depth)
        length, width, height = (x1 - x0) * s, float(p.YDim) * s, float(item.Depth) * s
        side, foot = length * height, length * width
        clips = self.wall_clips(wall)
        if clips:  # under a roof: the area below the lowest of the planes and the top along the wall's middle, exact between crossings
            cy = float(p.Position.Location.Coordinates[1])
            lines = [(_cs_plane_z(q, n, 0.0, cy), -n[0] / n[2]) for q, n in clips] + [(z1, 0.0)]
            xs = {x0, x1}
            for i in range(len(lines)):
                for j in range(i + 1, len(lines)):
                    (ca, ga), (cb, gb) = lines[i], lines[j]
                    if abs(ga - gb) > 1e-12 and x0 < (cb - ca) / (ga - gb) < x1:
                        xs.add((cb - ca) / (ga - gb))
            xs = sorted(xs)
            tops = [max(z0, min(c + g * x for c, g in lines)) for x in xs]
            side = sum((xs[k + 1] - xs[k]) * ((tops[k] - z0) + (tops[k + 1] - z0)) / 2.0 for k in range(len(xs) - 1)) * s * s
        values = {"Length": ("length", length), "Width": ("length", width), "Height": ("length", height),
                  "GrossFootprintArea": ("area", foot), "GrossSideArea": ("area", side), "GrossVolume": ("volume", side * width)}
        cut = through = hollow = 0.0
        for rel in getattr(wall, "HasOpenings", None) or ():
            box = self.opening_box(rel.RelatedOpeningElement, wall)
            if box is None:
                return values
            w = max(0.0, min(x1, box[1]) - max(x0, box[0])) * s
            h = max(0.0, min(z1, box[3]) - max(z0, box[2])) * s
            if self.is_recess(rel.RelatedOpeningElement):  # only its volume within the wall's thickness: the side stays whole
                o = rel.RelatedOpeningElement
                oy = _cs_compose(_cs_invert(_cs_placement(wall.ObjectPlacement)), _cs_placement(o.ObjectPlacement))[3][1]
                oy += float(self.wall_box(o).SweptArea.Position.Location.Coordinates[1])
                cy, half, qh = float(p.Position.Location.Coordinates[1]), float(p.YDim) / 2.0, float(self.wall_box(o).SweptArea.YDim) / 2.0
                hollow += w * h * max(0.0, min(cy + half, oy + qh) - max(cy - half, oy - qh)) * s
                continue
            cut += w * h
            if box[2] <= z0 + 1e-9 and box[3] >= z1 - 1e-9:
                through += w * width
        values.update({"NetFootprintArea": ("area", foot - through), "NetSideArea": ("area", side - cut), "NetVolume": ("volume", (side - cut) * width - hollow)})
        return values

    def opening_box(self, opening, wall):
        """(x0, x1, z0, z1) of an opening's body in its wall's coordinates, in file units, when it is a box along the wall (wall_box);
        None for another form."""
        item = self.wall_box(opening)
        mw, mo = _cs_placement(getattr(wall, "ObjectPlacement", None)), _cs_placement(getattr(opening, "ObjectPlacement", None))
        if item is None or mw is None or mo is None:
            return None
        rel = _cs_compose(_cs_invert(mw), mo)
        if abs(rel[0][0] - 1.0) > 1e-6 or abs(rel[2][2] - 1.0) > 1e-6:
            return None
        cx, half = rel[3][0] + float(item.SweptArea.Position.Location.Coordinates[0]), float(item.SweptArea.XDim) / 2.0
        z0 = rel[3][2] + _cs_axes(item.Position)[3][2]
        return cx - half, cx + half, z0, z0 + float(item.Depth)

    def opening_extent(self, opening, wall):
        """(x0, x1, z0, z1, y0, y1) of an opening's body of another form than create_opening's in its wall's coordinates, file units
        (1.42.0): the bounds of its corners (opening_points); None when they cannot be read."""
        pts = self.opening_points(opening, wall)
        if not pts:
            return None
        xs, ys, zs = [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts]
        return min(xs), max(xs), min(zs), max(zs), min(ys), max(ys)

    def opening_points(self, opening, wall):
        """The corners of the items of an opening's Body in its wall's coordinates, file units, as _cs_item_points reads them, such as
        Bonsai's IfcMappedItem of an extrusion or a face set, and of an IfcBoundingBox; None when its placement or an item cannot be
        read, or an item is a union, whose corners the first operand's do not bound."""
        mw, mo = _cs_placement(getattr(wall, "ObjectPlacement", None)), _cs_placement(getattr(opening, "ObjectPlacement", None))
        rep = getattr(opening, "Representation", None)
        items = [i for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body" for i in (r.Items or ())]
        if mw is None or mo is None or not items:
            return None
        rel, pts = _cs_compose(_cs_invert(mw), mo), []
        for i in items:
            if i.is_a("IfcBoundingBox"):
                c, d = [float(v) for v in i.Corner.Coordinates], (float(i.XDim), float(i.YDim), float(i.ZDim))
                got = [(c[0] + a * d[0], c[1] + b * d[1], c[2] + k * d[2]) for a in (0, 1) for b in (0, 1) for k in (0, 1)]
            else:
                got = [] if i.is_a("IfcBooleanResult") and str(i.Operator).upper() == "UNION" else _cs_item_points(i)
            if not got:
                return None
            pts += [_cs_at(rel, (list(p) + [0.0])[:3]) for p in got]
        return pts

    def foreign_opening(self, opening, wall, f, box, thickness=None, mirror=False):
        """Why an opening of another form than create_opening's (opening_extent's box) cannot stay in a wall (wall_frame f) that
        edit_wall changes, or None: with thickness (metres) it must reach through the wall as thick already, for its body is not
        resized, and be no recess; mirrored, its body must be its own mirror image along the wall, for it is moved, not mirrored."""
        tol = self.u(0.001)
        if thickness is not None:
            if self.is_recess(opening):
                return "is a recess whose body is not create_opening's box, so its depth cannot follow a new thickness"
            cy, half = float(f["box"].SweptArea.Position.Location.Coordinates[1]), self.u(thickness) / 2.0
            if box[4] > cy - half + tol or box[5] < cy + half - tol:
                return ("is not create_opening's box and does not reach through a wall %.4g m thick (it runs from %.4g to %.4g m across the wall's middle)"
                        % (thickness, (box[4] - cy) * self.scale, (box[5] - cy) * self.scale))
        if mirror:
            pts, middle = self.opening_points(opening, wall), box[0] + box[1]
            if any(not any(abs(middle - p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol and abs(p[2] - q[2]) <= tol for q in pts) for p in pts):
                return "is not create_opening's box and not its own mirror image along the wall, so it cannot be mirrored with it"
        return None

    FACE_PROFILES = ("IfcRectangleProfileDef", "IfcCircleProfileDef", "IfcArbitraryClosedProfileDef",  # these classes and the sections create_element makes
                     "IfcIShapeProfileDef", "IfcLShapeProfileDef", "IfcUShapeProfileDef", "IfcTShapeProfileDef", "IfcRectangleHollowProfileDef", "IfcCircleHollowProfileDef")

    def slab_face(self, slab):
        """(area m², perimeter m, thickness m, (length, depth) m or None, upness, depth m) of a slab, plate, column, beam or member whose
        body is one IfcExtrudedAreaSolid of a rectangle, a circle, an outline of straight lines without voids or a section
        create_element makes (_cs_param_face): the profile's area and
        perimeter in its own plane, the thickness at right angles to it, its sides when it is a rectangle along its axes, the z of its
        plane's normal, which projects it to the ground, and the extrusion's depth along its direction; None for another form."""
        rep = getattr(slab, "Representation", None)
        bodies = [r for r in (rep.Representations if rep is not None else ()) if (r.RepresentationIdentifier or "") == "Body"]
        items = list(bodies[0].Items or ()) if len(bodies) == 1 else []
        m = _cs_placement(getattr(slab, "ObjectPlacement", None))
        if len(items) != 1 or not items[0].is_a("IfcExtrudedAreaSolid") or m is None or items[0].SweptArea.is_a() not in self.FACE_PROFILES:
            return None
        item, s = items[0], self.scale
        profile, curve = item.SweptArea, getattr(item.SweptArea, "OuterCurve", None)
        d = _cs_unit([float(c) for c in item.ExtrudedDirection.DirectionRatios])
        arcs = curve is not None and curve.is_a("IfcIndexedPolyCurve") and any(getattr(x, "is_a", lambda: "")() != "IfcLineIndex" for x in (curve.Segments or ()))
        if d is None or arcs:
            return None  # an arc's points are no polygon
        param = _cs_param_face(profile)
        if param is not None:
            pts, area, perimeter = [], param[0] * s * s, param[1] * s
        elif profile.is_a("IfcCircleProfileDef"):
            pts, r = [], float(profile.Radius) * s
            area, perimeter = math.pi * r * r, 2.0 * math.pi * r
        else:
            pts = [tuple(q) for q in _cs_profile_points(profile)]
            if len(pts) > 3 and math.dist(pts[0], pts[-1]) < 1e-9:
                pts = pts[:-1]
            if len(pts) < 3:
                return None
            ring = pts + pts[:1]
            area = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:]))) / 2.0 * s * s
            perimeter = sum(math.dist(p, q) for p, q in zip(ring, ring[1:])) * s
        rect = None
        if pts and _cs_rectangle(pts):
            rect = ((max(p[0] for p in pts) - min(p[0] for p in pts)) * s, (max(p[1] for p in pts) - min(p[1] for p in pts)) * s)
        return area, perimeter, float(item.Depth) * abs(d[2]) * s, rect, abs(_cs_compose(m, _cs_axes(item.Position))[2][2]), float(item.Depth) * s

    def qto_slab(self, slab):
        """A slab of one extruded profile (slab_face): Width its thickness, Perimeter, Length and Depth when the profile is a
        rectangle, the profile's area and the volume; Net as Gross when it has no openings, and since 1.33.0 less those of
        create_slab_opening's form (slab_net), else without the net values."""
        face = self.slab_face(slab)
        if face is None:
            return None
        area, perimeter, width, rect = face[:4]
        values = {"Width": ("length", width), "Perimeter": ("length", perimeter), "GrossArea": ("area", area), "GrossVolume": ("volume", area * width)}
        if rect is not None:
            values.update({"Length": ("length", rect[0]), "Depth": ("length", rect[1])})
        if not (getattr(slab, "HasOpenings", None) or ()):
            values.update({"NetArea": ("area", area), "NetVolume": ("volume", area * width)})
        else:
            net = self.slab_net(slab, area, width)
            if net is not None:
                values.update({"NetArea": ("area", net[0]), "NetVolume": ("volume", net[1])})
        return values

    def slab_net(self, slab, area, width):
        """(net area m², net volume m³) of a slab whose openings are all of create_slab_opening's form (slab_hole), from its gross area
        and thickness: an opening through it takes its area within the profile from both, a recess only its volume within the slab;
        None when an opening is of another form."""
        from shapely.ops import unary_union
        f = self.slab_plane(slab, refuse=False)
        if f is None:
            return None
        low, high = sorted(f["faces"])
        through, recesses = [], []
        for rel in getattr(slab, "HasOpenings", None) or ():
            got = self.slab_hole(rel.RelatedOpeningElement, slab, f)
            if got is None:
                return None
            poly, w0, w1 = got
            part = poly.intersection(f["outline"])
            if w0 <= low + 1e-9 and w1 >= high - 1e-9:
                through.append(part)
            else:
                recesses.append((part, max(0.0, min(w1, high) - max(w0, low))))
        s = self.scale
        cut = unary_union(through) if through else None
        holes = cut.area * s * s if cut is not None else 0.0
        hollow = sum((p.difference(cut) if cut is not None else p).area * d for p, d in recesses) * s * s * s
        return area - holes, (area - holes) * width - hollow

    def qto_plate(self, plate):
        """A plate, such as a curtain wall's panel, as a slab (qto_slab): Width its thickness, Perimeter, the area of its face and the
        volume, without the slab's Length and Depth, which Qto_PlateBaseQuantities lacks."""
        values = self.qto_slab(plate)
        return {k: v for k, v in values.items() if k not in ("Length", "Depth")} if values else None

    def right_prism(self, e):
        """slab_face of an element whose one profile is extruded at right angles to it, as create_element, create_stair and the
        curtain walls draw their bodies; None for another form."""
        face = self.slab_face(e)
        return face if face is not None and abs(face[2] - face[5]) <= 1e-9 * max(1.0, face[5]) else None

    def qto_profile(self, e):
        """A column, beam or member of one profile extruded at right angles to it (right_prism), as create_element and the curtain
        walls draw them: Length the extrusion's, CrossSectionArea the profile's, OuterSurfaceArea its sides (perimeter × length),
        GrossSurfaceArea with its two ends and GrossVolume; Net as Gross when it has no openings. None for another form."""
        face = self.right_prism(e)
        if face is None:
            return None
        area, perimeter, length = face[0], face[1], face[5]
        side = perimeter * length
        values = {"Length": ("length", length), "CrossSectionArea": ("area", area), "OuterSurfaceArea": ("area", side),
                  "GrossSurfaceArea": ("area", side + 2.0 * area), "GrossVolume": ("volume", area * length)}
        if not (getattr(e, "HasOpenings", None) or ()):
            values.update({"NetSurfaceArea": ("area", side + 2.0 * area), "NetVolume": ("volume", area * length)})
        return values

    def qto_railing(self, e):
        """A railing along an edge (create_railing): Length its path's, the 'Axis' polylines' (since catalogue 1.34.0 all of them, and
        along their slope, for a railing along a stair, both sides). None for another form, such as a straight railing of
        create_element's shape."""
        reps = e.Representation.Representations if e.Representation else ()
        axis = [r for r in reps if r.RepresentationIdentifier == "Axis" and r.Items and all(x.is_a("IfcPolyline") for x in r.Items)]
        if not axis:
            return None
        length = 0.0
        for line in axis[0].Items:
            pts = [([float(c) for c in p.Coordinates] + [0.0])[:3] for p in line.Points]
            length += sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        return {"Length": ("length", length * self.scale)}

    def qto_flight(self, e, face=None):
        """A stair flight of one profile extruded at right angles to it (right_prism), as create_stair draws it (flight_solid: the
        steps' outline extruded across the width): GrossVolume the profile's area times the extrusion, and NetVolume as Gross when it
        has no openings. None for another form. qto_footing passes the face it has read."""
        face = face or self.right_prism(e)
        if face is None:
            return None
        values = {"GrossVolume": ("volume", face[0] * face[5])}
        if not (getattr(e, "HasOpenings", None) or ()):
            values["NetVolume"] = ("volume", face[0] * face[5])
        return values

    def qto_footing(self, footing):
        """A footing of one profile extruded at right angles to it (right_prism): its volumes as a flight's (qto_flight) and, when it
        stands as create_element draws footings (its profile in the plan, extruded up), Height the extrusion's and for a rectangle
        Length and Width its longer and shorter side; qto_profile's Length would be a standing footing's height. None for another
        form."""
        face = self.right_prism(footing)
        values = self.qto_flight(footing, face) if face is not None else None
        if values and face[4] > 1.0 - 1e-6:
            values["Height"] = ("length", face[5])
            if face[3] is not None:
                values.update({"Length": ("length", max(face[3])), "Width": ("length", min(face[3]))})
        return values

    def qto_roof(self, roof):
        """A roof by its aggregated slabs (create_roof's form): GrossArea and NetArea the sum of their faces, ProjectedArea that sum
        projected to the ground; none when a part is of another form, and no NetArea when one has openings."""
        parts = [o for rel in (getattr(roof, "IsDecomposedBy", None) or ()) for o in (rel.RelatedObjects or ()) if o.is_a("IfcSlab")]
        faces = [self.slab_face(o) for o in parts]
        if not faces or any(f is None for f in faces):
            return None
        gross = sum(f[0] for f in faces)
        values = {"GrossArea": ("area", gross), "ProjectedArea": ("area", sum(f[0] * f[4] for f in faces))}
        if not any(getattr(o, "HasOpenings", None) for o in parts):
            values["NetArea"] = ("area", gross)
        return values

    def qto_filling(self, e):
        """A door or a window by OverallWidth and OverallHeight, which create_opening sets: Width, Height, Perimeter and Area."""
        w, h = getattr(e, "OverallWidth", None), getattr(e, "OverallHeight", None)
        if not w or not h:
            return None
        w, h = float(w) * self.scale, float(h) * self.scale
        return {"Width": ("length", w), "Height": ("length", h), "Perimeter": ("length", 2.0 * (w + h)), "Area": ("area", w * h)}

    # -- LoadBearing, IsExternal, the material's category and the checked property sets (recommendation 13 of the native IFC study,
    # 4, 8 and 9 of the Praxi study): the climate declaration tells its categories apart by them.
    COMMON_SETS = (("IfcWall", "Pset_WallCommon"), ("IfcWallType", "Pset_WallCommon"), ("IfcSlab", "Pset_SlabCommon"),
                   ("IfcSlabType", "Pset_SlabCommon"), ("IfcDoor", "Pset_DoorCommon"), ("IfcWindow", "Pset_WindowCommon"), ("IfcRoof", "Pset_RoofCommon"),
                   ("IfcCurtainWall", "Pset_CurtainWallCommon"), ("IfcCurtainWallType", "Pset_CurtainWallCommon"))
    LENGTH_MEASURES = ("IfcLengthMeasure", "IfcPositiveLengthMeasure", "IfcNonNegativeLengthMeasure")
    ANGLE_MEASURES = ("IfcPlaneAngleMeasure", "IfcPositivePlaneAngleMeasure")
    VALUE_KINDS = {"P_BOUNDEDVALUE": "a bounded value (a range)", "P_LISTVALUE": "a list of values", "P_TABLEVALUE": "a table",
                   "P_REFERENCEVALUE": "a reference to another entity"}
    QUANTITY_MEASURES = {"Q_LENGTH": "IfcLengthMeasure", "Q_AREA": "IfcAreaMeasure", "Q_VOLUME": "IfcVolumeMeasure", "Q_COUNT": "IfcCountMeasure",
                         "Q_WEIGHT": "IfcMassMeasure", "Q_TIME": "IfcTimeMeasure"}

    def material_category(self, op, material):
        """The IfcMaterial.Category assign gives with its material, checked against MATERIAL_CATEGORIES; None without one, and in IFC2X3,
        which has no category (with a note)."""
        category = str(op.get("category") or "").strip().lower() or None
        if category is None:
            return None
        if not material:
            raise DataspatiumError("category goes with a material")
        if category not in self.MATERIAL_CATEGORIES:
            raise DataspatiumError("category must be one of %s, or null" % ", ".join(self.MATERIAL_CATEGORIES))
        if self.m.schema == "IFC2X3":
            self.note_once("IFC2X3 has no material categories, so the category %s of %s was left out" % (category, material))
            return None
        return category

    def note_once(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def element_label(self, e):
        """An element as the notes name it: its ref in this change set, else its id, and its name."""
        ref = next((r["ref"] for r in self.created if r["id"] == e.id() and r.get("ref")), None)
        return "%s %r" % (ref or "#%d" % e.id(), _ifc_text(getattr(e, "Name", None)) or "")

    def property_template(self, name):
        """(template, name) of a set: for one named Pset_... or Qto_... (in any case) IfcOpenShell's template of that name in the file's
        schema and the name as the template spells it; an IFC2X3 file, whose templates lack Pset_Condition and the Qto_ sets, takes
        IFC4's, with a note. A name the schema does not define is an error with the nearest names: a set of the model's own must not
        start with Pset_ or Qto_. For any other name the model's own template of the name (IfcPropertySetTemplate, made by
        define_pset_template) and its spelling there, else (None, name), a set of the model's own without a template."""
        if not name.lower().startswith(("pset_", "qto_")):
            # A set of the project's own whose template the model holds (define_pset_template, 1.30.0) is checked against it.
            own = [t for t in (self.m.by_type("IfcPropertySetTemplate") if self.m.schema != "IFC2X3" else ()) if str(t.Name or "").lower() == name.lower()]
            if own:
                return own[0], str(own[0].Name)
            return None, name
        known = _cs_pset_templates(getattr(self.m, "schema_identifier", None) or self.m.schema)
        template = known.get(name.lower())
        if template is None and self.m.schema == "IFC2X3":
            template = _cs_pset_templates("IFC4").get(name.lower())
            if template is not None:
                self.note_once("%s is not a set of IFC2X3, so it was written as IFC4 defines it" % template.Name)
        if template is None:
            import difflib
            near = difflib.get_close_matches(name, [str(t.Name) for t in known.values()], 5, 0.6)
            raise DataspatiumError("%s is not a property or quantity set of %s%s; a set of your own must not start with Pset_ or Qto_: name it "
                                   "country-origin-project_Name, such as SE-ACME-42_%s" % (name, self.m.schema, "; nearest: " + ", ".join(near) if near else "",
                                                                                            name.split("_", 1)[1] or "Name"))
        return template, str(template.Name)

    def checked_properties(self, template, name, props):
        """{property: value} to write: for a template's set each property spelled as the template has it, with its value checked
        (property_value), and a property the template lacks an error with the nearest names; for a set of the model's own the values as
        they come, but never a number with its unit written after it."""
        out = {}
        props_of = {str(p.Name).lower(): p for p in ((template.HasPropertyTemplates or ()) if template is not None else ()) if p.Name}
        for key, value in props.items():
            key = str(key).strip()
            if not key:
                raise DataspatiumError("every property needs a name")
            if template is None:
                self.no_unit("%s.%s" % (name, key), value)
                out[key] = _ifc_value(value)
                continue
            prop = props_of.get(key.lower())
            if prop is None:
                import difflib
                names = [str(p.Name) for p in template.HasPropertyTemplates or () if p.Name]
                near = difflib.get_close_matches(key, names, 3, 0.6)
                instead = ("add it to the template with define_pset_template" if self.project_template(template) else
                           "put another property in a set of your own, whose name does not start with Pset_ or Qto_")
                raise DataspatiumError("%s has no property %s%s; its properties are %s; %s" % (name, key, " (nearest: %s)" % ", ".join(near) if near else "", ", ".join(names), instead))
            out[str(prop.Name)] = self.property_value(name, prop, value)
        return out

    @staticmethod
    def no_unit(where, value):
        """An error for a text that is a number with its unit written after it ("40 dB")."""
        unit = _cs_unit_in(value)
        if unit is not None:
            raise DataspatiumError("%s: give the number only, without its unit (%s, not %r): IFC gives the property its unit"
                                   % (where, unit[0].replace(",", "."), value))

    def number_of(self, where, value, measure):
        """A value as a number: a number, or a text of a number alone (a decimal comma too); an error for a number with its unit
        after it, or other text."""
        if isinstance(value, bool) or value is None:
            raise DataspatiumError("%s is a number (%s), not %r" % (where, measure, value))
        if isinstance(value, (int, float)):
            return float(value)
        self.no_unit(where, value)
        text = str(value).strip()
        if text.count(",") == 1 and "." not in text:
            text = text.replace(",", ".")
        try:
            number = float(text)
        except ValueError:
            raise DataspatiumError("%s is a number (%s), not %r" % (where, measure, value))
        if not math.isfinite(number):
            raise DataspatiumError("%s is a number (%s), not %r" % (where, measure, value))
        return number

    def base_type(self, measure):
        """The simple type under a measure in the file's schema (STRING, DOUBLE, INT, BOOL, LOGICAL ...), as edit_pset reads it; None
        for an entity or a name the schema lacks."""
        decl = _ifc_declaration(self.schema_def(), measure)
        if decl is None or decl.as_type_declaration() is None:
            return None
        try:
            return self.m.create_entity(measure).attribute_type(0)
        except Exception:
            return None

    def property_value(self, pset, prop, value):
        """One value checked against its property template, as the file takes it. A boolean is true or false (also as the text true or
        false). A measure is a number, without a unit written after it: above zero for a positive measure, at least zero for a
        non-negative one and 0 to 1 for a normalised ratio, a whole number for an integer or a count; lengths, areas and volumes come in
        metres, m² and m³ and angles in degrees, and are written in the file's units. A label or an identifier is text without a unit
        after a number (a number becomes its text), a date YYYY-MM-DD, and an enumeration one of its values in any case. A quantity
        (Q_LENGTH, Q_AREA ...) is a number of zero or more in the same units. A bounded, list, table or reference value is refused:
        set_properties writes single values. A measure the file's schema lacks (IFC4's date in IFC2X3) is written as a label or a real."""
        where = "%s.%s" % (pset, prop.Name)
        kind = str(prop.TemplateType or "P_SINGLEVALUE").strip()
        measure = str(prop.PrimaryMeasureType or "").strip() or None
        if kind.startswith("Ifc"):  # three properties of IFC4's templates name their measure as the template type
            kind, measure = "P_SINGLEVALUE", measure or kind
        per = {"length": self.scale, "area": self.unit_scale("AREAUNIT"), "volume": self.unit_scale("VOLUMEUNIT")}
        if kind.startswith("Q_"):
            number = self.number_of(where, value, kind)
            if number < 0:
                raise DataspatiumError("%s is a quantity of zero or more, not %g" % (where, number))
            if kind == "Q_COUNT" and number != int(number):
                raise DataspatiumError("%s is a count, a whole number, not %g" % (where, number))
            # As a measure, so that edit_qto takes the quantity's class from it (IfcLengthMeasure gives IfcQuantityLength).
            spelled = self.QUANTITY_MEASURES.get(kind, "IfcLengthMeasure")
            if kind == "Q_COUNT":
                return self.m.create_entity(spelled, int(number) if self.base_type(spelled) == "INT" else float(int(number)))  # an integer in IFC4.3
            return self.m.create_entity(spelled, round(number / per.get(kind[2:].lower(), 1.0), 9))
        if kind == "P_ENUMERATEDVALUE":
            enumerators = prop.Enumerators
            items = [str(getattr(v, "wrappedValue", v)) for v in ((enumerators.EnumerationValues or ()) if enumerators is not None else ())]
            hit = None if isinstance(value, bool) else next((i for i in items if i.lower() == str(value).strip().lower()), None)
            if hit is None:
                raise DataspatiumError("%s takes one of %s, not %r" % (where, ", ".join(items), value))
            return ("enum", hit, "IfcLabel", str(getattr(enumerators, "Name", None) or "PEnum_" + str(prop.Name)), items)
        if kind != "P_SINGLEVALUE":
            raise DataspatiumError("%s is %s, which set_properties does not write; leave it out" % (where, self.VALUE_KINDS.get(kind, kind)))
        measure = measure or "IfcLabel"
        base = self.base_type(measure)
        if base is None and _ifc_declaration(self.schema_def(), measure) is None:  # a measure of a later schema
            base = "BOOL" if measure in ("IfcBoolean", "IfcLogical") else "STRING" if measure in ("IfcDate", "IfcDateTime", "IfcTime", "IfcDuration", "IfcURIReference") else "DOUBLE"
            spelled = {"BOOL": "IfcBoolean", "STRING": "IfcLabel"}.get(base, "IfcReal")
        else:
            spelled = measure
        if base in ("BOOL", "LOGICAL"):
            flag = value if isinstance(value, bool) else {"true": True, "false": False}.get(str(value).strip().lower())
            if flag is None:
                raise DataspatiumError("%s is true or false, not %r" % (where, value))
            return self.m.create_entity(spelled, flag)
        if base in ("DOUBLE", "INT"):
            number = self.number_of(where, value, measure)
            whole = base == "INT" or "Count" in measure
            if whole and number != int(number):
                raise DataspatiumError("%s is a whole number (%s), not %g" % (where, measure, number))
            if ("Positive" in measure and number <= 0) or ("NonNegative" in measure and number < 0) or (measure == "IfcNormalisedRatioMeasure" and not 0 <= number <= 1):
                raise DataspatiumError("%s is %s (%s), not %g" % (where, "0 to 1" if "Normalised" in measure else "above zero" if "Positive" in measure else "zero or more", measure, number))
            if measure in self.LENGTH_MEASURES:
                number /= per["length"]
            elif measure == "IfcAreaMeasure":
                number /= per["area"]
            elif measure == "IfcVolumeMeasure":
                number /= per["volume"]
            elif measure in self.ANGLE_MEASURES:
                number = math.radians(number) / self.unit_scale("PLANEANGLEUNIT")
            return self.m.create_entity(spelled, int(number) if base == "INT" else round(float(number), 12))
        if base == "STRING":
            if isinstance(value, bool) or value is None:
                raise DataspatiumError("%s is text (%s), not %r" % (where, measure, value))
            text = (str(int(value)) if float(value).is_integer() else repr(float(value))) if isinstance(value, (int, float)) else str(value).strip()
            if measure == "IfcDate" and not (len(text) == 10 and text[4] == "-" and text[7] == "-" and text.replace("-", "").isdigit()):
                raise DataspatiumError("%s is a date, YYYY-MM-DD, not %r" % (where, value))
            if measure in ("IfcLabel", "IfcIdentifier"):
                self.no_unit(where, text)
                text = text[:255]
            return self.m.create_entity(spelled, text)
        raise DataspatiumError("%s is a %s, which set_properties does not write; leave it out" % (where, measure))

    def put_properties(self, e, template, name, values):
        """Checked values on one element or type: a Qto_ set as an IfcElementQuantity (add_qto, edit_qto), another as an IfcPropertySet.
        The element's own set of the name is edited, never its type's, and one it shares with other elements is first made its own
        (unshare_pset); an enumeration is written as an IfcPropertyEnumeratedValue unless the set holds it as a single value already.
        Returns the set written."""
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        qto = template is not None and name.lower().startswith("qto_")
        own = el.get_psets(e, psets_only=not qto, qtos_only=qto, should_inherit=False).get(name)
        pset = self.m.by_id(own["id"]) if own and own.get("id") else None
        rels = (getattr(pset, "DefinesOccurrence", None) or getattr(pset, "PropertyDefinitionOf", None) or ()) if pset is not None else ()
        if not e.is_a("IfcTypeObject") and sum(len(r.RelatedObjects or ()) for r in rels) > 1:
            pset = ifcopenshell.api.pset.unshare_pset(self.m, products=[e], pset=pset)[0]
        # Every value is typed already (property_value), so the API needs no template: IFC2X3 writes IFC4's sets as well.
        if qto:
            pset = pset or ifcopenshell.api.pset.add_qto(self.m, product=e, name=name)
            ifcopenshell.api.pset.edit_qto(self.m, qto=pset, properties=values)
            return pset
        pset = pset or ifcopenshell.api.pset.add_pset(self.m, product=e, name=name)
        held = {str(p.Name): p for p in (getattr(pset, "HasProperties", None) or ())}
        out = {}
        for key, value in values.items():
            if isinstance(value, tuple) and value and value[0] == "enum":
                _, hit, measure, enum_name, items = value
                prop = held.get(key)
                if prop is not None and prop.is_a("IfcPropertyEnumeratedValue"):
                    value = [hit]  # edit_pset keeps the property's enumeration
                elif prop is not None:
                    value = self.m.create_entity(measure, hit)  # the set holds it as a single value
                else:
                    value = self.m.create_entity("IfcPropertyEnumeratedValue", Name=key, EnumerationValues=[self.m.create_entity(measure, hit)],
                                                 EnumerationReference=self.enumeration(enum_name, measure, items))
            out[key] = value
        ifcopenshell.api.pset.edit_pset(self.m, pset=pset, properties=out)
        return pset

    def enumeration(self, name, measure, items):
        """The file's IfcPropertyEnumeration of the name and values, made once: its name is unique in the file."""
        for e in self.m.by_type("IfcPropertyEnumeration"):
            if str(e.Name or "") == name:
                return e if [str(getattr(v, "wrappedValue", v)) for v in (e.EnumerationValues or ())] == list(items) else None
        return self.m.create_entity("IfcPropertyEnumeration", Name=name, EnumerationValues=[self.m.create_entity(measure, i) for i in items])

    def own_value(self, e, pset, prop):
        """The value of a property in the element's (or the type's) own set, not inherited; None when it has none."""
        import ifcopenshell.util.element as el
        return el.get_psets(e, psets_only=True, should_inherit=False).get(pset, {}).get(prop)

    def common_set(self, e):
        return next((name for cls, name in self.COMMON_SETS if e.is_a(cls)), None)

    def put_common(self, e, prop, value):
        """One property of the element's or type's common set (Pset_WallCommon ...), through the template check."""
        template, name = self.property_template(self.common_set(e))
        self.put_properties(e, template, name, self.checked_properties(template, name, {prop: value}))
        self.touch(e)

    STATUSES = ("NEW", "EXISTING", "DEMOLISH", "TEMPORARY")

    def mark_common(self, e, op):
        """Keep the load_bearing (true, false or null) and the status (NEW, EXISTING, DEMOLISH, TEMPORARY or null) of a create step for
        write_marked; a partition is not load-bearing."""
        value = op.get("load_bearing")
        if value is not None:
            if not isinstance(value, bool):
                raise DataspatiumError("load_bearing must be true, false or null (not given)")
            if value and op.get("partition") is True:
                raise DataspatiumError("partition true makes a non-load-bearing wall; leave partition out for a load-bearing wall")
            self.marks["LoadBearing"][e.id()] = value
        status = str(op.get("status") or "").strip().upper() or None
        if status is not None:
            if status not in self.STATUSES:
                raise DataspatiumError("status must be %s, or null" % ", ".join(self.STATUSES))
            self.marks["Status"][e.id()] = status

    @staticmethod
    def plain(value):
        """A property value as get_psets gives it, an enumeration's one value unwrapped."""
        return value[0] if isinstance(value, (list, tuple)) and len(value) == 1 else value

    def write_marked(self, prop):
        """LoadBearing or Status of the elements whose create step gave it (mark_common). An element without a type gets it on itself.
        A typed element's type gets it when the type has none and every occurrence of the type says the same, from its step or its
        own set; otherwise each element gets its own, unless the type says the same already. Nothing for null: the app never guesses
        whether a part bears load or what its status is. A common set whose template in the file's schema lacks the property
        (Status in IFC2X3) is left alone, with a note."""
        import ifcopenshell.util.element as el
        groups = {}
        for i, value in self.marks[prop].items():
            try:
                e = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            t = el.get_type(e)
            groups.setdefault(t.id() if t is not None else -i, (t, []))[1].append((e, value))
        for t, items in groups.values():
            name = self.common_set(items[0][0])
            template = self.property_template(name)[0]
            if template is not None and not any(str(p.Name) == prop for p in template.HasPropertyTemplates or ()):
                self.note_once("%s has no %s in %s, so it was left out" % (name, prop, self.m.schema))
                continue
            on_type = None
            if t is not None:
                said = {e.id(): value for e, value in items}
                on_type = self.plain(self.own_value(t, name, prop))
                values = {said[o.id()] if o.id() in said else self.plain(self.own_value(o, name, prop)) for o in el.get_types(t)}
                if on_type is None and len(values) == 1 and None not in values:
                    self.put_common(t, prop, values.pop())
                    continue
            for e, value in items:
                if on_type is None or on_type != value:
                    self.put_common(e, prop, value)

    def roof_slab(self, e):
        import ifcopenshell.util.element as el
        try:
            return str(el.get_predefined_type(e) or "") == "ROOF"
        except Exception:
            return str(getattr(e, "PredefinedType", None) or "") == "ROOF"

    def set_external(self, e, value):
        """IsExternal on an element, in its common set; the element's value afterwards. A value the element had before the change set
        (not one set_properties wrote in it) is kept, with a note when the app's differs."""
        name = self.common_set(e)
        if name is None:
            return value
        own = self.own_value(e, name, "IsExternal")
        if own is not None and (e.id(), name, "IsExternal") not in self.written:
            if bool(own) != value:
                self.note_once("%s %s keeps the model's IsExternal %s; the topology says %s" % (e.is_a(), self.element_label(e), str(bool(own)).lower(), str(value).lower()))
            return bool(own)
        if own is None or bool(own) != value:
            self.put_common(e, "IsExternal", value)
        return value

    def write_external(self):
        """IsExternal at the end of apply. The walls the change set created or changed are external when they run along the outer
        boundary of their storey's topology (_ifc_topology: the union of its rooms, a courtyard's walls too) and internal when they
        bound its rooms otherwise, and the doors and windows in them take their wall's value; on a storey whose walls do not close,
        or that has walls the topology cannot read, they are left alone, and so is a wall that bounds no room, with a note. A curtain
        wall counts as a wall (Pset_CurtainWallCommon; its parts are parts of it). The roof slabs and roofs the change set created or
        changed are external. A value that was in the model already stays (set_external)."""
        walls, storeys = [], {}
        for i in dict.fromkeys([r["id"] for r in self.created] + list(self.changed)):
            try:
                e = self.m.by_id(i)
            except Exception:
                continue  # deleted later in the change set
            if e.is_a("IfcRoof") or (e.is_a("IfcSlab") and self.roof_slab(e)):
                self.set_external(e, True)
            elif e.is_a("IfcWall") or e.is_a("IfcCurtainWall"):
                s = self.container(e)
                if s is not None and s.is_a("IfcBuildingStorey"):
                    walls.append((e, s.id()))
                    storeys.setdefault(s.id(), s)
        if not walls:
            return
        found = {rec["_storey"].id(): rec for rec in _ifc_topology(self.m, storeys={_ifc_text(s.Name) for s in storeys.values()}, shapes=True)}
        for sid, s in storeys.items():
            rec = found.get(sid)
            mine = [w for w, at in walls if at == sid]
            why = ("the app could not read its walls" if rec is None else "%d of its walls could not be read" % rec["unread"] if rec["unread"]
                   else "%d wall ends stand open" % len(rec["dangles"]) if rec["dangles"] else "its walls enclose no room" if not rec["closed"] else None)
            if why is not None:
                self.note_once("IsExternal was left out on the walls of storey %s that the change set made or changed, and on their doors and windows: "
                          "%s, so the app cannot tell outside from inside" % (_ifc_text(s.Name), why))
                continue
            outer = {x["wall"] for x in rec["external"]}
            inner = {w for room in rec["rooms"] for w in room["walls"]} - outer
            alone = []
            for w in mine:
                if w.id() not in outer and w.id() not in inner:
                    alone.append(w)
                    continue
                value = self.set_external(w, w.id() in outer)
                for f in self.fillings(w):
                    self.set_external(f, value)
            if alone:
                self.note_once("IsExternal was left out on walls %s of storey %s: they bound no room" % (", ".join(self.element_label(w) for w in alone), _ifc_text(s.Name)))

    def apply(self, ops):
        if not isinstance(ops, list):
            raise DataspatiumError("the change set must be a list of operations")
        if self.m.schema == "IFC2X3" and self.owner is None:
            raise DataspatiumError("the IFC2X3 file has no owner history to give new entities")
        if self._top_before is None:
            self._top_before = int(self.m.get_max_id() or 0)
        previous = self.owner_settings()
        try:
            self.apply_all(ops)
            mark = self.step_mark()
            with self.deriving(0):
                self.finish()
                self.owner_copies(mark["top"])
        finally:
            self.restore_owner_settings(previous)
        if self.owner is not None:
            # The API makes some relationships without an owner history; IFC2X3 requires one on every IfcRoot.
            for e in self.m.by_type("IfcRoot"):
                if e.OwnerHistory is None:
                    e.OwnerHistory = self.owner
        self.stamp_history()
        self.step_log.append(self.step_record(mark, 0, None))

    HISTORY_TEXT = 255

    def checked_history(self, history):
        """The change set's owner history as the host gives it, or None: {"application": {"identifier", "name", "version",
        "developer"} (texts of 1 to HISTORY_TEXT characters), "time": seconds since 1970 (optional; the time of apply)}."""
        if history is None:
            return None
        app = history.get("application") if isinstance(history, dict) else None
        if not isinstance(app, dict) or any(not isinstance(app.get(k), str) or not app[k].strip() or len(app[k]) > self.HISTORY_TEXT
                                            for k in ("identifier", "name", "version", "developer")):
            raise DataspatiumError("history needs an application with identifier, name, version and developer, texts of 1 to %d characters" % self.HISTORY_TEXT)
        when = history.get("time")
        if when is not None and (isinstance(when, bool) or not isinstance(when, int) or when < 0):
            raise DataspatiumError("history's time must be whole seconds since 1970")
        return {"application": {k: app[k].strip() for k in ("identifier", "name", "version", "developer")}, "time": when}

    def history_application(self):
        """The IfcApplication of the history, with its developer organisation (the file's of the same identification, else a new
        one). IFC's rules make ApplicationIdentifier unique in a file (UR1) and the full name with the version too (UR2), so the
        file's application of the same version and identifier or full name is taken; when the file has the identifier with another
        version, the new one is identified with its version as well ("Dataspatium 0.4.0")."""
        a = self.history["application"]
        apps = list(self.m.by_type("IfcApplication"))
        identifier = a["identifier"]
        if any(x.ApplicationIdentifier == identifier and x.Version != a["version"] for x in apps):
            identifier = ("%s %s" % (identifier, a["version"]))[:self.HISTORY_TEXT]
        for x in apps:
            if x.Version == a["version"] and (x.ApplicationIdentifier in (a["identifier"], identifier) or x.ApplicationFullName == a["name"]):
                return x
        developer = next((o for o in self.m.by_type("IfcOrganization") if o[0] == a["developer"]), None)
        if developer is None:
            developer = self.m.create_entity("IfcOrganization", a["developer"], a["developer"])  # Identification (Id in IFC2X3), Name
        return self.m.create_entity("IfcApplication", developer, a["version"], a["name"], identifier)

    def neutral_user(self, organisation):
        """The owning user that names no person: the person "user" (family name "User", no given name, no addresses) of the
        application's developer, the file's own when it has it."""
        def neutral(p):
            return p[0] == "user" and p.FamilyName == "User" and not p.GivenName and not getattr(p, "Addresses", None)
        for pao in self.m.by_type("IfcPersonAndOrganization"):
            if neutral(pao.ThePerson) and pao.TheOrganization == organisation:
                return pao
        person = next((p for p in self.m.by_type("IfcPerson") if neutral(p)), None) or self.m.create_entity("IfcPerson", "user", "User")
        return self.m.create_entity("IfcPersonAndOrganization", person, organisation)

    def stamp_history(self):
        """The change set's own owner history, when it was made with `history`. The IfcRoot instances it made share one
        IfcOwnerHistory ADDED, with the change set's time as CreationDate and LastModifiedDate (IFC4's CorrectChangeAction wants the
        latter). Each element it changed gets a MODIFIED copy of the history it had, one per history: the owning user, the owning
        application and the creation date kept, the change set's time as LastModifiedDate and the application as
        LastModifyingApplication. What is added, and a changed element without a history, is owned by the neutral user
        (neutral_user), never by the person who made the change, so no personal data comes in. Histories nothing refers to any more
        are removed, except the file's first, which IFC2X3 lends to new instances."""
        if not self.history:
            return
        import time
        now = int(self.history["time"] if self.history["time"] is not None else time.time())
        app = self.history_application()
        users = []

        def user():
            if not users:
                users.append(self.neutral_user(app.ApplicationDeveloper))
            return users[0]

        old = {}
        added = None
        for e in self.m.by_type("IfcRoot"):
            if e.id() <= self._top_before:
                continue
            if added is None:
                added = self.m.create_entity("IfcOwnerHistory", OwningUser=user(), OwningApplication=app, State="READWRITE", ChangeAction="ADDED",
                                             LastModifiedDate=now, LastModifyingApplication=app, CreationDate=now)
            if e.OwnerHistory is not None and e.OwnerHistory != added:
                old[e.OwnerHistory.id()] = e.OwnerHistory
            e.OwnerHistory = added
        modified = {}
        for rec in list(self.changed.values()):
            try:
                e = self.m.by_id(rec["id"])
            except RuntimeError:
                continue
            if e.id() <= 0 or e.id() > self._top_before or not e.is_a("IfcRoot"):
                continue
            was = e.OwnerHistory
            key = was.id() if was is not None else 0
            if key not in modified:
                modified[key] = self.m.create_entity(
                    "IfcOwnerHistory", OwningUser=was.OwningUser if was is not None else user(),
                    OwningApplication=was.OwningApplication if was is not None else app, State="READWRITE", ChangeAction="MODIFIED",
                    LastModifiedDate=now, LastModifyingApplication=app,
                    CreationDate=was.CreationDate if was is not None and was.CreationDate is not None else now)
            if was is not None:
                old[was.id()] = was
            e.OwnerHistory = modified[key]
        for h in old.values():
            if h != self.owner and h not in modified.values() and not self.m.get_total_inverses(h):
                self.m.remove(h)

    def apply_all(self, ops):
        for i, op in enumerate(ops):
            name = op.get("tool") if isinstance(op, dict) else None
            fn = getattr(self, "op_" + str(name), None) if name else None
            if fn is None:
                raise DataspatiumError("step %d: unknown operation %r" % (i + 1, name))
            mark = self.step_mark()
            self._squared = []
            try:
                with self.deriving(self.steps_done + 1):
                    fn(op)
                    self.owner_copies(mark["top"])
            except DataspatiumError as exc:
                self.unsquare()
                exc.args = ("step %d (%s): %s" % (i + 1, name, exc),)  # the same error, so that its global_id stays
                raise
            except Exception as exc:
                self.unsquare()
                raise DataspatiumError("step %d (%s): %s: %s" % (i + 1, name, type(exc).__name__, exc))
            self.drop_squared()
            self.steps_done += 1
            self.step_log.append(self.step_record(mark, self.steps_done, name))

    STEP_LOG_CLASSES = 40  # the most classes a step's record names; the rest are counted in "more"

    def step_mark(self):
        """Where the model and the change set's lists stand before a step, for step_record."""
        self._step_touched = set()
        return {"top": int(self.m.get_max_id() or 0), "created": len(self.created), "deleted": len(self.deleted)}

    def made_since(self, top):
        """The classes of the instances made after the STEP id `top` that the model still holds, guards left out, as two lists of
        [class, count], the most made first: the rooted ones (IfcRoot: objects, types, relationships, property sets) and the
        resources (geometry, placements, values, materials). IfcOpenShell never gives an id out twice while a model is open, so
        these are what was made since."""
        rooted, resources = {}, {}
        for i in range(int(top) + 1, int(self.m.get_max_id() or 0) + 1):
            try:
                e = self.m.by_id(i)
            except RuntimeError:  # made and removed again
                continue
            if not _ifc_is_guard(e):
                counts = rooted if e.is_a("IfcRoot") else resources
                counts[e.is_a()] = counts.get(e.is_a(), 0) + 1
        order = lambda counts: sorted(([k, n] for k, n in counts.items()), key=lambda x: (-x[1], x[0]))  # noqa: E731
        return order(rooted), order(resources)

    def step_record(self, mark, step, tool):
        """What a step did in IFC since its step_mark, so that a person can see that the model is written the standard's way:
        {step, tool, made and resources: [[class, count]] of the rooted instances and the resources it made (at most
        STEP_LOG_CLASSES classes each, the rest counted in `more`), instances: how many it made in all, created, changed and
        deleted: the STEP ids of the elements it created, changed and deleted}. The work after the steps is step 0 with tool None."""
        made, resources = self.made_since(mark["top"])
        cap = self.STEP_LOG_CLASSES
        created = [r["id"] for r in self.created[mark["created"]:]]
        new = set(created)
        return {"step": step, "tool": tool, "made": made[:cap], "resources": resources[:cap],
                "more": sum(n for _, n in made[cap:] + resources[cap:]), "instances": sum(n for _, n in made + resources),
                "created": created, "changed": sorted(i for i in self._step_touched if i not in new),
                "deleted": [r["id"] for r in self.deleted[mark["deleted"]:]]}

    def deriving(self, step):
        """While the block runs, the GlobalIds made in this thread are derived for the step (derived_global_id), when the change
        set has an id; a derived GlobalId the model already has is refused with a ModelOpsError whose ``global_id`` names it."""
        cs = self

        class Deriving:
            def __enter__(self):
                self.previous = getattr(_GUIDS, "take", None)
                if cs.changeset_id is not None:
                    _guid_hold()
                    _GUIDS.take = cs.taker(step)

            def __exit__(self, *exc):
                _GUIDS.take = self.previous
                return False

        return Deriving()

    def taker(self, step):
        count = [0]

        def take():
            if step == 0:
                self._after_steps += 1
                n = self._after_steps
            else:
                count[0] += 1
                n = count[0]
            g = derived_global_id(self.changeset_id, step, n)
            try:
                taken = self.m.by_guid(g) is not None
            except Exception:
                taken = False
            if taken:
                exc = DataspatiumError("the GlobalId %s that this step derives from the change set id %r is in the model already: "
                                       "the change set was applied to it before" % (g, self.changeset_id))
                exc.global_id = g
                raise exc
            self.derived.append([step, n, g])
            return g
        return take

    def global_ids(self):
        """The GlobalIds the change set derived, as [step, n, class, GlobalId], where the class is None for one the model does not
        hold (made and then not used)."""
        out = []
        for step, n, g in self.derived:
            try:
                e = self.m.by_guid(g)
            except Exception:
                e = None
            out.append([step, n, e.is_a() if e is not None else None, g])
        return out

    def findings(self, limit=50):
        """The schema check of the whole model: (findings, number of errors)."""
        import ifcopenshell.validate
        logger = ifcopenshell.validate.json_logger()
        try:
            ifcopenshell.validate.validate(self.m, logger, express_rules=False)
        except Exception as exc:
            return [{"level": "error", "ifc_class": None, "id": None, "attribute": None, "message": "validation failed: %s" % exc}], 1
        out = []
        errors = 0
        for s in logger.statements:
            if not isinstance(s, dict):
                continue
            level = str(s.get("level", "")).lower()
            inst = s.get("instance")
            if level == "error":
                errors += 1
            if len(out) < limit:
                out.append({"level": level, "ifc_class": inst.is_a() if inst is not None else None, "id": inst.id() if inst is not None else None,
                            "attribute": _ifc_text(s.get("attribute")), "message": str(s.get("message", ""))})
        return out, errors


# ---- the building's topology (decision F46 a) -------------------------------------------------------
# The walls' centrelines per storey become rooms with shapely (which comes with IfcOpenShell): the line ends are snapped to each
# other within a tolerance, the lines noded and polygonized. Rooms that share a stretch of boundary border each other, the walls
# along the rooms' union are the external walls with the compass sector they face, and the lines' free ends are the open ends
# that a closed storey cannot have. Lengths are metres, coordinates the model's plan.

TOPOLOGY_MAX_WALLS = 2000


TOPOLOGY_MIN_ROOM = 0.5  # m²; smaller polygons are slivers between lines, not rooms


TOPOLOGY_MIN_WIDTH = 0.5  # m; so are narrower ones, such as the gap between the layers of a wall


_FACINGS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def _topo_north(model):
    """(a, b, source): the model's plan turned to the map, east = a*dx - b*dy and north = b*dx + a*dy. From IfcMapConversion's
    XAxisAbscissa and XAxisOrdinate when the file has one (it takes precedence over TrueNorth, as IFC 4.3 says), else from the
    model context's TrueNorth, else the model's +y is north."""
    contexts = [c for c in model.by_type("IfcGeometricRepresentationContext") if not c.is_a("IfcGeometricRepresentationSubContext")]
    context = next((c for c in contexts if (c.ContextType or "Model") == "Model"), contexts[0] if contexts else None)
    try:
        conversions = model.by_type("IfcMapConversion")
    except Exception:  # IFC2X3 has no IfcMapConversion
        conversions = []
    own = [c for c in conversions if context is not None and c.SourceCRS is not None and c.SourceCRS.id() == context.id()]
    conversion = own[0] if own else (conversions[0] if len(conversions) == 1 else None)
    if conversion is not None:
        a = 1.0 if conversion.XAxisAbscissa is None else float(conversion.XAxisAbscissa)
        b = 0.0 if conversion.XAxisOrdinate is None else float(conversion.XAxisOrdinate)
        if math.hypot(a, b) > 0:
            return a / math.hypot(a, b), b / math.hypot(a, b), "map"
    north = getattr(context, "TrueNorth", None) if context is not None else None
    if north is not None:
        r = [float(v) for v in north.DirectionRatios] + [0.0, 0.0]
        if math.hypot(r[0], r[1]) > 0:
            return r[1] / math.hypot(r[0], r[1]), r[0] / math.hypot(r[0], r[1]), "true_north"
    return 1.0, 0.0, "model"


def _topo_point(p):
    """A shapely point of (x, y)."""
    from shapely.geometry import Point
    return Point(float(p[0]), float(p[1]))


def _topo_facing(dx, dy, north):
    """The compass sector (N, NE, ... NW) a direction in the plan points to."""
    a, b = north[0], north[1]
    bearing = math.degrees(math.atan2(a * dx - b * dy, b * dx + a * dy)) % 360.0
    return _FACINGS[int((bearing + 22.5) // 45.0) % 8]


def _topo_curve(item):
    """The (x, y) points of an axis curve in its own coordinates: an IfcPolyline, an IfcIndexedPolyCurve or an IfcTrimmedCurve of an
    IfcLine; None for another curve."""
    if item.is_a("IfcPolyline"):
        return [(float(p.Coordinates[0]), float(p.Coordinates[1])) for p in item.Points]
    if item.is_a("IfcIndexedPolyCurve"):
        coords = [(float(c[0]), float(c[1])) for c in item.Points.CoordList]
        if not getattr(item, "Segments", None):
            return coords
        out = []
        for segment in item.Segments:
            for i in segment.wrappedValue:
                if not out or out[-1] != coords[int(i) - 1]:
                    out.append(coords[int(i) - 1])
        return out
    if item.is_a("IfcTrimmedCurve") and item.BasisCurve.is_a("IfcLine"):
        line = item.BasisCurve
        p0 = [float(v) for v in line.Pnt.Coordinates]
        o = [float(v) for v in line.Dir.Orientation.DirectionRatios]
        step = float(line.Dir.Magnitude) / (math.sqrt(sum(v * v for v in o)) or 1.0)

        def at(trim):
            for t in trim:
                if hasattr(t, "is_a") and t.is_a("IfcCartesianPoint"):
                    return float(t.Coordinates[0]), float(t.Coordinates[1])
            for t in trim:
                u = float(getattr(t, "wrappedValue", t))  # an IfcParameterValue along the line
                return p0[0] + u * step * o[0], p0[1] + u * step * o[1]
            return None
        ends = at(item.Trim1), at(item.Trim2)
        return list(ends) if ends[0] and ends[1] else None
    return None


def _topo_axis(wall, scale):
    """The wall's 'Axis' representation in plan, in metres in world coordinates through its placement; None without one."""
    import ifcopenshell.util.placement as placement
    rep = getattr(wall, "Representation", None)
    for r in (rep.Representations if rep is not None else ()):
        if (r.RepresentationIdentifier or "") != "Axis":
            continue
        for item in (r.Items or ()):
            pts = _topo_curve(item)
            if pts and len(pts) >= 2:
                m = (getattr(placement, "get_local_placement", None) or placement.get_placement)(wall.ObjectPlacement)  # get_placement since IfcOpenShell 0.9.1
                return [((m[0][0] * x + m[0][1] * y + m[0][3]) * scale, (m[1][0] * x + m[1][1] * y + m[1][3]) * scale) for x, y in pts]
    return None


def _topo_curtain(e, scale):
    """Whether an element is a curtain wall that the topology reads as a wall: one with an 'Axis' (create_element draws it so). One
    without, as other programs often write them, is left out rather than counted as a wall the topology cannot read."""
    if not e.is_a("IfcCurtainWall"):
        return False
    try:
        return bool(_topo_axis(e, scale))
    except Exception:
        return False


def _topo_thickness(wall, scale):
    """The wall's thickness in metres: the narrow side of an extruded rectangle, else its material layers; None when unknown."""
    rep = getattr(wall, "Representation", None)
    for r in (rep.Representations if rep is not None else ()):
        for item in (r.Items or ()):
            if item.is_a("IfcExtrudedAreaSolid") and item.SweptArea.is_a("IfcRectangleProfileDef"):
                return min(float(item.SweptArea.XDim), float(item.SweptArea.YDim)) * scale
    try:
        import ifcopenshell.util.element as el
        mat = el.get_material(wall)
        layers = mat.ForLayerSet if mat is not None and mat.is_a("IfcMaterialLayerSetUsage") else mat
        if layers is not None and layers.is_a("IfcMaterialLayerSet"):
            return sum(float(x.LayerThickness or 0) for x in layers.MaterialLayers) * scale or None
    except Exception:
        pass
    return None


def _topo_settings():
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    try:
        settings.set("disable-opening-subtractions", True)  # the footprint needs no openings, and the booleans are slow
    except Exception:
        pass
    return settings


def _topo_footprint(wall, settings):
    """(centreline, width) from the body's footprint: its vertices (world coordinates, metres) projected to the plan, their minimum
    rotated rectangle and its long axis."""
    import ifcopenshell.geom
    import ifcopenshell.util.shape as shape_util
    import shapely
    verts = shape_util.get_vertices(ifcopenshell.geom.create_shape(settings, wall).geometry)
    if len(verts) < 2:
        return None, None
    rect = shapely.oriented_envelope(shapely.MultiPoint([(float(v[0]), float(v[1])) for v in verts]))
    if rect.geom_type == "LineString":
        return [rect.coords[0], rect.coords[-1]], 0.0
    if rect.geom_type != "Polygon" or rect.is_empty:
        return None, None
    c = list(rect.exterior.coords)

    def mid(p, q):
        return (p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0
    if math.dist(c[0], c[1]) >= math.dist(c[1], c[2]):
        return [mid(c[0], c[3]), mid(c[1], c[2])], math.dist(c[1], c[2])
    return [mid(c[0], c[1]), mid(c[3], c[2])], math.dist(c[0], c[1])


def _topo_cross(p, d, a, b):
    """(t, x): where the line through p along the unit vector d crosses the line through a and b, p + t * d; None when parallel."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    den = d[0] * ry - d[1] * rx
    if abs(den) < 1e-9 * (math.hypot(rx, ry) or 1.0):
        return None
    t = ((a[0] - p[0]) * ry - (a[1] - p[1]) * rx) / den
    return t, (round(p[0] + t * d[0], 6), round(p[1] + t * d[1], 6))


def _topo_pairs(pts, radius):
    """The pairs (distance, a, b) of points at most radius apart, closest first, found on a grid of cells radius wide."""
    cells = {}
    size = max(radius, 1e-6)
    out = []
    for n, p in enumerate(pts):
        cx, cy = math.floor(p[0] / size), math.floor(p[1] / size)
        for cell in [(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]:
            out.extend((math.dist(pts[m], p), m, n) for m in cells.get(cell, ()) if math.dist(pts[m], p) <= radius)
        cells.setdefault((cx, cy), []).append(n)
    return sorted(out)


def _topo_snap(lines, tol, widths=None):
    """The lines with their ends snapped, in three steps. Ends that coincide within a centimetre meet at their mean. Another end goes
    along its own line, extended or trimmed, to the nearest crossing with a line near it (a T junction; or a corner, where that
    line's free end goes there too, as when both walls of a corner stop at the other's face), moving at most half the thickness of
    the wall it meets plus 0.05 m, and never more than tol. Ends still free pair up within tol, closest first, unless their walls run
    side by side as the layers of a wall do. A point that lands inside a line is inserted in it, so that noding joins the two exactly."""
    from shapely.geometry import LineString, Point
    from shapely.strtree import STRtree
    out = [[(round(float(c[0]), 6), round(float(c[1]), 6)) for c in line] for line in lines]
    reach = [min(tol, float(w or 0.2) / 2.0 + 0.05) for w in (widths or [None] * len(out))]
    ends = [(i, k) for i in range(len(out)) for k in (0, -1)]

    def end(m):
        return out[ends[m][0]][ends[m][1]]

    def direction(m):
        """The unit vector along the line out of its end m, or None."""
        i, k = ends[m]
        p, q = out[i][k], (out[i][1] if k == 0 else out[i][-2])
        n = math.dist(p, q)
        return ((p[0] - q[0]) / n, (p[1] - q[1]) / n) if n > 0 else None

    def meet(group):
        mean = (round(sum(end(m)[0] for m in group) / len(group), 6), round(sum(end(m)[1] for m in group) / len(group), 6))
        for m in group:
            out[ends[m][0]][ends[m][1]] = mean

    parent = list(range(len(ends)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for _, a, b in _topo_pairs([end(m) for m in range(len(ends))], 0.01):
        parent[find(a)] = find(b)
    groups = {}
    for m in range(len(ends)):
        groups.setdefault(find(m), []).append(m)
    free = {g[0] for g in groups.values() if len(g) == 1}
    for g in groups.values():
        if len(g) > 1:
            meet(g)
    geoms = [LineString(c) for c in out]
    tree = STRtree(geoms)
    inserted = {}
    for m in sorted(free):
        d = direction(m)
        if m not in free or d is None:
            continue  # taken to a corner by the other wall's end, or a line without length
        i, k = ends[m]
        p = end(m)
        best = None
        for j in (int(x) for x in tree.query(Point(p).buffer(2.0 * tol)) if int(x) != i):
            for a, b in zip(out[j], out[j][1:]):
                hit = _topo_cross(p, d, a, b)
                if hit is None or abs(hit[0]) > reach[j] or (best is not None and abs(hit[0]) >= best[0]):
                    continue
                corner = None
                off = LineString([a, b]).distance(Point(hit[1]))
                if off > 1e-6:  # beyond the other line's end: a corner, when that end is free and near enough
                    corner = 2 * j + (0 if math.dist(hit[1], out[j][0]) < math.dist(hit[1], out[j][-1]) else 1)
                    if off > reach[i] or corner not in free:
                        continue
                best = (abs(hit[0]), j, hit[1], corner)
        if best is None:
            continue
        _, j, x, corner = best
        free.discard(m)
        out[i][k] = x
        if corner is None:
            inserted.setdefault(j, []).append(x)
        else:
            free.discard(corner)
            out[j][ends[corner][1]] = x
    left = sorted(free)
    for _, a, b in _topo_pairs([end(m) for m in left], tol):
        ma, mb = left[a], left[b]
        if ma not in free or mb not in free:
            continue
        da, db = direction(ma), direction(mb)
        pa, pb = end(ma), end(mb)
        if da and db and abs(da[0] * db[1] - da[1] * db[0]) < 0.17 and abs((pb[0] - pa[0]) * da[1] - (pb[1] - pa[1]) * da[0]) > 0.05:
            continue  # parallel within 10 degrees and side by side
        free.difference_update((ma, mb))
        meet([ma, mb])
    for j, points in inserted.items():
        first, last = out[j][0], out[j][-1]
        inner = sorted(set(out[j][1:-1]) | set(points), key=lambda c: geoms[j].project(Point(c)))
        out[j] = [first] + [c for c in inner if c != first and c != last] + [last]
    return out


def _topo_outward(union, part, tol, north):
    """The compass sector a wall along the rooms' union faces: the normal of its longest piece there that points out of the rooms."""
    from shapely.geometry import Point
    pieces = [g for g in getattr(part, "geoms", [part]) if g.geom_type == "LineString" and g.length > 0]
    if not pieces:
        return None
    piece = max(pieces, key=lambda g: g.length)
    (x0, y0), (x1, y1) = piece.coords[0][:2], piece.coords[-1][:2]
    n = math.hypot(x1 - x0, y1 - y0)
    if n == 0:
        return None
    nx, ny = -(y1 - y0) / n, (x1 - x0) / n
    mid = piece.interpolate(0.5, normalized=True)
    for eps in (0.05, tol + 0.05):
        left = union.covers(Point(mid.x + nx * eps, mid.y + ny * eps))
        right = union.covers(Point(mid.x - nx * eps, mid.y - ny * eps))
        if left != right:
            return _topo_facing(-nx, -ny, north) if left else _topo_facing(nx, ny, north)
    return None


def _topo_plan(walls, tol, north=(1.0, 0.0, "model"), shapes=False):
    """One storey's plan from its walls' centrelines, with shapely alone: `walls` are dicts {"id", "guid", "name", "line": [(x, y),
    ...], "width"} in metres (width may be None). Rooms are the polygons over TOPOLOGY_MIN_ROOM and TOPOLOGY_MIN_WIDTH. A wall
    belongs to a room, and is external, when it runs along the room's boundary (or the union's) for longer than one that only meets
    it there; two rooms are neighbours when their boundaries share such a stretch. With shapes, every room also has its "polygon"
    (shapely, counter-clockwise) and its "net_area" inside the walls' faces, for create_spaces; neither goes into JSON."""
    from shapely.geometry import LineString
    from shapely.geometry.polygon import orient
    from shapely.ops import polygonize_full, unary_union
    from shapely.strtree import STRtree
    snapped = _topo_snap([w["line"] for w in walls], tol, [w.get("width") for w in walls])
    keep = [i for i, c in enumerate(snapped) if LineString(c).length > 1e-6]
    if not keep:
        return {"rooms": [], "external": [], "dangles": [], "closed": False, "dangling": []}
    walls = [walls[i] for i in keep]
    geoms = [LineString(snapped[i]) for i in keep]
    noded = unary_union(geoms)
    edges = [g for g in getattr(noded, "geoms", [noded]) if g.geom_type == "LineString"]
    degree = {}
    for e in edges:
        for c in (e.coords[0], e.coords[-1]):
            key = (round(c[0], 6), round(c[1], 6))
            degree[key] = degree.get(key, 0) + 1
    dangles = sorted([round(x, 3), round(y, 3)] for (x, y), n in degree.items() if n == 1)
    # The walls whose line ends where an end dangles, by GlobalId (as Dataregium's copy has them).
    loose = {key for key, n in degree.items() if n == 1}
    dangling = sorted({walls[i].get("guid") for i, g in enumerate(geoms) for c in (g.coords[0], g.coords[-1]) if (round(c[0], 6), round(c[1], 6)) in loose} - {None})
    polygons = list(polygonize_full(edges)[0].geoms)
    rooms = sorted((p for p in polygons if p.area > TOPOLOGY_MIN_ROOM and not p.buffer(-TOPOLOGY_MIN_WIDTH / 2.0).is_empty),
                   key=lambda p: (round(p.centroid.y), round(p.centroid.x, 6), -round(p.area, 6)))  # a room around another comes first
    tree = STRtree(geoms)
    meets = 2.0 * tol + 0.01  # a wall that only meets a boundary runs at most 2 * tol inside its buffer

    def along(zone):
        out = []
        for j in tree.query(zone):
            part = geoms[int(j)].intersection(zone)
            if part.length > meets:
                out.append((int(j), part))
        return out

    neighbours = [set() for _ in rooms]
    room_tree = STRtree(rooms)
    for i, r in enumerate(rooms):
        for k in (int(x) for x in room_tree.query(r)):
            if k > i and r.boundary.intersection(rooms[k].boundary).length > meets:
                neighbours[i].add(k)
                neighbours[k].add(i)
    out_rooms = []
    for i, r in enumerate(rooms):
        members = along(r.boundary.buffer(tol))
        rec = {"index": i + 1, "area": round(r.area, 2), "perimeter": round(r.length, 2), "walls": sorted({walls[j]["id"] for j, _ in members}),
               "neighbours": sorted(k + 1 for k in neighbours[i])}
        if shapes:
            # inside the faces: the outline less a band of half each wall's thickness along it
            bands = unary_union([geoms[j].buffer(float(0.2 if walls[j].get("width") is None else walls[j]["width"]) / 2.0, cap_style="flat") for j, _ in members])
            rec["polygon"], rec["net_area"] = orient(r, sign=1.0), r.difference(bands).area
        out_rooms.append(rec)
    external = []
    if rooms:
        union = unary_union(polygons)  # with the slivers between the layers of a wall, which are inside too
        for j, part in along(union.boundary.buffer(tol)):
            facing = _topo_outward(union, part, tol, north)
            if facing:
                external.append({"wall": walls[j]["id"], "guid": walls[j].get("guid"), "name": walls[j].get("name"), "facing": facing, "length": round(part.length, 2)})
        external.sort(key=lambda e: (_FACINGS.index(e["facing"]), e["wall"]))
    return {"rooms": out_rooms, "external": external, "dangles": dangles, "closed": bool(rooms) and not dangles, "dangling": dangling}


def _storey_elements(storey):
    """The elements a storey contains, and the parts of the element assemblies among them (and of the assemblies among those), which
    stand in the storey through their assembly (create_assembly, 1.32.0): a wall with its ledger is still one of the storey's walls.
    The parts of another whole, such as a roof's dormer walls or a curtain wall's members, are not."""
    out, todo, seen = [], [e for rel in (getattr(storey, "ContainsElements", None) or ()) for e in (rel.RelatedElements or ())], set()
    while todo:
        e = todo.pop(0)
        if e.id() in seen:
            continue
        seen.add(e.id())
        out.append(e)
        if e.is_a("IfcElementAssembly"):
            todo += [p for r in (getattr(e, "IsDecomposedBy", None) or ()) if r.is_a("IfcRelAggregates") for p in (r.RelatedObjects or ())]
    return out


def _storey_walls(storey):
    """The walls of a storey (_storey_elements)."""
    return [e for e in _storey_elements(storey) if e.is_a("IfcWall")]


# The PredefinedTypes of IfcVirtualElement (IFC 4.3) that are no boundary: a virtual element of another, or of none, counts as one.
_NOT_BOUNDARIES = ("CLEARANCE", "PROVISIONFORVOID", "USERDEFINED")


def _topo_line(e, scale):
    """Whether an element is a room separation line that the topology reads as a wall of no thickness (1.33.0): an
    IfcVirtualElement that is a boundary (IFC 4.3's BOUNDARY, NOTDEFINED or none; IFC4 and IFC2X3 have no PredefinedType) and has an
    'Axis', as create_separation_line draws it."""
    if not e.is_a("IfcVirtualElement") or str(getattr(e, "PredefinedType", None) or "") in _NOT_BOUNDARIES:
        return False
    try:
        return bool(_topo_axis(e, scale))
    except Exception:
        return False


def _storey_bounds(storey, scale):
    """The walls of a storey and its room separation lines (_topo_line), which bound its rooms."""
    return [e for e in _storey_elements(storey) if e.is_a("IfcWall") or _topo_line(e, scale)]


def _topo_elevation(storey, scale):
    if storey.Elevation is not None:
        return float(storey.Elevation) * scale
    try:
        import ifcopenshell.util.placement as placement
        return float((getattr(placement, "get_local_placement", None) or placement.get_placement)(storey.ObjectPlacement)[2][3]) * scale  # get_placement since 0.9.1
    except Exception:
        return 0.0


def _ifc_topology(model, tolerance=None, storeys=None, shapes=False):
    """The building's topology per storey (decision F46 a), as a list in the storeys' order of elevation:

        {"storey", "elevation" (m), "rooms": [{"index" (from 1), "area" (m²), "perimeter" (m), "walls": [wall ids], "neighbours":
         [room indices]}], "external": [{"wall", "guid", "name", "facing" (N, NE, E, SE, S, SW, W, NW), "length" (m)}], "dangles":
         [[x, y], ...] (open wall ends, metres), "dangling" ([GlobalIds] of the walls with an open end), "closed" (at least one room
         and nothing dangles), "walls" (on the storey), "unread" (walls whose centreline could not be read), "unread_walls" ([their
         GlobalIds]), "lines" (room separation lines, IfcVirtualElement, on the storey), "tolerance" (m), "north" (map, true_north
         or model)}

    A wall's centreline is its 'Axis' representation through its placement, else the long axis of its body's footprint
    (ifcopenshell.geom); a curtain wall with an 'Axis' (create_element's) counts as a wall, one without is left out (_topo_curtain).
    The ends are snapped within `tolerance` metres (by default half the storey's thickest wall plus 0.05 m).
    `storeys` (names) limits the storeys read. At most TOPOLOGY_MAX_WALLS walls. With shapes (for create_spaces, never for JSON) the
    rooms carry their polygons and net areas (_topo_plan) and every storey its entity as "_storey".
    """
    import ifcopenshell.util.unit
    try:
        scale = float(ifcopenshell.util.unit.calculate_unit_scale(model) or 1.0)  # metres per file unit
    except Exception:
        scale = 1.0
    north = _topo_north(model)
    chosen = []
    for s in model.by_type("IfcBuildingStorey"):
        if storeys is not None and _ifc_text(s.Name) not in storeys:
            continue
        chosen.append((s, [e for e in _storey_elements(s) if e.is_a("IfcWall") or _topo_curtain(e, scale) or _topo_line(e, scale)]))
    total = sum(len(walls) for _, walls in chosen)
    if total > TOPOLOGY_MAX_WALLS:
        raise DataspatiumError("the topology reads at most %d walls; there are %d" % (TOPOLOGY_MAX_WALLS, total))
    settings = None
    out = []
    for s, walls in sorted(chosen, key=lambda x: _topo_elevation(x[0], scale)):
        read, widths, unread, missed = [], [], 0, []
        for w in walls:
            try:
                line = _topo_axis(w, scale)
                width = (0.0 if w.is_a("IfcVirtualElement") else _topo_thickness(w, scale)) if line else None
            except Exception:
                line = None
            if not line:
                try:
                    if settings is None:
                        settings = _topo_settings()
                    line, width = _topo_footprint(w, settings)
                except Exception:
                    line = None
            if not line or math.dist(line[0], line[-1]) <= 1e-6:
                unread += 1
                missed.append(getattr(w, "GlobalId", None))
                continue
            read.append({"id": w.id(), "guid": getattr(w, "GlobalId", None), "name": _ifc_text(getattr(w, "Name", None)), "line": line, "width": width})
            if width:
                widths.append(width)
        tol = float(tolerance) if tolerance else max([x for x in widths if x <= 1.0] or [0.2]) / 2.0 + 0.05
        rec = {"storey": _ifc_text(s.Name), "elevation": round(_topo_elevation(s, scale), 3)}
        rec.update(_topo_plan(read, tol, north, shapes))
        rec.update({"walls": len([w for w in walls if not w.is_a("IfcVirtualElement")]), "lines": len([w for w in walls if w.is_a("IfcVirtualElement")]), "unread": unread, "unread_walls": missed, "tolerance": round(tol, 3), "north": north[2]})
        if shapes:
            rec["_storey"] = s
        out.append(rec)
    return out


# PredefinedTypes the IFC releases deprecate (bSI rule IFC102), by the file's schema family: never written, flagged in the search.
DEPRECATED_VALUES = {
    "IFC4": {"IfcWall": ("STANDARD", "POLYGONAL", "ELEMENTEDWALL"), "IfcWallType": ("STANDARD", "POLYGONAL", "ELEMENTEDWALL")},
    "IFC4X3": {"IfcWall": ("STANDARD", "POLYGONAL"), "IfcWallType": ("STANDARD", "POLYGONAL"), "IfcSpace": ("INTERNAL", "EXTERNAL"),
               "IfcSpaceType": ("INTERNAL", "EXTERNAL"), "IfcBuildingElementProxy": ("PROVISIONFORSPACE", "PROVISIONFORVOID")},
}


def _ifc_schema(name):
    """IfcOpenShell's definition of a schema by its name (IFC2X3, IFC4, IFC4X3_ADD2 ...), or by the one of its line that the app's
    IfcOpenShell carries (a file header's IFC4X3 or IFC2X3_TC1)."""
    import ifcopenshell
    upper = str(name or "").upper()
    for candidate in (str(name), next((s for s in IFC_NEW_SCHEMAS if upper.startswith(s.split("_")[0])), None)):
        try:
            return ifcopenshell.schema_by_name(candidate)
        except Exception:
            continue
    raise DataspatiumError("unknown IFC schema %r; the app reads %s" % (name, ", ".join(IFC_NEW_SCHEMAS)))


def _ifc_declaration(schema, name):
    """A declaration of the schema by name; None for one it lacks."""
    try:
        return schema.declaration_by_name(str(name))
    except Exception:
        return None


def _ifc_enum_items(decl, attribute="PredefinedType"):
    """The items of an entity's enumeration attribute; None when the entity has no such attribute."""
    import ifcopenshell.util.attribute
    attr = next((a for a in decl.all_attributes() if a.name() == attribute), None)
    if attr is None:
        return None
    try:
        return list(ifcopenshell.util.attribute.get_enum_items(attr))
    except Exception:
        return None


def _ifc_concrete(decl):
    """The names of the non-abstract entities at or below a declaration, in order."""
    out, stack = set(), [decl]
    while stack:
        d = stack.pop()
        if not d.is_abstract():
            out.add(d.name())
        stack.extend(d.subtypes())
    return sorted(out)


# The schemas a new model can be written in (OB-06): the newest first, which is the default.
IFC_NEW_SCHEMAS = ("IFC4X3_ADD2", "IFC4", "IFC2X3")


# ---- a new model and the facts the conformance cases compare -----------------------------------------------------------------
def new_model(schema="IFC4X3_ADD2", project="Project", site="Site", building="Building"):
    """A new model as a client starts one and as the conformance cases start from (conformance/README.md): an IfcProject in metres,
    square metres, cubic metres and radians, the Model context with its Body and Axis sub-contexts, and an IfcSite with an
    IfcBuilding, each placed at the origin, without a storey. IFC4X3_ADD2 or IFC4; IFC2X3 needs an owner history on every IfcRoot,
    which names the application, and so is the host's to make."""
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.context
    import ifcopenshell.api.project
    import ifcopenshell.api.unit
    import ifcopenshell.guid
    schema = str(schema or IFC_NEW_SCHEMAS[0]).upper()
    if schema not in IFC_NEW_SCHEMAS[:2]:
        raise DataspatiumError("a new model is IFC4X3_ADD2 or IFC4, not %r" % (schema,))
    model = ifcopenshell.api.project.create_file(version=schema)
    root = model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name=str(project))
    units = [ifcopenshell.api.unit.add_si_unit(model, unit_type=kind) for kind in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT", "PLANEANGLEUNIT")]
    ifcopenshell.api.unit.assign_unit(model, units=units)
    context = ifcopenshell.api.context.add_context(model, context_type="Model")
    ifcopenshell.api.context.add_context(model, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=context)
    ifcopenshell.api.context.add_context(model, context_type="Model", context_identifier="Axis", target_view="GRAPH_VIEW", parent=context)
    cs = _ChangeSet(model)
    the_site = cs.root("IfcSite", site)
    the_site.CompositionType = "ELEMENT"
    the_site.ObjectPlacement = cs.placement(None, 0, 0, 0)
    ifcopenshell.api.aggregate.assign_object(model, products=[the_site], relating_object=root)
    the_building = cs.root("IfcBuilding", building)
    the_building.CompositionType = "ELEMENT"
    the_building.ObjectPlacement = cs.placement(the_site.ObjectPlacement, 0, 0, 0)
    ifcopenshell.api.aggregate.assign_object(model, products=[the_building], relating_object=the_site)
    return model


# The entities the facts count: the products, the types and the relationships, and the resources that carry meaning of their own.
FACT_CLASSES = ("IfcProduct", "IfcTypeObject", "IfcRelationship", "IfcMaterial", "IfcMaterialLayerSet", "IfcMaterialLayerSetUsage",
                "IfcClassification", "IfcClassificationReference", "IfcPropertySet", "IfcElementQuantity", "IfcMapConversion",
                "IfcProjectedCRS", "IfcMaterialProperties", "IfcLibraryInformation", "IfcLibraryReference",
                "IfcExternalReferenceRelationship")


def facts(model, digits=3):
    """The facts of a model that the conformance cases compare (conformance/README.md): what every copy of the core must give for
    the same steps on the same base, on any version of IfcOpenShell. Not the file's bytes, nor the GlobalIds, nor the order of the
    instances: the classes and how many of each, the storeys and the grid, the elements with their storey, type, material,
    quantities and properties, the types, the materials with their category, properties and library references (since 1.5.0), the
    rooms with what bounds them, the openings and what fills them, the classification (a material's too, since 1.8.0), the documents referred to (since 1.9.0, when there are any) and the place on earth. Lengths are metres, areas square metres, volumes cubic metres and angles degrees, rounded to `digits`
    decimals, and every list is sorted. Elements are named by their class and name, which a conformance case keeps unique."""
    import math
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.unit as uu
    try:
        scale = float(uu.calculate_unit_scale(model) or 1.0)
    except Exception:
        scale = 1.0
    factors = {"IfcQuantityLength": scale, "IfcQuantityArea": scale ** 2, "IfcQuantityVolume": scale ** 3}

    def num(v, factor=1.0):
        if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
            return v
        out = round(float(v) * factor, digits)
        return 0.0 if out == 0 else out

    def plain(v):
        v = getattr(v, "wrappedValue", v)
        if v is None or isinstance(v, (bool, str)):
            return v
        return num(v) if isinstance(v, (int, float)) else str(v)

    def label(e):
        return None if e is None else "%s %s" % (e.is_a(), e.Name)

    def sets(definitions):
        """The values of property sets and quantity sets, as "Set.Name": value."""
        props, quantities = {}, {}
        for d in definitions:
            if d.is_a("IfcElementQuantity"):
                for q in d.Quantities or ():
                    quantities["%s.%s" % (d.Name, q.Name)] = num(q[3], factors.get(q.is_a(), 1.0))
            elif d.is_a("IfcPropertySet"):
                for p in d.HasProperties or ():
                    if p.is_a("IfcPropertySingleValue"):
                        props["%s.%s" % (d.Name, p.Name)] = plain(p.NominalValue)
                    elif p.is_a("IfcPropertyEnumeratedValue"):
                        props["%s.%s" % (d.Name, p.Name)] = [plain(v) for v in p.EnumerationValues or ()]
        return dict(sorted(props.items())), dict(sorted(quantities.items()))

    def own_sets(e):
        return sets(rel.RelatingPropertyDefinition for rel in (getattr(e, "IsDefinedBy", None) or ()) if rel.is_a("IfcRelDefinesByProperties"))

    def material(owner):
        m = ue.get_material(owner, should_skip_usage=True)
        if m is None:
            return None
        if m.is_a("IfcMaterialLayerSet"):
            return [[layer.Material.Name if layer.Material else None, num(layer.LayerThickness, scale)] for layer in m.MaterialLayers]
        return m.Name if m.is_a("IfcMaterial") else m.is_a()

    def container(e):
        c = ue.get_container(e) or ue.get_aggregate(e)
        return c.Name if c is not None else None

    counts = {}
    for base in FACT_CLASSES:
        try:
            found = model.by_type(base)
        except RuntimeError:  # a class the file's schema lacks (IFC2X3 has no IfcExternalReferenceRelationship)
            continue
        for e in found:
            counts[e.is_a()] = counts.get(e.is_a(), 0) + 1
    def height(s):
        """A storey's elevation: its placement's height in the world, which the core keeps (Elevation is optional)."""
        if s.ObjectPlacement is not None:
            import ifcopenshell.util.placement as placement
            at = getattr(placement, "get_local_placement", None) or placement.get_placement  # get_placement since 0.9.1
            return num(at(s.ObjectPlacement)[2][3], scale)
        return num(s.Elevation, scale)
    storeys = sorted(([s.Name, height(s)] for s in model.by_type("IfcBuildingStorey")), key=lambda r: (r[1] or 0, r[0] or ""))
    grid = sorted("%s %s" % (g.Name, axis.AxisTag) for g in model.by_type("IfcGrid") for axes in (g.UAxes or (), g.VAxes or ()) for axis in axes)
    elements = []
    for e in model.by_type("IfcElement"):
        if e.is_a("IfcFeatureElement"):
            continue
        props, quantities = own_sets(e)
        elements.append({"element": label(e), "predefined_type": getattr(e, "PredefinedType", None), "storey": container(e),
                         "type": label(ue.get_type(e)), "material": material(e), "quantities": quantities, "properties": props})
    elements.sort(key=lambda r: (r["element"] or "", r["storey"] or ""))
    types = []
    for t in model.by_type("IfcTypeObject"):
        props, quantities = sets(t.HasPropertySets or ())
        types.append({"type": label(t), "predefined_type": getattr(t, "PredefinedType", None), "material": material(t),
                      "properties": props, "quantities": quantities})
    types.sort(key=lambda r: r["type"] or "")
    spaces = []
    for s in model.by_type("IfcSpace"):
        props, quantities = own_sets(s)
        bounds = sorted(label(b.RelatedBuildingElement) for b in (s.BoundedBy or ()) if b.RelatedBuildingElement is not None)
        spaces.append({"space": label(s), "long_name": s.LongName, "storey": container(s), "quantities": quantities,
                       "properties": props, "bounded_by": bounds})
    spaces.sort(key=lambda r: r["space"] or "")
    materials = []
    for m in model.by_type("IfcMaterial"):
        props = {}
        held = getattr(m, "HasProperties", None)  # IFC4; IFC2X3's IfcExtendedMaterialProperties name their material without an inverse
        if held is None and model.schema == "IFC2X3":
            held = [d for d in model.by_type("IfcMaterialProperties") if d.Material == m]
        for d in held or ():
            for p in getattr(d, "Properties", None) or getattr(d, "ExtendedProperties", None) or ():
                if p.is_a("IfcPropertySingleValue"):
                    props["%s.%s" % (d.Name, p.Name)] = plain(p.NominalValue)
        refs = []
        for rel in getattr(m, "HasExternalReferences", None) or ():
            r = rel.RelatingReference
            if r.is_a("IfcLibraryReference"):
                info = _ChangeSet.library_info(r)
                refs.append({"library": info.Name if info is not None else getattr(r, "Description", None), "version": info.Version if info is not None else None,
                             "code": _ChangeSet.library_code(r), "name": r.Name, "uri": r.Location})
        refs.sort(key=lambda x: tuple(str(x[k] or "") for k in ("library", "version", "code", "name", "uri")))
        materials.append({"material": m.Name, "category": getattr(m, "Category", None), "properties": dict(sorted(props.items())),
                          "references": refs})
    materials.sort(key=lambda r: (r["material"] or "", r["category"] or ""))
    openings = sorted([label(rel.RelatingBuildingElement), sorted(label(f.RelatedBuildingElement) for f in (rel.RelatedOpeningElement.HasFillings or ()))]
                      for rel in model.by_type("IfcRelVoidsElement"))
    classification = {}
    for rel in model.by_type("IfcRelAssociatesClassification"):
        ref = system = rel.RelatingClassification
        while system is not None and system.is_a("IfcClassificationReference"):
            system = system.ReferencedSource
        code = getattr(ref, "Identification", None) or getattr(ref, "ItemReference", None)
        key = " ".join(str(v) for v in (system.Name if system is not None else None, code) if v is not None)
        classification.setdefault(key, []).extend(label(o) for o in rel.RelatedObjects)
    # A material's class (1.8.0) through an IfcExternalReferenceRelationship, named as "IfcMaterial <name>" among the objects.
    for rel in (model.by_type("IfcExternalReferenceRelationship") if model.schema != "IFC2X3" else []):
        ref = system = rel.RelatingReference
        if not ref.is_a("IfcClassificationReference"):
            continue
        while system is not None and system.is_a("IfcClassificationReference"):
            system = system.ReferencedSource
        key = " ".join(str(v) for v in (system.Name if system is not None else None, ref.Identification) if v is not None)
        classification.setdefault(key, []).extend(label(o) for o in rel.RelatedResourceObjects if o.is_a("IfcMaterial"))
        # A profile's class (1.22.0) the same way, named as "<its class> <its ProfileName>".
        classification[key].extend("%s %s" % (o.is_a(), o.ProfileName) for o in rel.RelatedResourceObjects if o.is_a("IfcProfileDef"))
    classification = {k: sorted(v) for k, v in sorted(classification.items())}
    # The hierarchy (1.7.0): each class that hangs under another, by system and code (its name without one), and the one above it.
    class_parents = {}
    for ref in model.by_type("IfcClassificationReference"):
        above = getattr(ref, "ReferencedSource", None)
        if above is not None and above.is_a("IfcClassificationReference"):
            system = above
            while system is not None and system.is_a("IfcClassificationReference"):
                system = system.ReferencedSource
            mark = lambda r: getattr(r, "Identification", None) or getattr(r, "ItemReference", None) or r.Name  # noqa: E731
            class_parents[" ".join(str(v) for v in (system.Name if system is not None else None, mark(ref)) if v is not None)] = mark(above)

    def degrees(c):
        if not c:
            return None
        parts = list(c) + [0] * (4 - len(c))
        sign = -1 if any(p < 0 for p in parts) else 1
        return round(sign * (abs(parts[0]) + abs(parts[1]) / 60.0 + abs(parts[2]) / 3600.0 + abs(parts[3]) / 3.6e9), 6)
    site = [{"site": label(s), "latitude": degrees(s.RefLatitude), "longitude": degrees(s.RefLongitude),
             "elevation": num(s.RefElevation, scale)} for s in model.by_type("IfcSite")]
    # The documents referred to (1.9.0): each reference's identification, name and address, with what it is on.
    documents = {}
    for rel in model.by_type("IfcRelAssociatesDocument"):
        d = rel.RelatingDocument
        if d is None or not d.is_a("IfcDocumentReference") or _ifc_is_guard(d):
            continue
        ident = d.ItemReference if model.schema == "IFC2X3" else d.Identification
        key = " | ".join(str(x) for x in (ident, d.Name, d.Location) if x)
        documents.setdefault(key, []).extend(label(o) for o in rel.RelatedObjects)
    documents = {k: sorted(v) for k, v in sorted(documents.items())}
    georeferencing = []
    for c in (model.by_type("IfcMapConversion") if model.schema != "IFC2X3" else []):
        crs = c.TargetCRS
        a, o = c.XAxisAbscissa, c.XAxisOrdinate
        georeferencing.append({"crs": crs.Name if crs else None, "vertical_datum": getattr(crs, "VerticalDatum", None),
                               "eastings": num(c.Eastings), "northings": num(c.Northings), "height": num(c.OrthogonalHeight),
                               "rotation": num(math.degrees(math.atan2(o, a))) if a is not None and o is not None else 0.0,
                               "scale": num(c.Scale)})
    return {"schema": getattr(model, "schema_identifier", None) or model.schema, "counts": dict(sorted(counts.items())), "storeys": storeys, "grid": grid, "elements": elements,
            "types": types, "materials": materials, "spaces": spaces, "openings": openings, "classification": classification, "site": site,
            "georeferencing": georeferencing, **({"class_parents": dict(sorted(class_parents.items()))} if class_parents else {}),
            **({"documents": documents} if documents else {})}


def catalogue():
    """The catalogue (model-ops.json) as a dict, for a host that generates its tools or checks steps from it (1.7.1). It lies beside
    the module: as ``model-ops.json`` in the repository and in a copy of it, as ``ifc_model_ops.json`` where the package is
    installed (pyproject.toml). Raises FileNotFoundError when a copy of the module was taken without it."""
    import json
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("ifc_model_ops.json", "model-ops.json"):
        path = os.path.join(here, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    raise FileNotFoundError("ifc-model-ops: the catalogue is neither ifc_model_ops.json nor model-ops.json in " + here)


# ---- the public names --------------------------------------------------------------------------------------------------------
# The names above keep the wheel's, so that each copy of the core is a diff away from the others. These are the ones to use.
ChangeSet = _ChangeSet
topology = _ifc_topology
__all__ = ["FORM", "__version__", "ModelOpsError", "DataspatiumError", "ChangeSet", "topology", "new_model", "facts", "FACT_CLASSES",
           "derived_global_id", "catalogue"]
