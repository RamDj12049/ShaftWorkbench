# SPDX-License-Identifier: LGPL-2.1-or-later
"""Generate the minimal A0 landscape drawing templates.

Usage:  python tools/make_templates.py <A0_Landscape_ISO5457_notitleblock.svg>

The frame comes from FreeCAD's own ISO 5457 template (public domain, CC0). This
script adds a small information block: title, material, general tolerances,
units, scale (filled in automatically by TechDraw), drawing number and the
projection symbol. One template is made for each projection method.
"""
import os
import sys

BLOCK_X, BLOCK_Y, BLOCK_W, BLOCK_H = 929, 765, 250, 66
LABEL = 'style="font-size:2.5px;font-family:osifont;fill:#000000;stroke:none"'
DATA = 'style="font-size:5px;font-family:osifont;fill:#000000;stroke:none"'
THICK = 'style="fill:none;stroke:#000000;stroke-width:0.7"'
THIN = 'style="fill:none;stroke:#000000;stroke-width:0.35"'


def symbol(first_angle, cx, cy):
    """ISO 5456-2 projection symbol, centred on (cx, cy)."""
    # drawn around (1159, 771) like the ISO template, then translated
    dx, dy = cx - 1159, cy - 771
    if first_angle:
        trap = "m 1158,766 -10,2.5 v 5 l 10,2.5 z"
        circle_x, vline_x = 1165, 1165
    else:
        trap = "m 1160,766 10,2.5 v 5 l -10,2.5 z"
        circle_x, vline_x = 1153, 1153
    return f"""
    <g id="projection_symbol" transform="translate({dx},{dy})">
      <g style="fill:none;stroke:#000000;stroke-width:0.35">
        <path d="{trap}"/>
        <circle cx="{circle_x}" cy="771" r="2.5"/>
        <circle cx="{circle_x}" cy="771" r="5"/>
      </g>
      <g style="fill:none;stroke:#000000;stroke-width:0.18;stroke-dasharray:6, 0.75, 0.125, 0.75">
        <path d="m 1147,771 h 24"/>
        <path d="m {vline_x},777 v -12"/>
      </g>
    </g>"""


def block(first_angle):
    x0, y0, w, h = BLOCK_X, BLOCK_Y, BLOCK_W, BLOCK_H
    x1, y1 = x0 + w, y0 + h
    r1, r2 = y0 + 20, y0 + 40          # row dividers
    c_mat, c_tol = x0 + 90, x0 + 200   # row 2 column dividers
    c_scale, c_dn = x0 + 50, x0 + 150  # row 3 column dividers
    name = "FIRST ANGLE PROJECTION" if first_angle else "THIRD ANGLE PROJECTION"
    return f"""
  <g id="shaft_info_block">
    <rect x="{x0}" y="{y0}" width="{w}" height="{h}" {THICK}/>
    <g {THIN}>
      <path d="M {x0},{r1} H {x1}"/>
      <path d="M {x0},{r2} H {x1}"/>
      <path d="M {c_mat},{r1} V {r2}"/>
      <path d="M {c_tol},{r1} V {r2}"/>
      <path d="M {c_scale},{r2} V {y1}"/>
      <path d="M {c_dn},{r2} V {y1}"/>
    </g>
    <g id="shaft_info_labels" {LABEL}>
      <text x="{x0 + 3}" y="{y0 + 4}">TITLE</text>
      <text x="{x0 + 3}" y="{r1 + 4}">MATERIAL</text>
      <text x="{c_mat + 3}" y="{r1 + 4}">GENERAL TOLERANCES</text>
      <text x="{c_tol + 3}" y="{r1 + 4}">UNITS</text>
      <text x="{x0 + 3}" y="{r2 + 4}">SCALE</text>
      <text x="{c_scale + 3}" y="{r2 + 4}">DRAWING NUMBER</text>
      <text x="{c_dn + 50}" y="{y1 - 2}" style="font-size:2.5px;font-family:osifont;text-anchor:middle;fill:#000000;stroke:none">{name}</text>
    </g>
    <g id="shaft_info_data" {DATA}>
      <text id="title_data_field" x="{x0 + 3}" y="{y0 + 15}" freecad:editable="title" freecad:autofill="title"><tspan>SHAFT</tspan></text>
      <text id="material_data_field" x="{x0 + 3}" y="{r2 - 3}" freecad:editable="material"><tspan>-</tspan></text>
      <text id="general_tolerances_data_field" x="{c_mat + 3}" y="{r2 - 3}" freecad:editable="general_tolerances"><tspan>ISO 2768-m</tspan></text>
      <text id="units_data_field" x="{c_tol + 3}" y="{r2 - 3}"><tspan>mm</tspan></text>
      <text id="scale_data_field" x="{x0 + 25}" y="{y1 - 6}" freecad:editable="scale" freecad:autofill="scale" style="text-align:center;text-anchor:middle"><tspan>1 : 1</tspan></text>
      <text id="drawing_number_data_field" x="{c_scale + 3}" y="{y1 - 6}" freecad:editable="drawing_number"><tspan>DN</tspan></text>
    </g>{symbol(first_angle, c_dn + 50, r2 + 11)}
  </g>
"""


def main(base_path):
    base = open(base_path, encoding="utf8").read()
    head, tail = base.rsplit("</svg>", 1)
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Resources", "templates")
    os.makedirs(out_dir, exist_ok=True)
    for first_angle, fname in ((True, "Shaft_A0_Landscape_first_angle.svg"),
                               (False, "Shaft_A0_Landscape_third_angle.svg")):
        title = "Shaft drawing sheet A0 landscape (%s angle)" % ("first" if first_angle else "third")
        text = head.replace("Drawing sheet ISO 5457 - A0T", title) + block(first_angle) + "</svg>" + tail
        with open(os.path.join(out_dir, fname), "w", encoding="utf8") as f:
            f.write(text)
        print("wrote", fname, len(text))


if __name__ == "__main__":
    main(sys.argv[1])
