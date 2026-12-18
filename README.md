# Int Elevs — interior elevations for Revit rooms (pyRevit)

<img src="docs/icon_options.png" alt="Int Elevs icon options" width="480">

**Int Elevs** is a pyRevit extension for Autodesk Revit 2024 that creates the four
interior elevations of a room in one go and lays them out on a sheet.

Author: Rohit Jain | Collab Studio LLP · Licence: [MIT](LICENSE) · Revit 2024 · pyRevit 7.1

> Early release (0.6.0). Developed and tried in Revit 2024 with pyRevit 7.1.
> Please report problems with the diagnostic log described below.

## What it does

* Pick rooms in a plan (or use the rooms already selected; linked-model rooms work too).
* Choose **Interior elevation** (one elevation marker per room, four views) or **Section**.
* Each room gets four views that are square to the room's **own** walls, not to project north,
  cropped to the room's width and height.
* Views are named `<Room name> - North / East / South / West`, or `<your prefix> - North …`.
* Click a top-left point on a sheet: the four views are placed side by side with a gap you
  set; further rooms stack below.
* Optional: room title text note, view template, thick room-profile outline.
* All distances are entered in the project's units (mm in metric projects, inches in imperial).

## Install

1. Download `IntElevs_<version>.zip` from [Releases](../../releases).
2. Close Revit and unzip it into `%APPDATA%\pyRevit\Extensions\`
   (you should get `%APPDATA%\pyRevit\Extensions\IntElevs.extension`).
3. Start Revit: a tab **Int Elevs** appears with the **Int Elevs** button.

Or clone this repository and add its `src` folder to pyRevit
(pyRevit → Settings → Custom Extension Directories), then Reload.

## Use

1. Open a floor plan.
2. Click **Int Elevs**, choose the settings, click **Create Elevations**.
3. Click a room. A small window asks **Pick another room** or **Done – create elevations**.
4. Revit opens the target sheet: click the top-left point for the first room's views.

## Settings

| Setting | Default |
|---|---|
| Create as | Interior elevation (or Section) |
| Offset from wall / far clip | 0 / 300 mm |
| Height | Room height + padding (top 0, bottom 0), or absolute from level |
| Starting wall | Revit order, North/South/East/West-most, or longest wall |
| Pocket / niche suppression | on, max 1000 mm wide × 500 mm deep |
| View names | Room name, or custom prefix, + direction |
| Gap between views / rooms | 10 / 50 mm on the sheet |
| Room title text note | off |

Settings are remembered between runs.

## Diagnostics

Every run appends a detailed log to `Desktop\RoomElevations_Diagnostic.txt`
(Revit version, settings, room boundaries, view transforms, every API call, errors).
Attach it when reporting an issue.

## Repository layout

```
src/IntElevs.extension/      the pyRevit extension (what goes into the ZIP)
  lib/cs_roomelev/           geometry (pure Python), Revit operations, dialog, settings, log
tests/                       CPython unit tests for geometry and settings
tools/build.py               builds builds/IntElevs_<version>.zip (never overwrites)
tools/static_check.ps1       compiles with pyRevit's IronPython and parses the XAML
tools/make_icons.ps1         draws the button icons
PLAN.md, CHANGELOG.md        design notes and version history
```

Run the tests with `python -m unittest discover -s tests`.
