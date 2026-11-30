# SPDX-License-Identifier: LGPL-2.1-or-later
"""Visual plots and shaft schematic generator for the PDF engineering report.

Uses matplotlib (Agg backend) when available (e.g. inside FreeCAD) to render
high-DPI PNGs, and provides a pure-Python SVG fallback for headless/minimal
environments.
"""

import base64
import io
import math


def _has_matplotlib():
    try:
        import matplotlib  # noqa: F401
        return True
    except ImportError:
        return False


def _svg_data_uri(svg_text):
    b64 = base64.b64encode(svg_text.encode("utf8")).decode("ascii")
    return "data:image/svg+xml;base64," + b64


def _png_data_uri(png_bytes):
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return "data:image/png;base64," + b64


def render_shaft_schematic(data, inputs, info=None):
    """Return a data-URI (PNG via matplotlib, or SVG fallback) of the shaft drawing
    with dimensions, features (fillets, keyways, threads, holes), supports, and loads."""
    if _has_matplotlib():
        return _schematic_matplotlib(data, inputs, info)
    return _schematic_svg(data, inputs, info)


def render_engineering_diagrams(out, ccx_res=None):
    """Return a data-URI of the 4-panel engineering diagram:
    1) Shear Force, 2) Bending Moment, 3) Deflection, 4) von Mises Stress (1D + 3D FEM)."""
    if _has_matplotlib():
        return _diagrams_matplotlib(out, ccx_res)
    return _diagrams_svg(out, ccx_res)


def _schematic_matplotlib(data, inputs, info=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches

    d_list = data["diameters"]
    l_list = data["lengths"]
    total = sum(l_list)
    max_d = max(d_list)
    names = data.get("names") or [""] * len(d_list)
    threads = data.get("threads") or {}
    keyways = data.get("keyways") or []
    holes = data.get("holes") or []
    end_dias = data.get("end_diameters") or d_list  # for taper support

    fig, ax = plt.subplots(figsize=(8.8, 3.0), dpi=160)
    ax.set_facecolor("#fbfcfe")

    xs = [0.0]
    for lv in l_list:
        xs.append(xs[-1] + lv)

    # Draw shaft steps
    for i, (d, lv) in enumerate(zip(d_list, l_list)):
        x0 = xs[i]
        d2 = end_dias[i] if i < len(end_dias) else d
        if abs(d2 - d) < 1e-9:
            # Cylindrical step — use Rectangle
            patch = patches.Rectangle(
                (x0, -d / 2.0), lv, d,
                linewidth=1.2, edgecolor="#1e3a5f", facecolor="#dbe6f2", zorder=2
            )
        else:
            # Tapered step — use Polygon (trapezoid)
            verts = [
                (x0,        -d / 2.0),
                (x0 + lv,   -d2 / 2.0),
                (x0 + lv,    d2 / 2.0),
                (x0,         d / 2.0),
            ]
            patch = patches.Polygon(
                verts, closed=True,
                linewidth=1.2, edgecolor="#1e3a5f", facecolor="#dbe6f2", zorder=2
            )
        ax.add_patch(patch)
        # Thread hatching
        if (i + 1) in threads:
            if abs(d2 - d) < 1e-9:
                hatch = patches.Rectangle(
                    (x0, -d / 2.0), lv, d,
                    linewidth=0.8, edgecolor="#2c5282", facecolor="none", hatch="///", zorder=3
                )
            else:
                verts_h = [
                    (x0,        -d / 2.0),
                    (x0 + lv,   -d2 / 2.0),
                    (x0 + lv,    d2 / 2.0),
                    (x0,         d / 2.0),
                ]
                hatch = patches.Polygon(
                    verts_h, closed=True,
                    linewidth=0.8, edgecolor="#2c5282", facecolor="none", hatch="///", zorder=3
                )
            ax.add_patch(hatch)
        # Step label inside
        lbl = "S%d\nØ%g" % (i + 1, d)
        if abs(d2 - d) >= 0.5:
            lbl = "S%d\nØ%g→%g" % (i + 1, d, d2)
        if names[i]:
            lbl = "%s\nØ%g" % (names[i][:10], d) if abs(d2 - d) < 0.5 else "%s\nØ%g→%g" % (names[i][:10], d, d2)
        if lv / total > 0.055:
            ax.text(x0 + lv / 2.0, 0.0, lbl, ha="center", va="center",
                    fontsize=7, color="#0f2942", fontweight="bold", zorder=5)
        # Length dimension below
        y_dim = -max_d * 0.72
        ax.annotate("", xy=(x0, y_dim), xytext=(x0 + lv, y_dim),
                    arrowprops=dict(arrowstyle="<->", color="#4a5568", lw=0.8))
        ax.text(x0 + lv / 2.0, y_dim - max_d * 0.08, "%g" % lv,
                ha="center", va="top", fontsize=6.5, color="#2d3748")

    # Overall length dimension
    y_tot = -max_d * 1.02
    ax.annotate("", xy=(0, y_tot), xytext=(total, y_tot),
                arrowprops=dict(arrowstyle="<->", color="#1a202c", lw=1.0))
    ax.text(total / 2.0, y_tot - max_d * 0.08, "Total Length = %g mm" % total,
            ha="center", va="top", fontsize=7.5, fontweight="bold", color="#1a202c")

    # Keyways
    for kw in keyways:
        i = kw["step"] - 1
        if 0 <= i < len(d_list):
            x0 = xs[i] + kw["start"]
            kw_rect = patches.Rectangle(
                (x0, d_list[i] / 2.0 - kw["depth"]), kw["length"], kw["depth"],
                linewidth=0.9, edgecolor="#1a202c", facecolor="#4a5568", zorder=4
            )
            ax.add_patch(kw_rect)

    # Axial holes
    for h in sorted(holes, key=lambda q: -q["diameter"]):
        hd = h.get("drill", h["diameter"])
        depth = min(h["depth"], total)
        x0 = 0.0 if h["end"] == 0 else total - depth
        h_rect = patches.Rectangle(
            (x0, -hd / 2.0), depth, hd,
            linewidth=0.8, edgecolor="#718096", facecolor="#ffffff", linestyle="--", zorder=3
        )
        ax.add_patch(h_rect)

    # Transverse cross-holes
    for xh in data.get("cross_holes") or []:
        i = xh["step"] - 1
        if 0 <= i < len(d_list):
            xc = xs[i] + xh["offset"]
            circ = patches.Circle((xc, 0.0), xh["dia"] / 2.0,
                                  linewidth=0.9, edgecolor="#1a202c", facecolor="#ffffff",
                                  linestyle="--", zorder=5)
            ax.add_patch(circ)

    # Centerline
    ax.axhline(0.0, color="#c53030", linestyle="-.", linewidth=0.9, zorder=4)

    # Supports (green triangles / fixed)
    for idx, sp in enumerate(inputs.get("supports", []), start=1):
        sx = sp["x"]
        # find local diameter
        sd = next((d_list[k] for k in range(len(d_list)) if xs[k] - 1e-6 <= sx <= xs[k + 1] + 1e-6), max_d)
        y_top = -sd / 2.0
        tri_h = max_d * 0.22
        tri_w = total * 0.022
        tri = patches.Polygon(
            [(sx, y_top), (sx - tri_w, y_top - tri_h), (sx + tri_w, y_top - tri_h)],
            closed=True, facecolor="#2f855a", edgecolor="#1c4532", zorder=6
        )
        ax.add_patch(tri)
        tag = "B%d (Thrust)" % idx if sp.get("axial") else "B%d" % idx
        if sp.get("kind") == "fixed":
            tag = "F%d (Fixed)" % idx
        ax.text(sx, y_top - tri_h - max_d * 0.06, tag, ha="center", va="top",
                fontsize=6.5, color="#22543d", fontweight="bold", zorder=6)

    # Loads (red arrows)
    for ld in inputs.get("loads", []):
        lx = ld["x"]
        f_mag = math.hypot(ld.get("fy", 0.0), ld.get("fz", 0.0))
        if f_mag <= 0:
            continue
        ld_d = next((d_list[k] for k in range(len(d_list)) if xs[k] - 1e-6 <= lx <= xs[k + 1] + 1e-6), max_d)
        y_tip = ld_d / 2.0
        y_tail = max_d * 0.92
        ax.annotate("", xy=(lx, y_tip), xytext=(lx, y_tail),
                    arrowprops=dict(arrowstyle="->,head_width=0.35,head_length=0.4", color="#c53030", lw=1.8),
                    zorder=7)
        ax.text(lx, y_tail + max_d * 0.05, "%.2f kN" % (f_mag / 1000.0),
                ha="center", va="bottom", fontsize=7, color="#9b2c2c", fontweight="bold", zorder=7)

    # Torques (blue markers)
    for tq in inputs.get("torques", []):
        tx = tq["x"]
        t_nm = tq["torque"] / 1000.0
        if abs(t_nm) < 1e-3:
            continue
        ax.plot(tx, 0.0, marker="o", markersize=5, color="#2b6cb0", zorder=7)
        ax.text(tx, max_d * 0.58, "%+.0f N·m" % t_nm, ha="center", va="bottom",
                fontsize=6.5, color="#2c5282", bbox=dict(boxstyle="round,pad=0.15", fc="#ebf8ff", ec="#90cdf4", lw=0.6),
                zorder=7)

    ax.set_xlim(-total * 0.06, total * 1.06)
    ax.set_ylim(-max_d * 1.28, max_d * 1.25)
    ax.set_xlabel("Axial Position x (mm)", fontsize=8, color="#4a5568")
    ax.set_yticks([])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="x", labelsize=7.5, colors="#4a5568")
    ax.set_title("Shaft Geometry, Supports (Green), Radial Loads (Red) & Torques (Blue)",
                 fontsize=9.5, fontweight="bold", color="#1a365d", pad=8)

    plt.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=160)
    plt.close(fig)
    return _png_data_uri(buf.getvalue())


def _diagrams_matplotlib(out, ccx_res=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    res = out["res"]
    mat = out["material"]
    x = res.x
    shear_kn = res.shear / 1000.0
    mom_knm = res.moment / 1e6
    defl_mm = res.defl
    vm_mpa = [st["sigma_vm"] for st in out["stations"]]

    fig, axes = plt.subplots(2, 2, figsize=(8.8, 4.9), dpi=160, sharex=True)
    ax1, ax2, ax3, ax4 = axes.flat

    # 1. Shear Force
    ax1.plot(x, shear_kn, color="#2b6cb0", lw=1.6)
    ax1.fill_between(x, 0, shear_kn, color="#bee3f8", alpha=0.45)
    ax1.set_title("Shear Force Diagram", fontsize=9, fontweight="bold", color="#1a365d")
    ax1.set_ylabel("Shear Force (kN)", fontsize=8)
    ax1.grid(True, linestyle=":", alpha=0.6)

    # 2. Bending Moment
    ax2.plot(x, mom_knm, color="#c05621", lw=1.6)
    ax2.fill_between(x, 0, mom_knm, color="#feebc8", alpha=0.5)
    ax2.set_title("Bending Moment Diagram", fontsize=9, fontweight="bold", color="#1a365d")
    ax2.set_ylabel("Bending Moment (kN·m)", fontsize=8)
    ax2.grid(True, linestyle=":", alpha=0.6)

    # 3. Deflection
    ax3.plot(x, defl_mm, color="#2f855a", lw=1.6, label="1D Beam Deflection")
    ax3.fill_between(x, 0, defl_mm, color="#c6f6d5", alpha=0.45)
    for sp in out["deflection"]["supports"]:
        ax3.axvline(sp["x"], color="#276749", linestyle="--", lw=0.9, alpha=0.7)
    ax3.set_title("Lateral Deflection Profile", fontsize=9, fontweight="bold", color="#1a365d")
    ax3.set_xlabel("Axial Position x (mm)", fontsize=8)
    ax3.set_ylabel("Deflection (mm)", fontsize=8)
    ax3.grid(True, linestyle=":", alpha=0.6)

    # 4. von Mises Stress (1D + optional 3D CalculiX)
    ax4.plot(x, vm_mpa, color="#9b2c2c", lw=1.6, label="1D Beam FEM (nominal)")
    ax4.axhline(mat.sy, color="#e53e3e", linestyle="--", lw=1.1, label="Yield Sy (%g MPa)" % mat.sy)
    if ccx_res and ccx_res.get("profile_x"):
        ax4.plot(ccx_res["profile_x"], ccx_res["profile_vm"],
                 color="#6b46c1", lw=1.5, linestyle="-", marker=".", markersize=4,
                 label="3D CalculiX FEM (peak)")
    ax4.set_title("von Mises Stress vs. Yield Limit", fontsize=9, fontweight="bold", color="#1a365d")
    ax4.set_xlabel("Axial Position x (mm)", fontsize=8)
    ax4.set_ylabel("Stress (MPa)", fontsize=8)
    ax4.legend(fontsize=7, loc="best")
    ax4.grid(True, linestyle=":", alpha=0.6)

    for ax in axes.flat:
        ax.tick_params(labelsize=7.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    plt.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=160)
    plt.close(fig)
    return _png_data_uri(buf.getvalue())


def _schematic_svg(data, inputs, info=None):
    """Pure-Python SVG fallback when matplotlib is unavailable."""
    d_list = data["diameters"]
    l_list = data["lengths"]
    total = sum(l_list) or 1.0
    max_d = max(d_list) or 1.0
    w, h = 760, 220
    margin_x, cy = 40.0, 110.0
    sx = (w - 2 * margin_x) / total
    sy = 90.0 / max_d
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (w, h, w, h),
        '<rect width="100%" height="100%" fill="#fbfcfe" stroke="#cbd5e0"/>',
    ]
    x = margin_x
    for i, (d, lv) in enumerate(zip(d_list, l_list), start=1):
        rw = lv * sx
        rh = d * sy
        parts.append(
            '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#dbe6f2" stroke="#1e3a5f" stroke-width="1.2"/>'
            % (x, cy - rh / 2.0, rw, rh)
        )
        parts.append(
            '<text x="%.1f" y="%.1f" font-size="9" text-anchor="middle" fill="#0f2942">S%d Ø%g</text>'
            % (x + rw / 2.0, cy + 3, i, d)
        )
        x += rw
    parts.append('<line x1="20" y1="%.1f" x2="%d" y2="%.1f" stroke="#c53030" stroke-dasharray="6,3"/>' % (cy, w - 20, cy))
    parts.append("</svg>")
    return _svg_data_uri("".join(parts))


def _diagrams_svg(out, ccx_res=None):
    """Minimal pure-Python SVG fallback for headless environments without matplotlib."""
    w, h = 760, 180
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">'
        '<rect width="100%%" height="100%%" fill="#f7fafc" stroke="#cbd5e0"/>'
        '<text x="380" y="90" font-size="13" text-anchor="middle" fill="#4a5568">'
        'Engineering diagrams rendered with matplotlib inside FreeCAD</text></svg>' % (w, h)
    )
    return _svg_data_uri(svg)


def render_ccx_mesh_plot(ccx_res, data):
    """Return a data-URI (PNG) showing the CalculiX mesh nodes colored by von Mises stress.

    Three panels:
      Left  : Side view  (X vs radius = sqrt(Y²+Z²)), nodes colored by VM stress.
      Centre: End view   (Y vs Z), nodes colored by VM stress.
      Right  : Displacement side view (X vs radius), nodes colored by displacement magnitude.

    Falls back to a plain SVG if matplotlib is unavailable or the mesh arrays are missing.
    """
    if not _has_matplotlib():
        return _svg_data_uri(
            '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="200">'
            '<rect width="100%" height="100%" fill="#f7fafc" stroke="#cbd5e0"/>'
            '<text x="380" y="105" font-size="13" text-anchor="middle" fill="#4a5568">'
            'Mesh plot requires matplotlib.</text></svg>'
        )
    if ccx_res is None or "mesh_x" not in ccx_res:
        return _svg_data_uri(
            '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="200">'
            '<rect width="100%" height="100%" fill="#f7fafc" stroke="#cbd5e0"/>'
            '<text x="380" y="105" font-size="13" text-anchor="middle" fill="#4a5568">'
            '3D FEM mesh not available.</text></svg>'
        )

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.cm as cm
    import matplotlib.colors as mcolors
    import numpy as np

    mx = ccx_res["mesh_x"]
    my = ccx_res["mesh_y"]
    mz = ccx_res["mesh_z"]
    mvm = ccx_res["mesh_vm"]
    mdisp = ccx_res["mesh_disp"]
    mr = np.sqrt(my ** 2 + mz ** 2)   # radial distance from axis

    total_len = sum(data["lengths"])
    max_d = max(data["diameters"])

    # Subsample further for faster scatter (cap at 5000 points per panel)
    n = len(mx)
    cap = 5000
    if n > cap:
        idx = np.random.default_rng(42).choice(n, cap, replace=False)
        mx2, my2, mz2, mr2, mvm2, mdisp2 = mx[idx], my[idx], mz[idx], mr[idx], mvm[idx], mdisp[idx]
    else:
        mx2, my2, mz2, mr2, mvm2, mdisp2 = mx, my, mz, mr, mvm, mdisp

    fig, axes = plt.subplots(1, 3, figsize=(11.0, 3.2), dpi=140)
    fig.patch.set_facecolor("#f7fafc")

    cmap_stress = cm.get_cmap("jet")
    cmap_disp = cm.get_cmap("plasma")

    # --- Panel 1: Side view, VM stress ---
    ax1 = axes[0]
    ax1.set_facecolor("#edf2f7")
    vm_min, vm_max = float(mvm2.min()), float(mvm2.max())
    if vm_max <= vm_min:
        vm_max = vm_min + 1.0
    norm_vm = mcolors.Normalize(vmin=vm_min, vmax=vm_max)
    sc1 = ax1.scatter(mx2, mr2, c=mvm2, cmap=cmap_stress, norm=norm_vm,
                      s=1.4, linewidths=0, alpha=0.75, zorder=2)
    # Mirror lower half
    ax1.scatter(mx2, -mr2, c=mvm2, cmap=cmap_stress, norm=norm_vm,
                s=1.4, linewidths=0, alpha=0.75, zorder=2)
    ax1.axhline(0, color="#c53030", lw=0.6, ls="-.", zorder=3)
    ax1.set_xlim(-total_len * 0.04, total_len * 1.04)
    ax1.set_ylim(-max_d * 0.68, max_d * 0.68)
    ax1.set_xlabel("x (mm)", fontsize=7.5, color="#4a5568")
    ax1.set_ylabel("r (mm)", fontsize=7.5, color="#4a5568")
    ax1.set_title("Side View — VM Stress", fontsize=8.5, fontweight="bold", color="#1e3a5f")
    ax1.tick_params(labelsize=6.5)
    cb1 = fig.colorbar(sc1, ax=ax1, fraction=0.045, pad=0.04)
    cb1.set_label("MPa", fontsize=6.5)
    cb1.ax.tick_params(labelsize=6)
    # Mark peak stress location
    peak_xyz = ccx_res.get("max_vm_xyz")
    if peak_xyz is not None:
        px, py, pz = peak_xyz
        pr = math.sqrt(py ** 2 + pz ** 2)
        ax1.plot(px, pr, "w*", markersize=7, zorder=5, label="Peak %.0f MPa" % ccx_res["max_vm_mpa"])
        ax1.plot(px, -pr, "w*", markersize=7, zorder=5)
        ax1.legend(fontsize=6, loc="upper right", framealpha=0.7)

    # --- Panel 2: End view (Y vs Z), VM stress ---
    ax2 = axes[1]
    ax2.set_facecolor("#edf2f7")
    sc2 = ax2.scatter(my2, mz2, c=mvm2, cmap=cmap_stress, norm=norm_vm,
                      s=1.4, linewidths=0, alpha=0.75, zorder=2)
    ax2.axhline(0, color="#c53030", lw=0.5, ls="-.", zorder=3)
    ax2.axvline(0, color="#c53030", lw=0.5, ls="-.", zorder=3)
    ax2.set_aspect("equal", adjustable="datalim")
    ax2.set_xlabel("y (mm)", fontsize=7.5, color="#4a5568")
    ax2.set_ylabel("z (mm)", fontsize=7.5, color="#4a5568")
    ax2.set_title("End View — VM Stress", fontsize=8.5, fontweight="bold", color="#1e3a5f")
    ax2.tick_params(labelsize=6.5)
    fig.colorbar(sc2, ax=ax2, fraction=0.045, pad=0.04).ax.tick_params(labelsize=6)

    # --- Panel 3: Side view, Displacement ---
    ax3 = axes[2]
    ax3.set_facecolor("#edf2f7")
    d_min, d_max = float(mdisp2.min()), float(mdisp2.max())
    if d_max <= d_min:
        d_max = d_min + 1e-6
    norm_d = mcolors.Normalize(vmin=d_min, vmax=d_max)
    sc3 = ax3.scatter(mx2, mr2, c=mdisp2, cmap=cmap_disp, norm=norm_d,
                      s=1.4, linewidths=0, alpha=0.75, zorder=2)
    ax3.scatter(mx2, -mr2, c=mdisp2, cmap=cmap_disp, norm=norm_d,
                s=1.4, linewidths=0, alpha=0.75, zorder=2)
    ax3.axhline(0, color="#c53030", lw=0.6, ls="-.", zorder=3)
    ax3.set_xlim(-total_len * 0.04, total_len * 1.04)
    ax3.set_ylim(-max_d * 0.68, max_d * 0.68)
    ax3.set_xlabel("x (mm)", fontsize=7.5, color="#4a5568")
    ax3.set_ylabel("r (mm)", fontsize=7.5, color="#4a5568")
    ax3.set_title("Side View — Displacement", fontsize=8.5, fontweight="bold", color="#1e3a5f")
    ax3.tick_params(labelsize=6.5)
    cb3 = fig.colorbar(sc3, ax=ax3, fraction=0.045, pad=0.04)
    cb3.set_label("mm", fontsize=6.5)
    cb3.ax.tick_params(labelsize=6)
    # Mark peak disp location
    dmax_xyz = ccx_res.get("max_disp_xyz")
    if dmax_xyz is not None:
        dx, dy, dz = dmax_xyz
        dr = math.sqrt(dy ** 2 + dz ** 2)
        ax3.plot(dx, dr, "w*", markersize=7, zorder=5,
                 label="Peak %.3f mm" % ccx_res["max_disp_mm"])
        ax3.plot(dx, -dr, "w*", markersize=7, zorder=5)
        ax3.legend(fontsize=6, loc="upper right", framealpha=0.7)

    fig.suptitle("CalculiX 3D FEM — %s mesh  |  %d nodes  |  %d elements  |  mesh size %.1f mm" % (
        ccx_res.get("element_type", ""), ccx_res.get("node_count", 0),
        ccx_res.get("element_count", 0), ccx_res.get("mesh_size_mm", 0)),
        fontsize=8, color="#1e3a5f", y=1.01)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return _png_data_uri(buf.read())
