# -*- coding: utf-8 -*-
"""Int Elevs - Collab Studio (Stage A: section-view prototype).

Select rooms in Revit first, then run. Creates four interior views per room,
oriented to the room's own geometry, and places them side by side on a sheet.
"""
__title__ = "Int\nElevs"
__author__ = "Rohit Jain | Collab Studio LLP"

import os
import traceback

from Autodesk.Revit.DB import (
    ElementId, FilteredElementCollector, RevitLinkInstance, TransactionGroup, View, ViewType,
)
from Autodesk.Revit.DB.Architecture import Room
from Autodesk.Revit.Exceptions import OperationCanceledException
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType

from pyrevit import HOST_APP, forms, revit

import cs_roomelev
from cs_roomelev import diag, geometry, revit_ops, settings

doc = revit.doc
uidoc = revit.uidoc
log = diag.DiagLog()


class LinkedRoomFilter(ISelectionFilter):
    """Allows picking rooms inside Revit links (ObjectType.LinkedElement)."""

    def __init__(self, host_doc):
        self.host_doc = host_doc

    def AllowElement(self, elem):
        return isinstance(elem, RevitLinkInstance)

    def AllowReference(self, ref, point):
        if ref.LinkedElementId == ElementId.InvalidElementId:
            return False
        inst = self.host_doc.GetElement(ref.ElementId)
        if not isinstance(inst, RevitLinkInstance):
            return False
        ldoc = inst.GetLinkDocument()
        if ldoc is None:
            return False
        return isinstance(ldoc.GetElement(ref.LinkedElementId), Room)


def pick_linked_rooms():
    """Click a linked room, then 'Pick another room' or 'Done'."""
    def one(n):
        r = uidoc.Selection.PickObject(ObjectType.LinkedElement, LinkedRoomFilter(doc),
                                       "Click a room in the linked model (Esc to cancel)")
        inst = doc.GetElement(r.ElementId)
        room = inst.GetLinkDocument().GetElement(r.LinkedElementId)
        if room is None or room.Area <= 1e-6 or room.Location is None:
            log.warn("picked linked room %s is unplaced/not enclosed - skipped" % r.LinkedElementId.IntegerValue)
            forms.alert("That room is not placed or not enclosed - pick another.", title="Int Elevs")
            return None
        return (inst, room)

    return revit_ops.pick_loop(
        one, lambda it: "%s %s (link %s)" % (it[1].Number or "", revit_ops.room_name(it[1]), it[0].Name),
        lambda it: (it[0].Id.IntegerValue, it[1].Id.IntegerValue), log)


def main():
    log.banner("RUN START - Int Elevs %s" % cs_roomelev.VERSION)
    log.environment(HOST_APP.app, cs_roomelev.VERSION)
    log.info("Document: %s | path: %s | linked/family=%s" % (doc.Title, doc.PathName, doc.IsFamilyDocument))

    if doc.IsFamilyDocument:
        forms.alert("Run this tool in a project, not a family.", title="Int Elevs")
        return

    active_rooms, linked_items, skipped = revit_ops.preselected_rooms(uidoc, log)
    data = revit_ops.collect_project_data(doc)
    log.info("Project data: %d sheets, %d section types, %d elevation types, %d text types" % (
        len(data["sheets"]), len(data["view_types"]["Section"]),
        len(data["view_types"]["Interior elevation"]), len(data["text_types"])))
    if not data["sheets"]:
        forms.alert("The project has no sheets. Create a sheet first.", title="Int Elevs")
        log.warn("aborted: no sheets")
        return
    if not data["view_types"]["Section"] and not data["view_types"]["Interior elevation"]:
        forms.alert("The project has no Section or Elevation view type.", title="Int Elevs")
        log.warn("aborted: no view types")
        return
    start_view = uidoc.ActiveView
    log.info("Active view at start: '%s' (%s)" % (start_view.Name, start_view.ViewType))

    saved = settings.load()
    xaml = os.path.join(os.path.dirname(__file__), "ui.xaml")
    from cs_roomelev import ui
    unit = revit_ops.display_unit(doc, log)
    win = ui.ElevationWindow(xaml, data, saved, len(active_rooms), len(linked_items),
                             log.path, cs_roomelev.VERSION, unit)
    win.ShowDialog()
    if not win.result:
        log.info("Dialog cancelled")
        return
    raw, cfg = win.result["raw"], win.result["cfg"]
    settings.save(raw)
    for k in sorted(raw):
        log.info("setting %s = %s" % (k, raw[k]))

    kind = cfg["view_kind"]
    type_name = cfg["elevation_type"] if kind == "Interior elevation" else cfg["section_type"]
    elems = {
        "sheet": data["sheets"][cfg["sheet"]],
        "view_type": data["view_types"][kind][type_name],
        "template": data["templates"][kind].get(cfg["view_template"]),
        "start_view": start_view,
        "text_type": data["text_types"].get(cfg["text_type"]) if cfg["add_title"] else None,
    }

    # ---- rooms (selection only after the modal dialog is closed)
    pick = cfg["room_mode"] == "Pick rooms after Create"
    if pick and start_view.ViewType not in (ViewType.FloorPlan, ViewType.CeilingPlan, ViewType.AreaPlan):
        forms.alert("To pick rooms, open a floor plan first, then run Int Elevs again.\n"
                    "(Or select the rooms in a schedule and choose 'Use selected rooms'.)",
                    title="Int Elevs")
        log.warn("aborted: pick mode needs a plan view, active view is %s" % start_view.ViewType)
        return
    if cfg["room_source"] == "Linked model":
        if pick:
            log.before("Selection.PickObject loop (linked rooms)")
            items = pick_linked_rooms()
            log.after("Selection.PickObject loop (linked rooms)", count=len(items))
        else:
            items = linked_items
    else:
        if pick:
            items = [(None, r) for r in revit_ops.pick_rooms(uidoc, log)]
        else:
            items = [(None, r) for r in active_rooms]
    if not items:
        forms.alert("No valid rooms to process.", title="Int Elevs")
        log.warn("aborted: no rooms")
        return
    for inst, r in items:
        log.info("Room: %s level=%s link=%s" % (
            revit_ops.room_label(r), r.Level.Name if r.Level else None, inst.Name if inst else "-"))

    # ---- sheet + insertion point (before any transaction)
    sheet = elems["sheet"]
    log.before("UIDocument.ActiveView", sheet=sheet.SheetNumber)
    uidoc.ActiveView = sheet
    log.after("UIDocument.ActiveView", active=uidoc.ActiveView.Id.IntegerValue)
    log.before("Selection.PickPoint")
    pt = uidoc.Selection.PickPoint("Click the top-left insertion point for the elevations")
    log.after("Selection.PickPoint", point=diag.fmt_xyz(pt))

    existing = set(v.Name for v in FilteredElementCollector(doc).OfClass(View).ToElements())
    cursor_top = pt.Y
    ok, failed, n_views = [], [], 0

    tg = TransactionGroup(doc, "Int Elevs")
    log.before("TransactionGroup.Start")
    tg.Start()
    log.after("TransactionGroup.Start")
    try:
        for row, (inst, room) in enumerate(items):
            label = revit_ops.room_label(room)
            log.info("---- Room %d/%d: %s" % (row + 1, len(items), label))
            try:
                new_top, nv = revit_ops.process_room(
                    doc, room, inst, sheet, (pt.X, cursor_top), len(ok), cfg, elems, existing, log)
                cursor_top = new_top
                n_views += nv
                ok.append(label)
                log.info("Room OK: %s (next row top %.5f ft)" % (label, cursor_top))
            except geometry.GeometryError as e:
                log.exc("Room skipped (geometry): %s" % label)
                failed.append(u"%s: %s" % (label, e))
            except Exception as e:
                log.exc("Room failed and was rolled back: %s" % label)
                failed.append(u"%s: %s" % (label, e))
        if ok:
            log.before("TransactionGroup.Assimilate")
            st = tg.Assimilate()
            log.after("TransactionGroup.Assimilate", status=st)
        else:
            log.before("TransactionGroup.RollBack")
            tg.RollBack()
            log.after("TransactionGroup.RollBack")
    except Exception:
        log.exc("unexpected error - rolling back the whole run")
        if tg.HasStarted() and not tg.HasEnded():
            tg.RollBack()
        raise

    msg = u"%d room(s) done, %d view(s) created on sheet %s." % (len(ok), n_views, sheet.SheetNumber)
    if failed:
        msg += u"\n\nNot created:\n- " + u"\n- ".join(failed)
    msg += u"\n\nLog: %s" % log.path
    log.info("RUN END: ok=%d failed=%d views=%d errors=%d warnings=%d" % (
        len(ok), len(failed), n_views, log.errors, log.warnings))
    forms.alert(msg, title="Int Elevs")


try:
    main()
except revit_ops.PickCancelled:
    log.info("User cancelled room picking - nothing was changed")
except OperationCanceledException:
    log.info("User cancelled (Esc) - nothing was changed")
except Exception:
    log.exc("UNHANDLED ERROR")
    forms.alert("Int Elevs stopped with an error:\n\n%s\n\nLog: %s" % (
        traceback.format_exc(), log.path), title="Int Elevs - error")
