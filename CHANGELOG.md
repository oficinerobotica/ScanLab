# Changelog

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
- Every scan and alignment reopens its panel with a double click in the tree.
- Italian translation.
