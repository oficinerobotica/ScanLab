# Translations

Python and QML share the context `ScanLab`; commands use their command name
and property tooltips `App::Property`, as FreeCAD expects. `ScanLab.ts` is the
template with every string, `ScanLab_<language>.ts` a translation and
`ScanLab_<language>.qm` its compiled form, the one FreeCAD loads.

After changing strings in the code, from the repository folder:

```sh
find scanlab InitGui.py -name "*.py" -o -name "*.qml" | grep -v __pycache__ > /tmp/scanlab-files.lst
lupdate @/tmp/scanlab-files.lst -ts translations/ScanLab.ts translations/ScanLab_it.ts
```

Translate the new entries (Qt Linguist opens `.ts` files), then compile:

```sh
lrelease translations/ScanLab_it.ts -qm translations/ScanLab_it.qm
```

`lupdate` and `lrelease` are Qt 6's (`lupdate6`, `pyside6-lupdate` on some
systems).
