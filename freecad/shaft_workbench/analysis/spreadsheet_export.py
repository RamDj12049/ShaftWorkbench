# SPDX-License-Identifier: LGPL-2.1-or-later
"""Export shaft geometry, duty inputs, and strength/FEM results to a FreeCAD Spreadsheet."""


def export_to_spreadsheet(doc, data, out, info=None, ccx_res=None, name="Shaft_Analysis_Sheet"):
    """Create or update a Spreadsheet::Sheet object in `doc` with all shaft results."""
    sheet = doc.getObject(name)
    if sheet is None or sheet.TypeId != "Spreadsheet::Sheet":
        sheet = doc.addObject("Spreadsheet::Sheet", name)
    sheet.clearAll()

    row = 1

    def put(col_a, col_b="", col_c="", col_d="", col_e="", col_f=""):
        nonlocal row
        vals = (col_a, col_b, col_c, col_d, col_e, col_f)
        cols = ("A", "B", "C", "D", "E", "F")
        for c, v in zip(cols, vals):
            if v != "":
                sheet.set("%s%d" % (c, row), str(v))
        row += 1

    mat = out["material"]
    put("SHAFT ENGINEERING & STRENGTH SUMMARY")
    put("Material", mat.name, "Su (MPa)", mat.su, "Sy (MPa)", mat.sy)
    put("Shaft Mass (kg)", "%.3f" % out.get("shaft_mass_kg", 0.0),
        "Total Rotor Mass (kg)", "%.3f" % out.get("total_mass_kg", 0.0))
    if info:
        put("Rated Torque (N.m)", "%.2f" % info["t_rated_nm"],
            "Service Factor", "%.2f" % info["service_factor"],
            "Design Torque (N.m)", "%.2f" % info["t_design_nm"])
    put("")

    put("VERDICTS")
    put("Check", "Value", "Rule", "Limit", "Status")
    for v in out["verdicts"]:
        put(v["name"], "%.4f" % v["value"], v["rule"], "%.4f" % v["limit"],
            "OK" if v["ok"] else "NOT OK")
    put("")

    put("STEPS GEOMETRY")
    put("Step", "Start Dia (mm)", "End Dia (mm)", "Length (mm)", "Fillet (mm)", "Tolerance")
    d_list = data["diameters"]
    e_list = data.get("end_diameters") or d_list
    l_list = data["lengths"]
    f_list = data.get("fillets") or [0.0] * len(d_list)
    t_list = data.get("tolerances") or [""] * len(d_list)
    for i in range(len(d_list)):
        put(i + 1, d_list[i], e_list[i], l_list[i], f_list[i], t_list[i] or "-")
    put("")

    if out.get("bearing_life"):
        put("BEARING LIFE (ISO 281)")
        put("Support", "Type", "C (kN)", "Fr (N)", "P_eq (N)", "L10h (hours)")
        for b in out["bearing_life"]:
            put(b["support"], b["type"], b["c_kn"], "%.1f" % b["fr_n"],
                "%.1f" % b["p_eq_n"], "%.0f" % b["l10h"])
        put("")

    if out.get("interference_fits"):
        put("INTERFERENCE FITS (LAME)")
        put("Step", "Fit", "p_min (MPa)", "p_max (MPa)", "Hub VM (MPa)", "T_cap (N.m)")
        for f in out["interference_fits"]:
            put(f["step"], f["fit"], "%.1f" % f["p_min_mpa"], "%.1f" % f["p_max_mpa"],
                "%.1f" % f["sigma_vm_hub_mpa"], "%.1f" % f["t_cap_nm"])
        put("")

    if out.get("balancing"):
        b = out["balancing"]
        put("DYNAMIC BALANCING (ISO 1940-1)")
        put("Grade", b["grade"], "e_per (um)", "%.2f" % b["e_per_um"],
            "U_per (g.mm)", "%.1f" % b["u_per_gmm"])
        put("")

    if ccx_res:
        put("3D CALCULIX FEM VERIFICATION")
        put("Elements", "%d %s" % (ccx_res["element_count"], ccx_res["element_type"]),
            "Max VM (MPa)", "%.2f" % ccx_res["max_vm_mpa"],
            "Max Disp (mm)", "%.4f" % ccx_res["max_disp_mm"])
        put("")

    doc.recompute()
    return sheet
