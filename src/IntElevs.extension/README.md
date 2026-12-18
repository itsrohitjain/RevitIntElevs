# Int Elevs (pyRevit extension, Collab Studio)

Author: Rohit Jain | Collab Studio LLP · Licence: MIT · Revit 2024 · pyRevit 7.1
Source: https://github.com/itsrohitjain/RevitIntElevs

Ribbon: tab **Int Elevs** → panel **Room Tools** → button **Int Elevs**.

## Use

1. Open a floor plan and click **Int Elevs**.
2. Choose **Interior elevation** or **Section**, the sheet, scale and other settings,
   then **Create Elevations**.
3. Click a room; choose **Pick another room** or **Done – create elevations**
   (or tick "Use selected rooms" if rooms were selected before).
4. Revit opens the sheet: click the top-left point for the views.

Each room gets four views square to its own walls, named
`<Room name> - North / East / South / West` (or your own prefix), side by side
on the sheet. More rooms stack below.

Distances are in the project's units (mm or inches).
Log: `Desktop\RoomElevations_Diagnostic.txt`.

## Install

Unzip so that `%APPDATA%\pyRevit\Extensions\IntElevs.extension` exists, then
restart Revit (or pyRevit → Reload).
