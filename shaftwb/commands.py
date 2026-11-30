# SPDX-License-Identifier: LGPL-2.1-or-later
"""Toolbar/menu commands of the Shaft workbench."""

import FreeCAD as App
import FreeCADGui as Gui

from shaftwb import paths
from shaftwb.shaft_object import make_shaft, is_shaft
from shaftwb.task_panel import ShaftTaskPanel


def _selected_shaft():
    for obj in Gui.Selection.getSelection():
        if is_shaft(obj):
            return obj
    return None


class NewShaftCommand:
    def GetResources(self):
        return {
            "Pixmap": paths.ICON_NEW,
            "MenuText": "New shaft",
            "ToolTip": "Create a new stepped shaft",
        }

    def IsActive(self):
        return True

    def Activated(self):
        doc = App.ActiveDocument or App.newDocument("Shaft")
        obj = make_shaft(doc)
        Gui.SendMsgToActiveView("ViewFit")
        Gui.Control.showDialog(ShaftTaskPanel(obj))


class EditShaftCommand:
    def GetResources(self):
        return {
            "Pixmap": paths.ICON_EDIT,
            "MenuText": "Edit shaft steps",
            "ToolTip": "Edit the steps of the selected shaft",
        }

    def IsActive(self):
        return _selected_shaft() is not None

    def Activated(self):
        obj = _selected_shaft()
        if obj:
            Gui.Control.showDialog(ShaftTaskPanel(obj))


_BUILDERS = []   # keeps running drawing builders alive until they finish


class MakeDrawingCommand:
    def GetResources(self):
        return {
            "Pixmap": paths.ICON_DRAWING,
            "MenuText": "Make drawing",
            "ToolTip": "Create an A0 TechDraw page with views, dimensions and notes "
                       "for the selected shaft",
        }

    def _find_shaft(self):
        shaft = _selected_shaft()
        if shaft is None and App.ActiveDocument is not None:
            shafts = [o for o in App.ActiveDocument.Objects if is_shaft(o)]
            if len(shafts) == 1:
                shaft = shafts[0]
        return shaft

    def IsActive(self):
        return self._find_shaft() is not None

    def Activated(self):
        shaft = self._find_shaft()
        if shaft is None:
            return
        from shaftwb.drawing import DrawingBuilder
        param = App.ParamGet("User parameter:BaseApp/Preferences/Mod/ShaftWorkbench")
        first_angle = param.GetString("Projection", "first") != "third"
        builder = DrawingBuilder(shaft, first_angle=first_angle)
        _BUILDERS[:] = [b for b in _BUILDERS if not b.done and not b.error] + [builder]
        builder.start()


Gui.addCommand("Shaft_New", NewShaftCommand())
Gui.addCommand("Shaft_Edit", EditShaftCommand())
Gui.addCommand("Shaft_MakeDrawing", MakeDrawingCommand())
