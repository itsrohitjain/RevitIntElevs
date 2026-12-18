# -*- coding: utf-8 -*-
"""All Revit API work for Int Elevs (sections or interior elevations).

Revit 2024 API only. Every critical call is logged before and after.
"""
import math

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInCategory, BuiltInParameter, BoundingBoxXYZ, ElementId,
    ElevationMarker, ElementTransformUtils, FilteredElementCollector, HorizontalTextAlignment, Line,
    OverrideGraphicSettings, RevitLinkInstance,
    SpatialElementBoundaryLocation, SpatialElementBoundaryOptions,
    TextNote, TextNoteOptions, TextNoteType, Transform, Transaction,
    TransactionStatus, VerticalTextAlignment, View, ViewFamily,
    ViewFamilyType, ViewPlan, ViewSection, ViewSheet, ViewType, Viewport, XYZ,
)
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType
from Autodesk.Revit.DB.Architecture import Room

from cs_roomelev import geometry
from cs_roomelev.diag import fmt_pt, fmt_xyz

CM = geometry.CM


# ======================================================================= names
def elem_name(e):
    p = e.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
    if p is not None and p.AsString():
        return p.AsString()
    p = e.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME)
    if p is not None and p.AsString():
        return p.AsString()
    return e.Name


def room_name(room):
    p = room.get_Parameter(BuiltInParameter.ROOM_NAME)
    return p.AsString() if p is not None and p.AsString() else "Room"


def room_label(room):
    return "%s %s (id %s)" % (room.Number or "", room_name(room), room.Id.IntegerValue)


# ======================================================================= units
def display_unit(doc, log):
    """'mm' for metric projects, 'in' for imperial ones (from Project Units > Length)."""
    from Autodesk.Revit.DB import SpecTypeId
    uid = doc.GetUnits().GetFormatOptions(SpecTypeId.Length).GetUnitTypeId()
    tid = uid.TypeId.lower()
    unit = "mm" if "meter" in tid or "metre" in tid else "in"
    log.info("Project length unit %s -> dialog unit %s" % (uid.TypeId, unit))
    return unit


# ======================================================================= collect
def collect_project_data(doc):
    """Everything the dialog needs, collected before it opens."""
    sheets = [s for s in FilteredElementCollector(doc).OfClass(ViewSheet).ToElements()
              if not s.IsTemplate]
    sheets.sort(key=lambda s: (s.SheetNumber, s.Name))
    sheet_map = {}
    for s in sheets:
        sheet_map["%s - %s" % (s.SheetNumber, s.Name)] = s

    sec_types = {}
    elev_types = {}
    for t in FilteredElementCollector(doc).OfClass(ViewFamilyType).ToElements():
        if t.ViewFamily == ViewFamily.Section:
            sec_types[elem_name(t)] = t
        elif t.ViewFamily == ViewFamily.Elevation:
            elev_types[elem_name(t)] = t

    # templates per view kind
    templates = {"Section": {"<None>": None}, "Interior elevation": {"<None>": None}}
    for v in FilteredElementCollector(doc).OfClass(View).ToElements():
        if v.IsTemplate and v.ViewType == ViewType.Section:
            templates["Section"][v.Name] = v
        elif v.IsTemplate and v.ViewType == ViewType.Elevation:
            templates["Interior elevation"][v.Name] = v

    text_types = {}
    for t in FilteredElementCollector(doc).OfClass(TextNoteType).ToElements():
        text_types[elem_name(t)] = t

    return {"sheets": sheet_map,
            "view_types": {"Section": sec_types, "Interior elevation": elev_types},
            "templates": templates, "text_types": text_types}


class RoomPickFilter(ISelectionFilter):
    """Only placed, enclosed rooms of the active document can be picked."""

    def AllowElement(self, elem):
        return _is_valid_room(elem)

    def AllowReference(self, ref, point):
        return False


def ask_pick_more(count, last_label):
    """After each pick: 'more', 'done' or 'cancel' (TaskDialog with two big buttons)."""
    from Autodesk.Revit.UI import (TaskDialog, TaskDialogCommandLinkId,
                                   TaskDialogCommonButtons, TaskDialogResult)
    td = TaskDialog("Int Elevs")
    td.MainInstruction = "%d room(s) picked" % count
    td.MainContent = "Last room: %s" % last_label
    td.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Pick another room")
    td.AddCommandLink(TaskDialogCommandLinkId.CommandLink2,
                      "Done - create elevations",
                      "Next you click the top-left point on the sheet.")
    td.CommonButtons = TaskDialogCommonButtons.Cancel
    td.DefaultButton = TaskDialogResult.CommandLink2
    res = td.Show()
    if res == TaskDialogResult.CommandLink1:
        return "more"
    if res == TaskDialogResult.CommandLink2:
        return "done"
    return "cancel"


class PickCancelled(Exception):
    """User cancelled room picking."""


def pick_loop(pick_one, describe, key, log):
    """Generic: pick_one() returns an item or raises OperationCanceledException.
    After each pick ask 'Pick another / Done'. Esc during a pick with rooms
    already picked also counts as Done."""
    from Autodesk.Revit.Exceptions import OperationCanceledException
    items = []
    while True:
        try:
            item = pick_one(len(items))
        except OperationCanceledException:
            if items:
                break
            raise
        if item is None:
            continue
        if any(key(i) == key(item) for i in items):
            log.info("room clicked twice - ignored")
        else:
            items.append(item)
        answer = ask_pick_more(len(items), describe(item))
        log.info("pick dialog: %s (%d picked)" % (answer, len(items)))
        if answer == "done":
            break
        if answer == "cancel":
            raise PickCancelled()
    return items


def pick_rooms(uidoc, log):
    """Click a room, then choose 'Pick another room' or 'Done'. Picked rooms highlight."""
    ids = List[ElementId]()
    log.before("Selection.PickObject loop (rooms)", view=uidoc.ActiveView.Name)

    def one(n):
        ref = uidoc.Selection.PickObject(ObjectType.Element, RoomPickFilter(),
                                         "Click a room for elevations (Esc to cancel)")
        room = uidoc.Document.GetElement(ref.ElementId)
        if not ids.Contains(room.Id):
            ids.Add(room.Id)
            uidoc.Selection.SetElementIds(ids)
        return room

    rooms = pick_loop(one, lambda r: "%s %s" % (r.Number or "", room_name(r)),
                      lambda r: r.Id.IntegerValue, log)
    log.after("Selection.PickObject loop (rooms)", count=len(rooms))
    return rooms


def find_plan_view(doc, level_z, preferred, log):
    """Floor plan at the room's level (host doc) to host elevation markers.
    `preferred` (the view the tool was started from) wins if it matches."""
    active = preferred
    cands = []
    for v in FilteredElementCollector(doc).OfClass(ViewPlan).ToElements():
        if v.IsTemplate or v.ViewType != ViewType.FloorPlan or v.GenLevel is None:
            continue
        if abs(v.GenLevel.ProjectElevation - level_z) < 1e-3:
            cands.append(v)
    if not cands:
        raise geometry.GeometryError("no floor plan found for the room's level (needed to host the elevation marker)")
    for v in cands:
        if active is not None and v.Id == active.Id:
            log.info("Marker host plan: active view '%s'" % v.Name)
            return v
    cands.sort(key=lambda v: v.Name)
    log.info("Marker host plan: '%s' (first floor plan at the room level)" % cands[0].Name)
    return cands[0]


def _is_valid_room(e):
    return isinstance(e, Room) and e.Location is not None and e.Area > 1e-6


def preselected_rooms(uidoc, log):
    """Rooms selected in Revit before the button was pressed.

    Returns (active_rooms, linked_items) where linked_items are
    (link_instance, room) pairs from Selection.GetReferences (Revit 2023+).
    """
    doc = uidoc.Document
    active = []
    skipped = []
    ids = list(uidoc.Selection.GetElementIds())
    log.info("Pre-selection: %d element ids" % len(ids))
    for eid in ids:
        e = doc.GetElement(eid)
        if isinstance(e, Room):
            if _is_valid_room(e):
                active.append(e)
            else:
                skipped.append("room id %s is unplaced/not enclosed (area 0)" % eid.IntegerValue)
    linked = []
    try:
        refs = list(uidoc.Selection.GetReferences())
    except AttributeError:
        refs = []
        log.warn("Selection.GetReferences not available; linked rooms must be picked")
    for r in refs:
        if r.LinkedElementId == ElementId.InvalidElementId:
            continue
        inst = doc.GetElement(r.ElementId)
        if not isinstance(inst, RevitLinkInstance):
            continue
        ldoc = inst.GetLinkDocument()
        if ldoc is None:
            continue
        e = ldoc.GetElement(r.LinkedElementId)
        if isinstance(e, Room):
            if _is_valid_room(e):
                linked.append((inst, e))
            else:
                skipped.append("linked room id %s is unplaced/not enclosed" % r.LinkedElementId.IntegerValue)
    for s in skipped:
        log.warn("Pre-selection skipped: " + s)
    log.info("Pre-selection rooms: active=%d linked=%d" % (len(active), len(linked)))
    return active, linked, skipped


# ======================================================================= boundary
def room_boundary_2d(room, link_tf, log):
    """Core-boundary outer loop as 2D (x, y) segments in host coordinates."""
    opt = SpatialElementBoundaryOptions()
    opt.SpatialElementBoundaryLocation = SpatialElementBoundaryLocation.CoreBoundary
    log.before("Room.GetBoundarySegments", room=room.Id.IntegerValue, location="CoreBoundary")
    loops = room.GetBoundarySegments(opt)
    n_loops = 0 if loops is None else loops.Count
    log.after("Room.GetBoundarySegments", loops=n_loops)
    if not n_loops:
        raise geometry.GeometryError("room has no boundary (unplaced, unbounded or redundant)")
    best = None
    for li, loop in enumerate(loops):
        segs = []
        curve_z = None
        for si, bs in enumerate(loop):
            c = bs.GetCurve()
            p = c.GetEndPoint(0)
            q = c.GetEndPoint(1)
            if link_tf is not None:
                p = link_tf.OfPoint(p)
                q = link_tf.OfPoint(q)
            if curve_z is None:
                curve_z = p.Z
            if not isinstance(c, Line):
                log.warn("loop %d seg %d is %s; using its chord" % (li, si, c.GetType().Name))
            segs.append(((p.X, p.Y), (q.X, q.Y)))
            log.info("  raw loop %d seg %d: %s -> %s  elem=%s" % (
                li, si, fmt_xyz(p), fmt_xyz(q), bs.ElementId.IntegerValue))
        area = 0.0
        for (a, b) in segs:
            area += geometry.cross(a, b)
        area = abs(area) / 2.0
        log.info("  loop %d: %d segments, |area| %.3f ft2" % (li, len(segs), area))
        if best is None or area > best[1]:
            best = (segs, area, li, curve_z)
    if n_loops > 1:
        log.info("Using loop %d as outer loop; %d inner loop(s) ignored" % (best[2], n_loops - 1))
    return best[0], best[3]


def room_heights(room, link_tf, log):
    level = room.Level
    if level is None:
        raise geometry.GeometryError("room has no level")
    level_z = level.ProjectElevation
    if link_tf is not None:
        level_z = link_tf.OfPoint(XYZ(0, 0, level_z)).Z
    base_offset = room.BaseOffset
    height = room.UnboundedHeight
    log.info("Level '%s' ProjectElevation(host)=%.4f ft  BaseOffset=%.4f ft  UnboundedHeight=%.4f ft" % (
        level.Name, level_z, base_offset, height))
    return level, level_z, base_offset, height


# ======================================================================= specs
def build_room_specs(room, link_tf, cfg, log):
    segs, curve_z = room_boundary_2d(room, link_tf, log)
    raw_pts, info = geometry.clean_loop(segs)
    for w in info["warnings"]:
        log.warn("boundary: " + w)
    log.info("Clean loop: %d vertices, area %.3f m2, input CW=%s reversed=%s" % (
        len(raw_pts), info["area_ft2"] * 0.3048 ** 2, info["input_was_cw"], info["reversed"]))
    for i, p in enumerate(raw_pts):
        log.info("  v%d %s" % (i, fmt_pt(p)))
    pts = raw_pts
    if cfg["suppress_pockets"]:
        pts, reports = geometry.suppress_pockets(raw_pts, cfg["pocket_width"], cfg["pocket_depth"])
        for r in reports:
            log.info("Pocket suppressed: opening %.1f cm depth %.1f cm, removed %s" % (
                r["opening_cm"], r["depth_cm"], ", ".join(fmt_pt(v) for v in r["removed_vertices"])))
        log.info("After pocket suppression: %d vertices" % len(pts))
    theta, support = geometry.dominant_angle(pts)
    log.info("Local frame angle %.4f deg from project X (support %.0f%% of perimeter)" % (theta, support * 100))
    if support < 0.5:
        log.warn("less than half the perimeter is aligned to the local frame (curved or irregular room)")
    specs = geometry.build_specs(pts, raw_pts, theta, cfg["offset"], cfg["far_clip"])
    specs, first = geometry.order_specs(specs, cfg["start_wall"], info["first_segment_outward"])
    log.info("Start wall mode '%s' -> rotation %d" % (cfg["start_wall"], first))
    level, level_z, base_offset, height = room_heights(room, link_tf, log)
    if curve_z is not None:
        log.info("Boundary curve Z (host) = %.4f ft" % curve_z)
    origin_z, y0, y1 = geometry.vertical_range(
        cfg["height_mode"], level_z, base_offset, height, cfg["top"], cfg["bottom"])
    log.info("Vertical: origin Z %.4f ft, crop Y %.4f .. %.4f ft (%s)" % (origin_z, y0, y1, cfg["height_mode"]))
    for i, s in enumerate(specs):
        s["letter"] = "ABCD"[i]
        s["origin_z"] = origin_z
        s["y0"] = y0
        s["y1"] = y1
        s["room_height"] = height
        s["level_z"] = level_z
        log.info("Spec %s: local %s look %s (%s) right %s near %.4f far %.4f cut %.4f clip %.4f width %.4f facing %d (%.3f ft)" % (
            s["letter"], s["local"], fmt_pt(s["look"]), s["compass"], fmt_pt(s["right"]),
            s["near_wall"], s["far_wall"], s["cut_depth"], s["clip_depth"], s["width"],
            s["facing_count"], s["facing_length"]))
    return specs, level


# ======================================================================= views
def make_section(doc, spec, section_type, cfg, name, template, log):
    bx, by, bz = geometry.view_basis(spec)
    problems = geometry.check_basis(bx, by, bz)
    log.info("Transform %s: X%s Y%s Z%s check=%s" % (
        spec["letter"], fmt_pt(bx), fmt_pt(by), fmt_pt(bz), problems or "OK"))
    if problems:
        raise geometry.GeometryError("invalid view transform: " + "; ".join(problems))
    tf = Transform.Identity
    tf.Origin = XYZ(spec["origin2d"][0], spec["origin2d"][1], spec["origin_z"])
    tf.BasisX = XYZ(*bx)
    tf.BasisY = XYZ(*by)
    tf.BasisZ = XYZ(*bz)
    bb = BoundingBoxXYZ()
    bb.Transform = tf
    hw = spec["width"] / 2.0
    bb.Min = XYZ(-hw, spec["y0"], -spec["clip_depth"])
    bb.Max = XYZ(hw, spec["y1"], 0.0)
    log.before("ViewSection.CreateSection", type=section_type.Id.IntegerValue,
               origin=fmt_xyz(tf.Origin), min=fmt_xyz(bb.Min), max=fmt_xyz(bb.Max))
    view = ViewSection.CreateSection(doc, section_type.Id, bb)
    log.after("ViewSection.CreateSection", view=view.Id.IntegerValue)
    finish_view(view, cfg, name, template, log)
    return view


def spec_box_points(spec):
    """8 model-space corners of the box a spec should show."""
    L, Rt = spec["look"], spec["right"]
    hw = spec["width"] / 2.0
    pts = []
    for d in (spec["cut_depth"], spec["far_depth"]):
        for r in (spec["rmid"] - hw, spec["rmid"] + hw):
            for z in (spec["origin_z"] + spec["y0"], spec["origin_z"] + spec["y1"]):
                pts.append(XYZ(L[0] * d + Rt[0] * r, L[1] * d + Rt[1] * r, z))
    return pts


def make_elevations(doc, specs, elev_type, plan, cfg, names, template, log):
    """One ElevationMarker at the room centre, rotated to the room frame,
    four interior elevations; returns views in spec order."""
    s0 = specs[0]
    origin = XYZ(s0["center2d"][0], s0["center2d"][1], s0["origin_z"])
    log.before("ElevationMarker.CreateElevationMarker", type=elev_type.Id.IntegerValue,
               origin=fmt_xyz(origin), scale=cfg["scale"])
    marker = ElevationMarker.CreateElevationMarker(doc, elev_type.Id, origin, cfg["scale"])
    log.after("ElevationMarker.CreateElevationMarker", marker=marker.Id.IntegerValue)
    ang = math.radians(s0["theta"])
    if abs(ang) > 1e-9:
        axis = Line.CreateBound(origin, origin + XYZ.BasisZ)
        log.before("ElementTransformUtils.RotateElement(marker)", degrees=s0["theta"])
        ElementTransformUtils.RotateElement(doc, marker.Id, axis, ang)
        log.after("ElementTransformUtils.RotateElement(marker)")
    created = []
    for i in range(4):
        if not marker.IsAvailableIndex(i):
            raise RuntimeError("elevation marker index %d is not available" % i)
        log.before("ElevationMarker.CreateElevation", plan=plan.Id.IntegerValue, index=i)
        v = marker.CreateElevation(doc, plan.Id, i)
        log.after("ElevationMarker.CreateElevation", view=v.Id.IntegerValue)
        created.append(v)
    doc.Regenerate()
    # match each created view to a spec by its view direction
    out = [None] * len(specs)
    for v in created:
        vd = v.ViewDirection
        look = (-vd.X, -vd.Y)
        best = max(range(len(specs)), key=lambda k: geometry.dot(look, specs[k]["look"]))
        d = geometry.dot(look, specs[best]["look"])
        log.info("Elevation view %s looks %s -> spec %s (dot %.6f)" % (
            v.Id.IntegerValue, fmt_pt(look), specs[best]["letter"], d))
        if d < 0.999 or out[best] is not None:
            raise RuntimeError("elevation views do not line up with the room frame (dot %.4f)" % d)
        out[best] = v
    for v, spec, name in zip(out, specs, names):
        set_elevation_extents(v, spec, log)
        finish_view(v, cfg, name, template, log)
    return out


def set_elevation_extents(view, spec, log):
    cb = view.CropBox
    t = cb.Transform
    inv = t.Inverse
    loc = [inv.OfPoint(p) for p in spec_box_points(spec)]
    mn = XYZ(min(p.X for p in loc), min(p.Y for p in loc), min(p.Z for p in loc))
    mx = XYZ(max(p.X for p in loc), max(p.Y for p in loc), max(p.Z for p in loc))
    log.info("Elevation %s crop before: min %s max %s origin %s" % (
        spec["letter"], fmt_xyz(cb.Min), fmt_xyz(cb.Max), fmt_xyz(t.Origin)))
    view.CropBoxActive = True
    nb = BoundingBoxXYZ()
    nb.Transform = t
    # X/Y (width, height) from the spec; Z (depth) stays Revit's - depth is set
    # through the far clip offset below, which is the supported way for elevations
    nb.Min = XYZ(mn.X, mn.Y, cb.Min.Z)
    nb.Max = XYZ(mx.X, mx.Y, cb.Max.Z)
    log.before("View.CropBox(elevation)", min=fmt_xyz(nb.Min), max=fmt_xyz(nb.Max))
    view.CropBox = nb
    log.after("View.CropBox(elevation)", min=fmt_xyz(view.CropBox.Min), max=fmt_xyz(view.CropBox.Max))
    # far clip: distance from the elevation plane to far wall + far clip
    o = view.Origin
    plane_depth = o.X * spec["look"][0] + o.Y * spec["look"][1]
    far_off = spec["far_depth"] - plane_depth
    clip = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_FAR_CLIPPING)
    if clip is not None and not clip.IsReadOnly:
        clip.Set(2)   # clip without line
    far = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_OFFSET_FAR)
    log.before("VIEWER_BOUND_OFFSET_FAR", value=far_off, plane_depth=plane_depth, cut_depth=spec["cut_depth"])
    if far is not None and not far.IsReadOnly and far_off > 0:
        far.Set(far_off)
    log.after("VIEWER_BOUND_OFFSET_FAR", value=far.AsDouble() if far is not None else None)
    if abs(plane_depth - spec["cut_depth"]) > 1e-3:
        log.info("elevation line is %.3f ft in front of the wall-offset plane (interior elevation looks from the room centre)" % (
            spec["cut_depth"] - plane_depth))


def finish_view(view, cfg, name, template, log):
    log.before("View.Scale", value=cfg["scale"])
    view.Scale = cfg["scale"]
    log.after("View.Scale", value=view.Scale)

    view.CropBoxActive = True
    view.CropBoxVisible = False
    p = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
    if p is not None and not p.IsReadOnly:
        p.Set(0)
    log.info("Crop active=%s visible=%s annotation-crop=%s" % (
        view.CropBoxActive, view.CropBoxVisible, p.AsInteger() if p is not None else "n/a"))

    log.before("View.Name", value=name)
    view.Name = name
    log.after("View.Name", value=view.Name)

    if template is not None:
        log.before("View.ViewTemplateId", template=template.Name)
        if not view.IsValidViewTemplate(template.Id):
            raise geometry.GeometryError("view template '%s' is not valid for this view" % template.Name)
        view.ViewTemplateId = template.Id
        log.after("View.ViewTemplateId", scale_now=view.Scale)
        if view.Scale != cfg["scale"]:
            log.warn("template controls scale: view is 1:%d, not 1:%d" % (view.Scale, cfg["scale"]))
    else:
        for bic in (BuiltInCategory.OST_Levels, BuiltInCategory.OST_Grids,
                    BuiltInCategory.OST_CLines, BuiltInCategory.OST_Viewers):
            cid = ElementId(bic)
            if view.CanCategoryBeHidden(cid):
                view.SetCategoryHidden(cid, True)
            else:
                log.info("category %s cannot be hidden in view %s (normal for elevations)" % (bic, name))


def verify_view(view, spec, log):
    """Log the crop box Revit actually stored vs. the spec."""
    cb = view.CropBox
    t = cb.Transform
    log.info("View %s stored: origin %s X %s Y %s Z %s min %s max %s ViewDirection %s RightDirection %s" % (
        view.Id.IntegerValue, fmt_xyz(t.Origin), fmt_xyz(t.BasisX), fmt_xyz(t.BasisY),
        fmt_xyz(t.BasisZ), fmt_xyz(cb.Min), fmt_xyz(cb.Max), fmt_xyz(view.ViewDirection),
        fmt_xyz(view.RightDirection)))
    look = spec["look"]
    vd = view.ViewDirection
    # ViewDirection points at the viewer, i.e. opposite to where we look
    d = -(vd.X * look[0] + vd.Y * look[1])
    if d < 0.999:
        log.error("view %s looks the wrong way (look.dot(-ViewDirection)=%.4f)" % (view.Id.IntegerValue, d))
    rd = view.RightDirection
    r = rd.X * spec["right"][0] + rd.Y * spec["right"][1]
    if r < 0.999:
        log.error("view %s RightDirection mismatch (dot=%.4f) - view may be mirrored" % (view.Id.IntegerValue, r))
    far = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_OFFSET_FAR)
    if far is not None:
        log.info("Far clip offset param = %.4f ft (spec clip depth %.4f)" % (far.AsDouble(), spec["clip_depth"]))


def add_outline(doc, view, spec, weight, log):
    """Thick room-profile rectangle (room width x base..room height) in the view plane."""
    o = XYZ(spec["origin2d"][0], spec["origin2d"][1], spec["origin_z"])
    n = view.ViewDirection
    o = o - n * (o - view.Origin).DotProduct(n)   # onto the view plane
    R = XYZ(spec["right"][0], spec["right"][1], 0)
    up = XYZ.BasisZ
    hw = spec["width"] / 2.0
    h = spec["room_height"]
    if h <= 0:
        log.warn("outline skipped: room height is 0")
        return []
    c = [o - R * hw, o + R * hw, o + R * hw + up * h, o - R * hw + up * h]
    ogs = OverrideGraphicSettings()
    ogs.SetProjectionLineWeight(weight)
    ids = []
    for i in range(4):
        ln = Line.CreateBound(c[i], c[(i + 1) % 4])
        log.before("NewDetailCurve", view=view.Id.IntegerValue, a=fmt_xyz(c[i]), b=fmt_xyz(c[(i + 1) % 4]))
        dc = doc.Create.NewDetailCurve(view, ln)
        view.SetElementOverrides(dc.Id, ogs)
        log.after("NewDetailCurve", id=dc.Id.IntegerValue, weight=weight)
        ids.append(dc.Id)
    return ids


# ======================================================================= sheet
def crop_rect_on_sheet(view, vp, log):
    """Exact sheet rectangle (x0, y0, x1, y1) of the view's crop box."""
    cb = view.CropBox
    t = cb.Transform
    zc = cb.Max.Z
    corners = [t.OfPoint(XYZ(x, y, zc)) for x in (cb.Min.X, cb.Max.X) for y in (cb.Min.Y, cb.Max.Y)]
    m2p = None
    for twb in view.GetModelToProjectionTransforms():
        m2p = twb.GetModelToProjectionTransform()
        break
    if m2p is None:
        raise RuntimeError("no model-to-projection transform")
    p2s = vp.GetProjectionToSheetTransform()
    pts = [p2s.OfPoint(m2p.OfPoint(c)) for c in corners]
    xs = [p.X for p in pts]
    ys = [p.Y for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def place_view(doc, sheet, view, spec, scale, left, top, log):
    """Place view so its crop box's top-left is at (left, top). Returns rect."""
    if not Viewport.CanAddViewToSheet(doc, sheet.Id, view.Id):
        raise RuntimeError("view %s cannot be added to sheet %s" % (view.Name, sheet.SheetNumber))
    log.before("Viewport.Create", sheet=sheet.SheetNumber, view=view.Id.IntegerValue)
    vp = Viewport.Create(doc, sheet.Id, view.Id, XYZ(left, top, 0))
    log.after("Viewport.Create", viewport=vp.Id.IntegerValue)
    doc.Regenerate()
    method = "projection"
    try:
        x0, y0, x1, y1 = crop_rect_on_sheet(view, vp, log)
    except Exception:
        log.exc("projection-to-sheet mapping failed; using outline fallback")
        method = "fallback"
        ol = vp.GetBoxOutline()
        cx = (ol.MinimumPoint.X + ol.MaximumPoint.X) / 2.0
        cy = (ol.MinimumPoint.Y + ol.MaximumPoint.Y) / 2.0
        w = spec["width"] / scale
        h = (spec["y1"] - spec["y0"]) / scale
        x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    log.info("Crop on sheet before move (%s): x %.5f..%.5f y %.5f..%.5f ft" % (method, x0, x1, y0, y1))
    dx = left - x0
    dy = top - y1
    c = vp.GetBoxCenter()
    log.before("Viewport.SetBoxCenter", old=fmt_xyz(c), dx=dx, dy=dy)
    vp.SetBoxCenter(XYZ(c.X + dx, c.Y + dy, 0))
    doc.Regenerate()
    log.after("Viewport.SetBoxCenter", new=fmt_xyz(vp.GetBoxCenter()))
    if method == "projection":
        x0, y0, x1, y1 = crop_rect_on_sheet(view, vp, log)
    else:
        x0, y0, x1, y1 = x0 + dx, y0 + dy, x1 + dx, y1 + dy
    log.info("Crop on sheet after move: x %.5f..%.5f y %.5f..%.5f ft (%.1f x %.1f mm); expected top-left (%.5f, %.5f)" % (
        x0, x1, y0, y1, (x1 - x0) * 304.8, (y1 - y0) * 304.8, left, top))
    exp_w = spec["width"] / scale
    if abs((x1 - x0) - exp_w) > 1e-4:
        log.warn("sheet width %.5f differs from crop/scale %.5f" % (x1 - x0, exp_w))
    return vp, (x0, y0, x1, y1)


def add_title(doc, sheet, text, text_type, cfg, row_rect, log):
    """TextNote above/below the row (x0, y0, x1, y1). Returns its bbox."""
    x0, y0, x1, y1 = row_rect
    opts = TextNoteOptions(text_type.Id)
    align = cfg["title_align"]
    opts.HorizontalAlignment = {"Left": HorizontalTextAlignment.Left,
                                "Center": HorizontalTextAlignment.Center,
                                "Right": HorizontalTextAlignment.Right}[align]
    above = cfg["title_position"] == "Above"
    opts.VerticalAlignment = VerticalTextAlignment.Bottom if above else VerticalTextAlignment.Top
    ax = {"Left": x0, "Center": (x0 + x1) / 2.0, "Right": x1}[align]
    ay = y1 + cfg["title_gap"] if above else y0 - cfg["title_gap"]
    log.before("TextNote.Create", text=text, at="(%.5f, %.5f)" % (ax, ay), type=elem_name(text_type),
               align=align, position=cfg["title_position"])
    note = TextNote.Create(doc, sheet.Id, XYZ(ax, ay, 0), text, opts)
    doc.Regenerate()
    bb = note.get_BoundingBox(sheet)
    log.after("TextNote.Create", id=note.Id.IntegerValue,
              bbox="%s..%s" % (fmt_xyz(bb.Min), fmt_xyz(bb.Max)) if bb else "None")
    if bb is None:
        log.warn("title bounding box unavailable; position not corrected")
        return note, (ax, ay, ax, ay)
    # correct to the real box so the gap/alignment is exact
    if align == "Left":
        dx = x0 - bb.Min.X
    elif align == "Right":
        dx = x1 - bb.Max.X
    else:
        dx = (x0 + x1) / 2.0 - (bb.Min.X + bb.Max.X) / 2.0
    dy = (y1 + cfg["title_gap"] - bb.Min.Y) if above else (y0 - cfg["title_gap"] - bb.Max.Y)
    if abs(dx) > 1e-6 or abs(dy) > 1e-6:
        log.before("ElementTransformUtils.MoveElement(title)", dx=dx, dy=dy)
        ElementTransformUtils.MoveElement(doc, note.Id, XYZ(dx, dy, 0))
        doc.Regenerate()
        bb = note.get_BoundingBox(sheet)
        log.after("ElementTransformUtils.MoveElement(title)", bbox="%s..%s" % (fmt_xyz(bb.Min), fmt_xyz(bb.Max)))
    return note, (bb.Min.X, bb.Min.Y, bb.Max.X, bb.Max.Y)


# ======================================================================= one room
def process_room(doc, room, link_inst, sheet, cursor, row_index, cfg, elems, existing_names, log):
    """Create 4 views, place them, add title/outline. Runs inside its own
    Transaction. Returns (new_top_y, n_views). Raises on failure (rolled back)."""
    link_tf = link_inst.GetTotalTransform() if link_inst is not None else None
    if link_tf is not None:
        log.info("Link '%s' transform origin %s BasisX %s" % (
            link_inst.Name, fmt_xyz(link_tf.Origin), fmt_xyz(link_tf.BasisX)))
    specs, level = build_room_specs(room, link_tf, cfg, log)

    t = Transaction(doc, "Int Elevs - %s" % (room.Number or room_name(room)))
    log.before("Transaction.Start", name=t.GetName())
    t.Start()
    log.after("Transaction.Start")
    try:
        names = []
        for s in specs:
            base = geometry.view_base_name(cfg["name_source"], cfg["name_prefix"],
                                           room_name(room), s["compass"])
            names.append(geometry.unique_name(base, existing_names))
        if cfg["view_kind"] == "Interior elevation":
            plan = find_plan_view(doc, specs[0]["level_z"], elems.get("start_view"), log)
            views = make_elevations(doc, specs, elems["view_type"], plan, cfg, names, elems["template"], log)
        else:
            views = [make_section(doc, s, elems["view_type"], cfg, nm, elems["template"], log)
                     for s, nm in zip(specs, names)]
        doc.Regenerate()
        for v, s in zip(views, specs):
            verify_view(v, s, log)
            if cfg["add_outline"]:
                add_outline(doc, v, s, cfg["outline_weight"], log)
        left, top = cursor
        rects = []
        vps = []
        x = left
        for v, s in zip(views, specs):
            vp, rect = place_view(doc, sheet, v, s, cfg["scale"], x, top, log)
            rects.append(rect)
            vps.append(vp)
            x = rect[2] + cfg["view_gap"]
        row = (min(r[0] for r in rects), min(r[1] for r in rects),
               max(r[2] for r in rects), max(r[3] for r in rects))
        bottom = row[1]
        if cfg["add_title"]:
            text = geometry.title_text(cfg["title_pattern"], room_name(room), room.Number,
                                       level.Name if level is not None else "")
            note, tb = add_title(doc, sheet, text, elems["text_type"], cfg, row, log)
            bottom = min(bottom, tb[1])
            if cfg["title_position"] == "Above" and row_index > 0:
                # rows after the first: the cursor is the top of the title,
                # so move views + title down by the title's height above the row
                shift = tb[3] - top
                ids = List[ElementId]([vp.Id for vp in vps] + [note.Id])
                log.before("ElementTransformUtils.MoveElements(row)", dy=-shift)
                ElementTransformUtils.MoveElements(doc, ids, XYZ(0, -shift, 0))
                doc.Regenerate()
                log.after("ElementTransformUtils.MoveElements(row)")
                bottom -= shift
        log.before("Transaction.Commit")
        status = t.Commit()
        log.after("Transaction.Commit", status=status)
        if status != TransactionStatus.Committed:
            raise RuntimeError("transaction ended with status %s" % status)
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            log.info("Rolling back room transaction")
            t.RollBack()
        raise
    return bottom - cfg["room_gap"], len(specs)
