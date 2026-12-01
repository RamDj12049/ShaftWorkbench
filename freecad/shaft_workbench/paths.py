# SPDX-License-Identifier: LGPL-2.1-or-later
import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(PACKAGE_DIR))
RESOURCES_DIR = os.path.join(PACKAGE_DIR, "resources")
ICON = os.path.join(RESOURCES_DIR, "icons", "shaft.svg")
ICON_NEW = os.path.join(RESOURCES_DIR, "icons", "shaft_new.svg")
ICON_EDIT = os.path.join(RESOURCES_DIR, "icons", "shaft_edit.svg")
ICON_DRAWING = os.path.join(RESOURCES_DIR, "icons", "shaft_drawing.svg")

TEMPLATE_DIR = os.path.join(RESOURCES_DIR, "templates")
TEMPLATE_FIRST_ANGLE = os.path.join(TEMPLATE_DIR, "Shaft_A0_Landscape_first_angle.svg")
TEMPLATE_THIRD_ANGLE = os.path.join(TEMPLATE_DIR, "Shaft_A0_Landscape_third_angle.svg")
