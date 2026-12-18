# -*- coding: utf-8 -*-
"""Pure-Python room geometry for Collab Studio Room Elevations.

No Revit imports here, so this module is unit-tested with plain CPython.
All lengths are in Revit internal units (decimal feet). 2D points are (x, y)
tuples, 3D vectors are (x, y, z) tuples.
"""
import math

CM = 1.0 / 30.48          # 1 cm in feet
ANG_TOL_DEG = 0.5         # collinearity tolerance
FACE_TOL_DEG = 1.0        # "this wall faces that direction" tolerance
MIN_EDGE = 1.0 * CM       # edges shorter than 1 cm are dropped
MIN_AREA = 0.01 / (0.3048 ** 2)   # 0.01 m2 in ft2


class GeometryError(Exception):
    """Raised when a boundary cannot produce valid elevations."""


# ---------------------------------------------------------------- vectors 2D
def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def mul(a, s):
    return (a[0] * s, a[1] * s)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def length(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1])


def unit(a):
    n = length(a)
    if n < 1e-12:
        raise GeometryError("zero-length vector")
    return (a[0] / n, a[1] / n)


def dist(a, b):
    return length(sub(a, b))


# ---------------------------------------------------------------- vectors 3D
def cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def dot3(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def det3(x, y, z):
    return dot3(cross3(x, y), z)


def check_basis(bx, by, bz, tol=1e-6):
    """Return a list of problems; empty list = orthonormal right-handed basis."""
    problems = []
    for name, v in (("X", bx), ("Y", by), ("Z", bz)):
        n = math.sqrt(dot3(v, v))
        if abs(n - 1.0) > tol:
            problems.append("Basis%s not unit (|v|=%.9f)" % (name, n))
    for name, a, b in (("XY", bx, by), ("YZ", by, bz), ("XZ", bx, bz)):
        d = dot3(a, b)
        if abs(d) > tol:
            problems.append("Basis %s not orthogonal (dot=%.9f)" % (name, d))
    d = det3(bx, by, bz)
    if abs(d - 1.0) > 1e-5:
        problems.append("determinant %.9f (needs +1: right-handed, not mirrored)" % d)
    xy = cross3(bx, by)
    if max(abs(xy[i] - bz[i]) for i in range(3)) > 1e-5:
        problems.append("X x Y != Z")
    return problems


# ---------------------------------------------------------------- polygons
def signed_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        a += cross(pts[i], pts[(i + 1) % n])
    return a / 2.0


def edges(pts):
    n = len(pts)
    return [(pts[i], pts[(i + 1) % n]) for i in range(n)]


def outward_normal_ccw(p, q):
    """Outward normal of edge p->q of a CCW polygon (interior is on the left)."""
    d = unit(sub(q, p))
    return (d[1], -d[0])


def segments_to_vertices(segments, min_edge=MIN_EDGE):
    """Turn an ordered closed list of (p, q) segments into a vertex list.

    Very short segments are dropped (their start vertex is skipped). Returns
    (vertices, warnings).
    """
    warnings = []
    if not segments:
        raise GeometryError("boundary has no segments")
    verts = []
    prev_end = None
    for i, (p, q) in enumerate(segments):
        if prev_end is not None and dist(prev_end, p) > 2 * min_edge:
            warnings.append("gap of %.2f cm before segment %d" % (dist(prev_end, p) / CM, i))
        prev_end = q
        if dist(p, q) < min_edge:
            warnings.append("segment %d dropped (%.2f cm long)" % (i, dist(p, q) / CM))
            continue
        verts.append(p)
    # closing gap
    if len(verts) >= 2:
        last_q = segments[-1][1]
        if dist(last_q, verts[0]) > 2 * min_edge:
            warnings.append("loop not closed (gap %.2f cm)" % (dist(last_q, verts[0]) / CM))
    return verts, warnings


def remove_collinear(pts, ang_tol_deg=ANG_TOL_DEG, min_edge=MIN_EDGE):
    """Remove duplicate vertices, collinear vertices and 180-degree spikes."""
    pts = list(pts)
    s = math.sin(math.radians(ang_tol_deg))
    changed = True
    while changed and len(pts) >= 3:
        changed = False
        n = len(pts)
        for i in range(n):
            a = pts[i - 1]
            b = pts[i]
            c = pts[(i + 1) % n]
            if dist(a, b) < min_edge:
                del pts[i]
                changed = True
                break
            u = unit(sub(b, a))
            if dist(b, c) < min_edge:
                del pts[(i + 1) % n]
                changed = True
                break
            v = unit(sub(c, b))
            if abs(cross(u, v)) <= s:   # parallel: straight-through or spike
                del pts[i]
                changed = True
                break
    return pts


def ensure_ccw(pts):
    """Return (ccw_pts, was_reversed)."""
    if signed_area(pts) < 0:
        return list(reversed(pts)), True
    return list(pts), False


def clean_loop(segments):
    """segments -> (ccw vertices, info dict). Raises GeometryError if invalid."""
    verts, warnings = segments_to_vertices(segments)
    if len(verts) < 3:
        raise GeometryError("fewer than 3 usable boundary vertices")
    raw_area = signed_area(verts)
    # direction of the first Revit segment, taken before any reordering
    first_dir = unit(sub(segments[0][1], segments[0][0])) if dist(segments[0][0], segments[0][1]) > 1e-9 else None
    verts = remove_collinear(verts)
    if len(verts) < 3:
        raise GeometryError("boundary collapses to fewer than 3 vertices after merging collinear edges")
    verts, reversed_ = ensure_ccw(verts)
    area = signed_area(verts)
    if area < MIN_AREA:
        raise GeometryError("boundary area %.4f m2 is too small / degenerate" % (area * 0.3048 ** 2))
    first_outward = None
    if first_dir is not None:
        # outward of the first segment: right side if Revit loop was CCW, left if CW
        if raw_area >= 0:
            first_outward = (first_dir[1], -first_dir[0])
        else:
            first_outward = (-first_dir[1], first_dir[0])
    info = {"warnings": warnings, "input_was_cw": raw_area < 0,
            "reversed": reversed_, "area_ft2": area,
            "first_segment_outward": first_outward}
    return verts, info


def suppress_pockets(pts, max_width, max_depth, ang_tol_deg=ANG_TOL_DEG, max_span=8):
    """Straighten small outward recesses (niches/pockets) of a CCW polygon.

    A recess is a chain of vertices between edge a = (v[i], v[i+1]) and edge
    b = (v[i+k], v[i+k+1]) where a and b are collinear with the same direction,
    the opening along the line is <= max_width and every vertex in between lies
    on the outward side within max_depth. Returns (new_pts, list_of_reports).
    """
    pts = list(pts)
    reports = []
    tol = 0.5 * CM
    cos_t = math.cos(math.radians(ang_tol_deg))
    changed = True
    while changed:
        changed = False
        n = len(pts)
        if n < 5:
            break
        for i in range(n):
            a0 = pts[i]
            a1 = pts[(i + 1) % n]
            da = unit(sub(a1, a0))
            na = (da[1], -da[0])  # outward for CCW
            for k in range(2, min(max_span, n - 2) + 1):
                b0 = pts[(i + k) % n]
                b1 = pts[(i + k + 1) % n]
                db = unit(sub(b1, b0))
                if dot(da, db) < cos_t:
                    continue
                if abs(dot(sub(b0, a0), na)) > tol:   # not on the same line
                    continue
                s_open = dot(sub(a1, a0), da)
                s_close = dot(sub(b0, a0), da)
                gap = s_close - s_open
                if gap <= tol or gap > max_width + tol:
                    continue
                ok = True
                deepest = 0.0
                for j in range(1, k):
                    v = pts[(i + 1 + j) % n]
                    off = dot(sub(v, a0), na)
                    s = dot(sub(v, a0), da)
                    if off < -tol or off > max_depth + tol:
                        ok = False
                        break
                    if s < s_open - tol or s > s_close + tol:
                        ok = False
                        break
                    deepest = max(deepest, off)
                if not ok or deepest <= tol:
                    continue
                removed = [pts[(i + j) % n] for j in range(1, k + 1)]
                reports.append({"opening_cm": gap / CM, "depth_cm": deepest / CM,
                                "removed_vertices": removed})
                idx = set((i + j) % n for j in range(1, k + 1))
                pts = [p for m, p in enumerate(pts) if m not in idx]
                pts = remove_collinear(pts)
                changed = True
                break
            if changed:
                break
    return pts, reports


# ---------------------------------------------------------------- local frame
def dominant_angle(pts, tol_deg=1.0):
    """Length-weighted mode of edge angles modulo 90 deg, in (-45, 45] degrees."""
    angs = []
    for p, q in edges(pts):
        L = dist(p, q)
        if L < 1e-9:
            continue
        a = math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])) % 90.0
        angs.append((a, L))
    if not angs:
        raise GeometryError("no edges for orientation")

    def adiff(a, b):
        d = abs(a - b) % 90.0
        return min(d, 90.0 - d)

    best = None
    for a, _ in angs:
        score = sum(L for b, L in angs if adiff(a, b) <= tol_deg)
        if best is None or score > best[1] + 1e-9:
            best = (a, score)
    ref = best[0]
    # refine: weighted circular mean (period 90) of the members
    sx = sy = 0.0
    for b, L in angs:
        if adiff(ref, b) <= tol_deg:
            t = math.radians(b * 4.0)
            sx += L * math.cos(t)
            sy += L * math.sin(t)
    a = math.degrees(math.atan2(sy, sx)) / 4.0   # in (-45, 45]
    if a <= -45.0:
        a += 90.0
    total = sum(L for _, L in angs)
    return a, best[1] / total if total else 0.0


def local_frame(theta_deg):
    t = math.radians(theta_deg)
    x = (math.cos(t), math.sin(t))
    y = (-x[1], x[0])   # Z x X
    return x, y


def compass(v):
    """8-point project compass label of a 2D direction (project north = +Y)."""
    ang = math.degrees(math.atan2(v[0], v[1])) % 360.0   # 0 = N, 90 = E
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return names[int((ang + 22.5) // 45) % 8]


DIRECTION_WORDS = {"N": "North", "NE": "North-East", "E": "East", "SE": "South-East",
                   "S": "South", "SW": "South-West", "W": "West", "NW": "North-West"}

NAME_SOURCES = ["Room name", "Custom prefix"]


def view_base_name(source, prefix, room_name, compass_code):
    """'<Room name or prefix> - <Direction>', e.g. 'Kitchen - North'."""
    if source == "Custom prefix":
        base = (prefix or "").strip()
        if not base:
            raise GeometryError("custom view name prefix is empty")
    elif source == "Room name":
        base = (room_name or "").strip() or "Room"
    else:
        raise GeometryError("unknown view name source %r" % source)
    return "%s - %s" % (base, DIRECTION_WORDS[compass_code])


# ---------------------------------------------------------------- elevation specs
def facing_edges(pts, look, tol_deg=FACE_TOL_DEG):
    """Edges of a CCW polygon whose outward normal points along `look`."""
    c = math.cos(math.radians(tol_deg))
    out = []
    for p, q in edges(pts):
        if dist(p, q) < 1e-9:
            continue
        n = outward_normal_ccw(p, q)
        if dot(n, look) >= c:
            mid = mul(add(p, q), 0.5)
            out.append({"p": p, "q": q, "depth": dot(mid, look), "length": dist(p, q)})
    return out


def build_specs(pts_suppressed, pts_raw, theta_deg, offset, far_clip):
    """Four elevation specs (clockwise from above): look +Y, +X, -Y, -X local.

    Each spec holds 2D data; the caller adds heights. Depths are measured along
    the look direction from the project origin.
    """
    X, Y = local_frame(theta_deg)
    us = [dot(p, X) for p in pts_suppressed]
    vs = [dot(p, Y) for p in pts_suppressed]
    center2d = add(mul(X, 0.5 * (min(us) + max(us))), mul(Y, 0.5 * (min(vs) + max(vs))))
    looks = [Y, X, mul(Y, -1.0), mul(X, -1.0)]
    local_names = ["+Y", "+X", "-Y", "-X"]
    specs = []
    for idx, L in enumerate(looks):
        R = (L[1], -L[0])
        face_s = facing_edges(pts_suppressed, L)
        face_r = facing_edges(pts_raw, L)
        all_depth = [dot(p, L) for p in pts_suppressed]
        if face_s:
            near_wall = min(e["depth"] for e in face_s)
            far_wall = max(e["depth"] for e in face_s)
        else:
            near_wall = far_wall = max(all_depth)
        if face_r:
            far_wall = max(far_wall, max(e["depth"] for e in face_r))
        d_cut = near_wall - offset
        d_far = far_wall + far_clip
        rs = [dot(p, R) for p in pts_suppressed]
        rmin, rmax = min(rs), max(rs)
        width = rmax - rmin
        if width < 10 * CM:
            raise GeometryError("elevation %s crop width %.1f cm is too small" % (local_names[idx], width / CM))
        rmid = 0.5 * (rmin + rmax)
        origin2d = add(mul(L, d_cut), mul(R, rmid))
        specs.append({
            "local": local_names[idx],
            "look": L, "right": R,
            "compass": compass(L),
            "near_wall": near_wall, "far_wall": far_wall,
            "cut_depth": d_cut, "far_depth": d_far,
            "clip_depth": d_far - d_cut,
            "width": width, "origin2d": origin2d, "rmid": rmid,
            "center2d": center2d, "theta": theta_deg,
            "facing_length": sum(e["length"] for e in face_s),
            "facing_count": len(face_s),
        })
    return specs


def view_basis(spec):
    """(BasisX, BasisY, BasisZ) 3D for a spec: X = right, Y = up, Z = -look."""
    L = spec["look"]
    R = spec["right"]
    bx = (R[0], R[1], 0.0)
    by = (0.0, 0.0, 1.0)
    bz = (-L[0], -L[1], 0.0)
    return bx, by, bz


START_MODES = ["Revit order", "North-most", "South-most", "East-most", "West-most", "Longest wall"]


def order_specs(specs, mode, first_outward=None):
    """Rotate the clockwise list of 4 specs so the chosen one is first."""
    if not specs:
        return specs, 0
    best = 0
    if mode == "Revit order":
        if first_outward is None:
            return list(specs), 0
        best = max(range(len(specs)), key=lambda i: dot(specs[i]["look"], first_outward))
    elif mode in ("North-most", "South-most", "East-most", "West-most"):
        target = {"North-most": (0.0, 1.0), "South-most": (0.0, -1.0),
                  "East-most": (1.0, 0.0), "West-most": (-1.0, 0.0)}[mode]
        best = max(range(len(specs)), key=lambda i: dot(specs[i]["look"], target))
    elif mode == "Longest wall":
        best = max(range(len(specs)), key=lambda i: (specs[i]["facing_length"], -i))
    else:
        raise GeometryError("unknown start wall mode %r" % mode)
    return specs[best:] + specs[:best], best


# ---------------------------------------------------------------- heights
HEIGHT_MODES = ["Room Height + Padding", "Absolute from level"]


def vertical_range(mode, level_z, base_offset, room_height, top, bottom):
    """Return (origin_z, y_min, y_max) — y relative to origin_z (room base)."""
    base_z = level_z + base_offset
    if mode == "Room Height + Padding":
        if room_height <= 0:
            raise GeometryError("room height is zero; use Absolute mode or fix the room upper limit")
        y0, y1 = -bottom, room_height + top
    elif mode == "Absolute from level":
        y0 = (level_z - bottom) - base_z
        y1 = (level_z + top) - base_z
    else:
        raise GeometryError("unknown height mode %r" % mode)
    if y1 - y0 < 1.0 * CM:
        raise GeometryError("crop height %.2f cm is not positive" % ((y1 - y0) / CM))
    return base_z, y0, y1


# ---------------------------------------------------------------- titles
TITLE_PATTERNS = ["Name", "Name + Number", "Name + Level", "Name + Number + Level"]


def title_text(pattern, name, number, level):
    name = name or "Room"
    parts = [name]
    if pattern in ("Name + Number", "Name + Number + Level") and number:
        parts.append(number)
    if pattern in ("Name + Level", "Name + Number + Level") and level:
        parts.append(level)
    if pattern not in TITLE_PATTERNS:
        raise GeometryError("unknown title pattern %r" % pattern)
    return " - ".join(parts)


def unique_name(base, existing):
    """Return base or 'base (n)' not in the set `existing` (and add it)."""
    name = base
    n = 2
    while name in existing:
        name = "%s (%d)" % (base, n)
        n += 1
    existing.add(name)
    return name
