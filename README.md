# ScanLab

A FreeCAD workbench to go from a 3D scan to a parametric model.

Version 0.1 imports and aligns scans:

- **Import scan**: meshes (STL, OBJ, PLY, 3MF) and point clouds (XYZ, ASC,
  PTS) from 3D scanners, with their colours. The unit is read from the file
  or guessed from the size, and the panel shows the size before importing.
  The scan is stored in the `.FCStd` file.
- **Lighter scan while the view moves**: heavy scans are swapped for a
  decimated proxy while the camera moves and drawn whole when it stops.
- **Align 3-2-1**: paint a plane, an axis and an origin on the scan, choose
  the axes they become, then move the scan or create a coordinate system.
  **Auto-align (PCA)** uses the principal axes instead.

Double-click a scan or an alignment in the tree to open its panel again.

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
scanlab/core/       numpy only, no FreeCAD: readers, units, LOD, fitting, alignment
scanlab/lifecycle.py every observer, Coin callback, timer and event filter
scanlab/features/   document objects (ScanObject, AlignFrame) and view providers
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
```

`check_gui.py` drives the real panels (import, proxy, painting with the
mouse, a sketch edited with the panel open, undo, closing the document) and
writes its log to `scanlab_check_gui.log` in the temporary folder.

Strings shown to users are in English; translations are in `translations/`
(see its README).

## License

LGPL-2.1-or-later, see `LICENSE`.
