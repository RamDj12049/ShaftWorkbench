# SPDX-License-Identifier: LGPL-2.1-or-later
import FreeCADGui


class ShaftWorkbench(FreeCADGui.Workbench):
    # FreeCAD runs this file in a special way, so imports are done inside
    # the class (and inside the methods) where they are needed.
    import shaftwb.paths

    MenuText = "Shaft"
    ToolTip = "Design stepped shafts and check them for strength"
    Icon = shaftwb.paths.ICON

    def Initialize(self):
        import shaftwb.commands  # registers the commands

        commands = ["Shaft_New", "Shaft_Edit", "Shaft_MakeDrawing"]
        self.appendToolbar("Shaft", commands)
        self.appendMenu("Shaft", commands)

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(ShaftWorkbench())
