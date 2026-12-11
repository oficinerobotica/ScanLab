# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Translation of the text users read.

Python and QML share one context, "ScanLab", so one ``.ts`` file per
language in translations/ covers both: Python calls
``translate("ScanLab", "...")``, QML calls ``qsTranslate("ScanLab",
"...")``. Command names use their command as context, as FreeCAD expects.
The names ``translate`` and ``QT_TRANSLATE_NOOP`` are the ones Qt's
``lupdate`` looks for: keep them when calling.
"""

from __future__ import annotations


def translate(context: str, text: str) -> str:
    """``text`` in the user's language, when a translation exists."""
    try:
        import FreeCAD

        return str(FreeCAD.Qt.translate(context, text))
    except Exception:  # noqa: BLE001 - no FreeCAD (tests): untranslated
        return text


def QT_TRANSLATE_NOOP(context: str, text: str) -> str:  # noqa: N802
    """Mark ``text`` for translation in ``context`` without translating."""
    del context
    return text


def install() -> None:
    """Tell FreeCAD where ScanLab's translations are."""
    import FreeCADGui

    from scanlab import TRANSLATIONS

    FreeCADGui.addLanguagePath(str(TRANSLATIONS))
    FreeCADGui.updateLocale()
