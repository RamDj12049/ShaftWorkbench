# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI entry point for Shaft Workbench."""

import os
import FreeCADGui

from . import paths

FreeCADGui.addIconPath(os.path.join(paths.RESOURCES_DIR, "icons"))


class ShaftWorkbench(FreeCADGui.Workbench):
    MenuText = "Shaft"
    ToolTip = "Design stepped shafts and check them for strength"
    Icon = paths.ICON

    def Initialize(self):
        from . import commands  # noqa: F401  (registers the commands)

        commands_list = ["Shaft_New", "Shaft_Edit", "Shaft_MakeDrawing"]
        self.appendToolbar("Shaft", commands_list)
        self.appendMenu("Shaft", commands_list)

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(ShaftWorkbench())
