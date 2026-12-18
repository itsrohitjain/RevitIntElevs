# Stage A — what to test in Revit 2024 (and what to send back)

Nothing here has run in Revit yet. Every item is UNVERIFIED until a run's
diagnostic log confirms it. (These map to the brief's 13-case plan as far as
Stage A covers it; Stage B/C cases come later.)

## Setup (once)
1. In Revit 2024: **pyRevit tab → Reload**.
2. A new tab **Int Elevs** should appear with the button **Int Elevs**.
3. Optional: delete `Desktop\RoomElevations_Diagnostic.txt` so the log has only these tests.

## Tests (one run each; tick and note what you see)
| # | Setup | Check |
|---|-------|-------|
| 1 | Rectangular room aligned to project axes, defaults | 4 views A–D, each looks at a wall from inside (not outside, not mirrored: left/right as you would see standing in the room); crops tight to the room; 5 cm in front of the wall, 30 cm beyond |
| 2 | Same room on the sheet | 4 views touch edge to edge, first view's crop top-left at the clicked point, room corner continues across adjacent views |
| 3 | Rotated room (e.g. 30°) | views square to the room walls, not to project north |
| 4 | L-shaped room | 4 views, near wall visible, far wall (back of the L) visible |
| 5 | Room with a niche ≤ 100 × 50 cm, suppression on, then off | on: same 4 views, niche back still visible; log shows "Pocket suppressed" |
| 6 | Starting wall = North-most / East-most / Longest / Revit order | first view on the sheet changes accordingly |
| 7 | Height mode Absolute, top 300 / bottom 5 | crop from 5 cm below level to 300 cm above |
| 8 | Title: each pattern, Above/Below, Left/Center/Right, text type 2.5mm Arial | text and gap correct |
| 9 | 3 rooms (selected, or picked after Create) | rows stacked with 50 mm gap, titles don't overlap the next row |
| 10 | Linked model room (Tab-select it, or pick after the dialog) | views created in host, oriented correctly |
| 11 | View template chosen; outline on | template applied; thick rectangle in each view |
| 12 | Press Esc at the click-point prompt | nothing created, log says "User cancelled" |
| 13 | Include an unplaced or not-enclosed room among valid ones | bad room reported and skipped, others created |

## Send back
* `Desktop\RoomElevations_Diagnostic.txt` (whole file)
* A screenshot of the sheet for tests 1–4, and of one view per test where something looks wrong
* Any error dialog text
