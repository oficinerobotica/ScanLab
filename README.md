# ScanLab

A FreeCAD workbench to go from a 3D scan to a parametric model.

Version 0.2 imports and aligns scans and fits shapes to them:

- **Import scan**: meshes (STL, OBJ, PLY, 3MF) and point clouds (XYZ, ASC,
  PTS) from 3D scanners, with their colours. The unit is read from the file
  or guessed from the size, and the panel shows the size before importing.
  The scan is stored in the `.FCStd` file.
- **Lighter scan while the view moves**: heavy scans are swapped for a
  decimated proxy while the camera moves and drawn whole when it stops.
- **Align 3-2-1**: paint a plane, an axis and an origin on the scan, choose
  the axes they become, then move the scan or create a coordinate system.
  **Auto-align (PCA)** uses the principal axes instead.
- **Fit primitive**: paint a region and fit a plane, a cylinder, a sphere
  or a cone (RANSAC, then least squares); create a datum and a Part solid,
  with sizes rounded to standard values if you like.
- **Section to sketch**: cut the scan with XY, XZ, YZ or a datum plane, at
  an offset, and get a Sketcher sketch of lines, arcs, circles and splines
  within a tolerance. Only coincident and tangent joins (and, if you like,
  horizontal and vertical lines) are added, never a dimension: the sketch
  solves, and the dimensions that matter are yours to add. In the panel's
  preview, click an element to make it a line, an arc or a spline, or to
  merge it with its neighbour.

**Settings…** (the gear) opens ScanLab's settings in a window of their
own, as ShowRoom's preferences.

The panels open in the task panel, with OK and Cancel. Double-click a scan,
an alignment, a fit or a section in the tree to open its panel again.

## Roadmap

| Version | Content |
|---|---|
| 0.1 | Import, light proxy, 3-2-1 alignment |
| 0.2 | Fit primitives (plane, cylinder, sphere, cone) |
| 0.3 | Section of the scan → sketch |
| 0.4 | Deviation between scan and CAD, with a report |
| 0.5 | Cleaning |

## Install

Requires FreeCAD 1.0 or newer (tested on 26.3) and nothing else: numpy ships
with FreeCAD.

Clone or unzip the repository into FreeCAD's `Mod` folder (shown by
`App.getUserAppDataDir()` in the Python console, plus `Mod/`), or link it
there:

```sh
ln -s ~/Progetti/ScanLab ~/.local/share/FreeCAD/v26-3/Mod/ScanLab
```

Restart FreeCAD and pick **ScanLab** in the workbench list.

## Development

```
scanlab/core/       numpy only, no FreeCAD: readers, units, LOD, fitting,
                    alignment, primitives (RANSAC), standard sizes
scanlab/lifecycle.py every observer, Coin callback, timer and event filter
scanlab/features/   document objects (ScanObject, AlignFrame, FitPrimitive)
                    and view providers
scanlab/viewport/   Coin nodes, proxy while navigating, brush
scanlab/ui/         QML panels and their Python controllers
scanlab/commands/   toolbar commands
tests/              pytest for core and lifecycle; tests/freecad/ inside FreeCAD
```

Tests and checks, from the repository folder:

```sh
python3 -m pytest
ruff check .
mypy
freecadcmd tests/freecad/check_document.py
freecad tests/freecad/check_gui.py
freecad tests/freecad/check_fit.py
freecad tests/freecad/check_align_apply.py
freecad tests/freecad/check_settings.py
freecad tests/freecad/check_section.py
```

`check_gui.py` drives the real panels (import, proxy, painting with the
mouse, a sketch edited with the panel open, undo, closing the document) and
writes its log to `scanlab_check_gui.log` in the temporary folder.
`check_fit.py` fits a cylinder through the Fit panel, with a sketch created
while it is open, and logs to `scanlab_check_fit.log`; `check_align_apply.py`
presses Apply twice in the Align panel (`scanlab_check_align_apply.log`);
`check_settings.py` clicks through the settings window
(`scanlab_check_settings.log`); `check_section.py` makes a sketch from a
section through the Section panel, in a Part Design body too, and pads it
(`scanlab_check_section.log`).
The synthetic scans the checks and the tests share are in
`tests/shapes.py` (numpy only, so FreeCAD needs no pytest).

Strings shown to users are in English; translations are in `translations/`
(see its README).

## License

LGPL-2.1-or-later, see `LICENSE`.
