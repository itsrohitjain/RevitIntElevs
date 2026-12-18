# Collab Studio Room Elevations — Technical Implementation Plan

Target: Autodesk Revit 2024, pyRevit 7.1 (IronPython 2.7.12 engine, also py3-syntax-safe).
Author: Rohit Jain | Collab Studio LLP. Licence: MIT (to match RevitTextTools).

## 1. Reference repo review — AndreyStartsev/pyRevit-RoomElevations

* **Licence: none.** GitHub reports `license: null` and the repo has no LICENSE file
  (checked 2026-12-18, latest commit `0152176`). With no licence the code is
  all-rights-reserved, so **no code is copied**. It is used only as a functional
  reference; this extension is written from scratch.
* What it does: one `ViewSection.CreateSection` per boundary segment (Finish boundary),
  pocket suppression, start-wall ordering, sheet row placement, title note, link support.
* Problems that this project must not repeat:
  * Creates N sections per room (one per segment), not four elevations oriented to the
    room; no local frame, so skewed rooms and L-shapes give many small views.
  * Uses the **Finish** boundary; the brief needs **Core Boundary**.
  * Relies on loop winding for the look direction (`wall × up`) without checking the
    polygon orientation, so a clockwise loop flips every view (mirrored / looking out).
  * Many bare `except: pass` blocks; failures are silent; no diagnostics.
  * Changes the active view inside a TransactionGroup; one transaction per room-stage
    with no per-room rollback.
  * Viewport placement uses an outline/crop-visible trick instead of the exact
    projection-to-sheet transform available since Revit 2022.
  * Absolute height mode measures from the room's base offset, not the level.

## 2. Architecture

```
Claude-Elevations.extension/   (renamed from CollabStudioRoomElevationGenerator in 0.2.0)
  extension.json
  README.md
  lib/cs_roomelev/
    __init__.py      version string
    geometry.py      PURE PYTHON (no Revit imports) — unit-tested with CPython
    diag.py          diagnostic logger -> %USERPROFILE%\Desktop\RoomElevations_Diagnostic.txt
    settings.py      defaults, validation, pyRevit config load/save
    revit_ops.py     all Revit API calls (rooms, boundaries, views, sheets, notes)
    ui.py            WPF window class (pyrevit.forms.WPFWindow)
  Claude-Elevations.tab/Room Tools.panel/Claude-Elevations.pushbutton/
    bundle.yaml  script.py  ui.xaml  icon.png  icon.dark.png
```

Rule: geometry decisions (frame, crops, ordering, layout maths) live in `geometry.py`
and are tested outside Revit; `revit_ops.py` only converts XYZ <-> tuples and calls the API.
Stage B replaces only the view-creation function; the specs from `geometry.py` stay.

## 3. Geometry pipeline (per room)

1. **Boundary**: `GetBoundarySegments(SpatialElementBoundaryOptions(CoreBoundary))`.
   Pick the outer loop = loop with the largest |signed area| (islands ignored, logged).
   Arcs/splines are reduced to their chord (logged as a warning). Linked rooms: every
   point goes through `RevitLinkInstance.GetTotalTransform()`.
2. **Clean**: drop edges < 1 cm, then remove collinear vertices (angle tol 0.5°,
   includes wrap-around and 180° spikes). Force CCW orientation (signed area > 0).
   Invalid if < 3 vertices or area < 0.01 m² → room skipped with a clear message.
3. **Pocket/niche suppression** (optional; max width 100 cm, depth 50 cm): a chain
   between two collinear, same-direction edges whose intermediate vertices all lie on the
   *outward* side within the depth limit and whose opening is ≤ the width limit is
   replaced by a straight edge. Repeat until stable. Each suppression is logged.
4. **Local frame**: dominant direction = length-weighted angle mode of all edges
   modulo 90° (tol 1°), normalised to (-45°, 45°] so local X is the axis nearest project
   east. `X = (cos θ, sin θ, 0)`, `Y = Z × X`, `Z = (0,0,1)` — right-handed, orthonormal.
5. **Four elevation specs**, clockwise seen from above: look +Y, +X, −Y, −X (local).
   For look direction `L`: right vector `R = (L.y, −L.x)`; facing walls = edges whose
   outward normal · L > cos 1°.
   * near wall = nearest facing wall (suppressed polygon); far wall = farthest facing wall
     of the *unsuppressed* polygon (so niche backs are still inside the far clip).
   * cut plane = near wall − offset (5 cm); far clip = far wall + far clip (30 cm).
   * crop width = full room extent along R; origin on the cut plane at crop centre.
   * view transform: `BasisX = R`, `BasisY = Z`, `BasisZ = −L` (Revit views look along
     −BasisZ; ViewDirection points at the viewer). Check: `X × Y = Z`, det = +1,
     orthonormal — asserted before every CreateSection; failure aborts that room.
6. **Height**: origin Z = room base (`Level.ProjectElevation + Room.BaseOffset`).
   *Room Height + Padding*: −bottom … `Room.UnboundedHeight` + top.
   *Absolute from level*: (level − bottom) … (level + top), re-expressed relative to base.
7. **Start wall**: rotate the clockwise list so the first view is: Revit order (the
   direction faced by the first Revit boundary segment), N/S/E/W-most (largest dot of L
   with project N/S/E/W), or Longest (largest total facing wall length).

## 4. Revit stages

* **Stage A (this build)** — `ViewSection.CreateSection` with the spec's BoundingBoxXYZ
  and a Section ViewFamilyType. Proves frames, crops, ordering, sheet layout, titles,
  outline, transactions and logging.
* **Stage B** — `ElevationMarker.CreateElevationMarker(doc, elevTypeId, origin, scale)`
  on the room's plan view, rotate the marker by θ about its vertical axis,
  `marker.CreateElevation(doc, planViewId, i)` for i = 0..3, then map each Revit index to
  our spec by comparing `ViewDirection`, set CropBox extents + `VIEWER_BOUND_OFFSET_FAR`.
  Verify against the Stage A section of the same room (same crop on the sheet).
* **Stage C** — final WPF polish, elevation family type dropdown replaces section type,
  packaging script (versioned ZIP, never overwrites), changelog, icons.

## 5. Sheet placement

1. Before any transaction: activate the target sheet, `PickPoint` top-left (cancel → clean exit).
2. Per view: `Viewport.Create` at origin, `Regenerate`, then map the crop rectangle's model
   corners → projection (`View.GetModelToProjectionTransforms`) → sheet
   (`Viewport.GetProjectionToSheetTransform`) and move the viewport so the crop's top-left
   lands exactly on the cursor; cursor advances by the crop width. Fallback if those calls
   fail: width = crop / scale with `GetBoxOutline` centre (logged as fallback).
3. Title TextNote (unwrapped) above/below with gap; position corrected from its real
   bounding box for Left/Centre/Right. Next room row starts below the lowest of
   views/title minus the room gap.

## 6. Transactions & errors

TransactionGroup per run; one Transaction per room (views + viewports + title + outline).
A failing room is rolled back alone and reported; the group is assimilated if ≥ 1 room
succeeded, else rolled back. `OperationCanceledException` is caught separately (logged as
user cancel). No bare `except`; every caught exception is logged with traceback and shown.
WPF handlers make no Revit API calls: all document data is collected before the dialog,
and selection/picking happens only after the modal dialog has closed.

## 7. Diagnostics

Appends to `%USERPROFILE%\Desktop\RoomElevations_Diagnostic.txt`, one `RUN START` block per
run: tool version, Revit version/build, pyRevit version, engine, document, full settings,
room ids/names, raw + cleaned boundary coordinates, suppressed pockets, frame angle, every
spec, every transform + check, before/after each API call (CreateSection, set crop, scale,
template, Viewport.Create, SetBoxCenter, TextNote.Create, transactions) and full tracebacks.

## 8. Testing

* Static: `py_compile` all Python; XAML parsed by WPF's `XamlReader` in PowerShell;
  CPython unit tests for geometry.py (rectangle, rotated rectangle, CW loop, L-shape,
  niche, collinear splits, degenerate loops, handedness of every transform).
* Revit: only the user can run it. Nothing is marked as passed until a diagnostic log from
  a real run confirms it. The brief's 13-case test plan is the acceptance gate per stage;
  Stage A checklist is in `TESTING_STAGE_A.md`.
