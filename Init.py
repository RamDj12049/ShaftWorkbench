# SPDX-License-Identifier: LGPL-2.1-or-later
# Runs every time FreeCAD starts (with or without the GUI).
# Loading the shaft module here lets FreeCAD bring Shaft objects back to life
# when a document is opened, whichever workbench happens to be active.
try:
    import shaftwb.shaft_object  # noqa: F401
except Exception as err:  # never stop FreeCAD from starting
    import FreeCAD
    FreeCAD.Console.PrintWarning("Shaft workbench: could not load shaft module: %s\n" % err)
