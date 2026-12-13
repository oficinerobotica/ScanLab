# Changelog

## ScanLab 0.2.0

New
- Section to sketch: cut a scan with the document's XY, XZ or YZ plane, or a datum plane,
  at an offset along its normal, and make the section a Sketcher sketch. Lines, arcs,
  circles and cubic B-splines follow the scanned points within a tolerance (0.2 mm to
  start); the scanner's noise is smoothed out before the elements are chosen and each one
  is then fitted to the points as scanned. Neighbours meet exactly: at their intersection,
  or where they touch when they are tangent.
- Section to sketch: only safe constraints, so the sketch always solves: coincident ends,
  tangent where an arc runs smoothly into its neighbour, and horizontal and vertical lines
  (a switch). No dimension is added: you add the ones that matter in Sketcher. Should the
  solver refuse something, the horizontal and vertical lines go first, then the tangents.
- Section to sketch: the panel previews the sketch (wheel zooms, drag moves, double click
  shows it all) and draws it on the scan. Click an element to make it a line, an arc or a
  spline, or to merge it with the element before or after it; the changes are kept with
  the section. OK makes the section and its sketch, in the active Part Design body if
  there is one; double-click the section to change it later (the sketch is rewritten,
  Ctrl+Z brings back what was there). Works on meshes; on point clouds the section is
  rougher. The settings window has what a new section starts with.
- Fit primitive: paint a region of a scan with the brush and fit a plane, a cylinder, a
  sphere or a cone to it. RANSAC finds the shape among the points the brush caught past an
  edge, least squares refine it on the points that belong to it; the panel shows the
  diameter (or the cone's angle), the height, the inliers and the RMS as you paint, and
  draws the points left out in red.
- Fit primitive: OK creates a datum (plane, line or point) and a Part solid (plane,
  cylinder, sphere, cone), or only one of them. "Round to a standard value" builds the
  solid with the nearest standard diameter (metric, or inch when clearly closer) or cone
  angle (90°, 82°, 118°…); the measured values stay in the fit's properties.
- Align 3-2-1: an Apply button beside OK and Cancel. It moves the scan (or places the
  coordinate system) and leaves the panel open, so the alignment can be refined and applied
  again; every Apply is one undo step and updates the same alignment.
- Settings window (gear at the end of the toolbar, ScanLab > Settings…), laid out as
  ShowRoom's preferences: sections on the right with a badge of what differs from the
  defaults, search over every setting, Reset section, Cancel, Apply and OK. It holds the
  proxy of new scans, the delay before the full scan comes back, the panels' text size and
  what a new fit starts with (shape, tolerance, rounding). Nothing is saved before Apply
  or OK; a dot beside a changed setting puts its default back. "Sponsored by Revopoint"
  sits in its bottom left corner, as big as the settings' text, followed by Revopoint's
  symbol in the same colour.
- Settings: the same style settings as ShowRoom, in Panels. Text size is a slider from 0.8
  to 1.4 in steps of 0.05 (1 = 15 px), in place of the four fixed sizes; Section style
  draws the cards of the panels and of the settings window Flat, Inset, Outset or Outline,
  as ShowRoom's sections. Both reach the panels opened afterwards.
- Every fit sits under its scan in the tree and reopens its panel with a double click; the
  scan's right-click menu has "Fit primitive…" too.

## ScanLab 0.1.0

New
- Import scan: meshes (STL binary and ASCII, OBJ, PLY ASCII and binary, 3MF) and point clouds
  (XYZ, ASC, PTS), with colours when the file has them. The scan is stored inside the .FCStd
  file, so the document opens without the original file.
- Import scan: the unit of the file is read when the file declares it (3MF) and otherwise
  guessed from the size; the panel shows the size in mm before importing. An extra scale and
  "Place on the origin" are there too.
- Lighter scan while the view moves: a heavy scan is replaced by a decimated proxy while the
  camera turns, pans or zooms, and drawn whole again once the view stops. Its size is set per
  scan; the delay is the ProxyDelayMs parameter (Tools > Edit parameters > Mod/ScanLab).
- Align 3-2-1: paint a flat face (primary plane), a second face or a straight edge (secondary
  axis) and a face or a point (origin) on the scan with the brush; the panel shows the fitted
  shapes, the flatness and the spread as you paint. Choose which axis each one becomes and
  whether to move the scan or only create a coordinate system.
- Auto-align (PCA): the principal axes of the scan, in one click.
- The panels open in the task panel, with OK and Cancel, as Part Design's features. Every
  scan and alignment reopens its panel with a double click in the tree.
- Italian translation.
