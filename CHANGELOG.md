# Changelog

## 0.6.0 — 2026-12-18 (not yet tested in Revit)
* Renamed the tool to **Int Elevs**: extension folder `IntElevs.extension`, tab
  `Int Elevs`, panel `Room Tools`, button `Int Elevs`, dialog header, messages and
  transaction names. Settings carry over (same config section).
* New minimal icon: "IE" in Segoe UI Black inside a rounded outlined square,
  exactly centred; light and dark ribbon versions (tools/make_icons.ps1).
* Previous name in this changelog: Claude-Elevations (0.2.0 - 0.5.0).

## 0.5.0 — 2026-12-18 (not yet tested in Revit)
* **Picking rooms**: after each room you click, a small window asks
  **Pick another room** or **Done - create elevations** (default). Cancel / the X stops
  the tool with nothing changed. Esc is no longer needed (Esc during a pick still
  counts as Done once at least one room is picked). Same for linked rooms.
* Defaults: offset from wall 0, top padding 0, bottom padding 0 (crop = room height).

## 0.4.0 — 2026-12-18 (not yet tested in Revit)
User feedback on 0.3.0 (and the 0.3.0 diagnostic log):
* **Picking rooms**: click rooms one by one, picked rooms highlight, press **Esc** when
  done - no more Finish button in the options bar. Esc before any pick cancels.
  Same for linked rooms.
* **View names** are now `<Room name> - <Direction>` (e.g. `Kitchen - North`), or
  `<your prefix> - <Direction>` with "Custom prefix". Directions use 8 compass words.
  The old "CE 1 Room - A (N)" names are gone.
* **Room title text note is now off by default** (new setting key, so old saved
  "on" does not carry over). The stray "Room - 1" seen in testing was the first test
  run's title, which a second run's views were placed over.
* **All distances in the project's units**: mm in metric projects, inches in imperial
  projects (from Project Units > Length). Stored internally in mm. Labels show the unit.
* Dialog: new "View names" panel; "Sheet layout" panel with view/room gaps and the
  optional title note settings.
* Fix: false "gap of N cm before segment" boundary warnings in the log.

## 0.3.0 — 2026-12-18 (not yet tested in Revit)
User feedback on 0.2.0:
* **Rooms no longer have to be selected first.** New choice "Use selected rooms (n)" /
  "Pick rooms after Create": after the dialog you click rooms in the plan and press
  Finish. Works for linked rooms too. Picking needs a plan view to be active.
* **Create as: Interior elevation or Section.** Interior elevation places one
  ElevationMarker at the room centre, rotated to the room's own axis, on the floor
  plan of the room's level (the plan you started from if it matches), creates the four
  elevations, matches each to its wall by view direction, sets the crop width/height
  and the far clip (far wall + far clip). Section works as before.
* **Gap between views** on the sheet (new, default 10 mm) - views no longer touch.
* **Title gap, room gap and view gap are in millimetres on the sheet**
  (defaults 10 / 50 / 10 mm). Model distances (offset, far clip, heights, pockets) stay in cm.
* Templates list follows the chosen view kind. View names now start with "CE".

## 0.2.0-stageA — 2026-12-18 (not yet tested in Revit)
* Renamed the tool to **Claude-Elevations**: extension folder
  `Claude-Elevations.extension`, tab `Claude-Elevations`, panel `Room Tools`,
  button `Claude-Elevations`, dialog header, transaction names.
* New Claude-style terracotta starburst icon (light + dark ribbon).
* New ribbon ids, so no stale buttons from earlier builds are reused.

## 0.1.1-stageA — 2026-12-18 (not yet tested in Revit)
* Fix: "Availability Command Load Failure" (TypeLoadException) on load. The ribbon
  button kept a stale availability class from an earlier build with the same
  button path; the button now declares `context: doc-project`, so pyRevit writes
  its own availability class (button enabled only in project documents).

## 0.1.0-stageA — 2026-12-18 (not yet tested in Revit)
* Stage A prototype: four Section views per room from the room's local frame.
* Core-boundary loop cleaning, collinear merge, pocket/niche suppression.
* Start wall: Revit order / N / S / E / W-most / longest.
* Height modes: room height + padding, absolute from level.
* Sheet placement from a clicked top-left point using the exact
  projection-to-sheet transform; rooms stacked with a room gap.
* Room title TextNote (4 patterns, text type, above/below, L/C/R, gap).
* Optional view template; optional thick room-profile outline.
* Diagnostic log on the Desktop; per-room transaction rollback.
* Static checks: CPython geometry unit tests (23), IronPython 3.4.2 compile, WPF XAML parse.
