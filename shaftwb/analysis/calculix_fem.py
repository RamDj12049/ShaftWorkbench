# SPDX-License-Identifier: LGPL-2.1-or-later
"""3D Finite-Element verification of a Shaft using Gmsh + CalculiX (ccx).

This module meshes the shaft's 3D BRep shape (or builds a stepped-cylinder
STEP/BRep when called standalone), applies bearing supports, radial/axial
loads, torques, and gravity, runs CalculiX (ccx), and parses nodal
displacements and von Mises stresses from the .frd/.dat output.
"""

import math
import os
import re
import shutil
import subprocess
import tempfile
import time

import numpy as np


def find_executables():
    """Locate gmsh and ccx executables on the system."""
    gmsh = shutil.which("gmsh")
    ccx = shutil.which("ccx")

    # Check alongside FreeCAD executable (Windows / conda bundles)
    candidates = []
    try:
        import FreeCAD as App
        home = App.getHomePath()
        candidates.append(os.path.join(home, "bin"))
    except Exception:
        pass
    import sys
    candidates.append(os.path.dirname(sys.executable))
    candidates.append(r"C:\Users\e12049\AppData\Local\Programs\FreeCAD 1.1\bin")

    for d in candidates:
        if not d or not os.path.isdir(d):
            continue
        if not gmsh:
            for name in ("gmsh.exe", "gmsh"):
                p = os.path.join(d, name)
                if os.path.isfile(p):
                    gmsh = p
                    break
        if not ccx:
            for name in ("ccx.exe", "ccx"):
                p = os.path.join(d, name)
                if os.path.isfile(p):
                    ccx = p
                    break
    return gmsh, ccx


def _parse_inp_nodes_and_elems(inp_path):
    """Read node coordinates {nid: (x, y, z)} and C3D10/C3D4 elements from Gmsh .inp."""
    nodes = {}
    elem_count = 0
    elem_type = "C3D10"
    mode = None
    with open(inp_path, "r", encoding="utf8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("**"):
                continue
            if s.startswith("*"):
                low = s.lower()
                if low.startswith("*node"):
                    mode = "node"
                elif low.startswith("*element"):
                    m = re.search(r"type\s*=\s*([A-Za-z0-9_]+)", s, re.I)
                    et = m.group(1).upper() if m else ""
                    if et in ("C3D4", "C3D10", "C3D8", "C3D20", "C3D6", "C3D15"):
                        mode = "elem"
                        elem_type = et
                    else:
                        mode = None
                else:
                    mode = None
                continue
            if mode == "node":
                parts = s.split(",")
                if len(parts) >= 4:
                    nid = int(parts[0])
                    nodes[nid] = (float(parts[1]), float(parts[2]), float(parts[3]))
            elif mode == "elem":
                # C3D10 spans 2 lines in CalculiX .inp; only count lines starting a new elem
                parts = [p.strip() for p in s.split(",") if p.strip()]
                if parts and not line.startswith(" ") and len(parts) >= 2:
                    elem_count += 1
    return nodes, elem_count, elem_type


def _nearest_ring_nodes(nodes, x_target, half_width, r_min_frac=0.0):
    """Select nodes within [x_target - half_width, x_target + half_width]."""
    selected = []
    for nid, (x, y, z) in nodes.items():
        if abs(x - x_target) <= half_width:
            r = math.hypot(y, z)
            if r >= r_min_frac:
                selected.append(nid)
    if not selected:
        # Fallback: nearest axial slice
        xs = sorted(set(round(c[0], 3) for c in nodes.values()))
        best_x = min(xs, key=lambda xv: abs(xv - x_target))
        selected = [nid for nid, (x, _, _) in nodes.items() if abs(x - best_x) <= 1e-2]
    return selected


def _write_ccx_job(work_dir, mesh_inp, data, inputs, material):
    """Write shaft_fem.inp combining the Gmsh mesh with loads, BCs, and *STATIC."""
    nodes, elem_count, elem_type = _parse_inp_nodes_and_elems(mesh_inp)
    if not nodes:
        raise RuntimeError("Gmsh generated an empty mesh.")

    d_list = data["diameters"]
    l_list = data["lengths"]
    total_len = sum(l_list)
    min_d = min(d_list)
    xs_steps = [0.0]
    for lv in l_list:
        xs_steps.append(xs_steps[-1] + lv)

    def step_dia_at(x):
        for i in range(len(d_list)):
            if xs_steps[i] - 1e-6 <= x <= xs_steps[i + 1] + 1e-6:
                return d_list[i]
        return min_d

    # Copy mesh lines (*NODE and 3D solid *ELEMENT blocks only)
    solid_types = ("C3D4", "C3D10", "C3D8", "C3D20", "C3D6", "C3D15")
    mesh_lines = []
    keep = False
    with open(mesh_inp, "r", encoding="utf8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if s.startswith("*"):
                low = s.lower()
                if low.startswith("*node"):
                    keep = True
                    line = re.sub(r",?\s*nset\s*=\s*[^,\s]+", "", line, flags=re.I).rstrip() + ", NSET=NALL\n"
                    mesh_lines.append(line)
                elif low.startswith("*element"):
                    m = re.search(r"type\s*=\s*([A-Za-z0-9_]+)", s, re.I)
                    etype = m.group(1).upper() if m else ""
                    if etype in solid_types:
                        keep = True
                        line = re.sub(r",?\s*elset\s*=\s*[^,\s]+", "", line, flags=re.I).rstrip() + ", ELSET=EALL\n"
                        mesh_lines.append(line)
                    else:
                        keep = False
                else:
                    keep = False
            elif keep:
                mesh_lines.append(line)

    job_inp = os.path.join(work_dir, "shaft_fem.inp")
    lines = []
    lines.append("** ShaftWorkbench CalculiX 3D FEM Verification\n")
    lines.extend(mesh_lines)

    # Material (MPa = N/mm^2, tonne/mm^3 for consistent mm-N-s units)
    lines.append("*MATERIAL, NAME=SHAFT_MAT\n")
    lines.append("*ELASTIC\n")
    lines.append("%.1f, %.3f\n" % (material.e, material.nu))
    lines.append("*DENSITY\n")
    lines.append("%.6e\n" % (material.density * 1e-12))
    lines.append("*SOLID SECTION, ELSET=EALL, MATERIAL=SHAFT_MAT\n")

    # Boundary conditions at supports
    bcs = []
    has_axial_bc = False
    for idx, sp in enumerate(inputs.get("supports", []), start=1):
        x_sp = sp["x"]
        d_sp = step_dia_at(x_sp)
        hw = max(min(d_sp * 0.15, 12.0), 2.0)
        nids = _nearest_ring_nodes(nodes, x_sp, hw, r_min_frac=0.42 * d_sp)
        if not nids:
            nids = _nearest_ring_nodes(nodes, x_sp, hw)
        nset = "SUP_%d" % idx
        lines.append("*NSET, NSET=%s\n" % nset)
        for k in range(0, len(nids), 10):
            lines.append(", ".join(str(n) for n in nids[k:k + 10]) + "\n")
        # Radial restraint (Y=2, Z=3)
        bcs.append("%s, 2, 3, 0.0\n" % nset)
        if sp.get("axial") or sp.get("kind") == "fixed":
            bcs.append("%s, 1, 1, 0.0\n" % nset)
            has_axial_bc = True

    if not has_axial_bc:
        # Prevent rigid-body axial drift if no thrust bearing was marked
        first_sup = inputs.get("supports", [{"x": 0.0}])[0]
        nids = _nearest_ring_nodes(nodes, first_sup["x"], 3.0)
        if nids:
            lines.append("*NSET, NSET=AXIAL_REF\n%d\n" % nids[0])
            bcs.append("AXIAL_REF, 1, 1, 0.0\n")

    # Build nodal loads
    cloads = []

    def add_distributed_force(x_pos, fx, fy, fz):
        d_loc = step_dia_at(x_pos)
        hw = max(min(d_loc * 0.15, 12.0), 2.0)
        nids = _nearest_ring_nodes(nodes, x_pos, hw, r_min_frac=0.40 * d_loc)
        if not nids:
            nids = _nearest_ring_nodes(nodes, x_pos, hw)
        if not nids:
            return
        m = len(nids)
        for nid in nids:
            if abs(fx) > 1e-9:
                cloads.append("%d, 1, %.6f\n" % (nid, fx / m))
            if abs(fy) > 1e-9:
                cloads.append("%d, 2, %.6f\n" % (nid, fy / m))
            if abs(fz) > 1e-9:
                cloads.append("%d, 3, %.6f\n" % (nid, fz / m))

    for ld in inputs.get("loads", []):
        add_distributed_force(ld["x"], ld.get("fx", 0.0), ld.get("fy", 0.0), ld.get("fz", 0.0))

    # Point masses under gravity
    gravity = inputs.get("gravity", True)
    horizontal = inputs.get("orientation", "horizontal") == "horizontal"
    if gravity:
        for ms in inputs.get("masses", []):
            w_n = ms["m"] * 9.80665
            if horizontal:
                add_distributed_force(ms["x"], 0.0, -w_n, 0.0)
            else:
                add_distributed_force(ms["x"], w_n, 0.0, 0.0)

    # Applied torques: distribute tangential force F_theta = T / (sum r_i) on outer ring
    for tq in inputs.get("torques", []):
        t_val = tq["torque"]
        if abs(t_val) < 1e-9:
            continue
        x_tq = tq["x"]
        d_loc = step_dia_at(x_tq)
        hw = max(min(d_loc * 0.15, 12.0), 2.0)
        nids = _nearest_ring_nodes(nodes, x_tq, hw, r_min_frac=0.42 * d_loc)
        if not nids:
            nids = _nearest_ring_nodes(nodes, x_tq, hw)
        r_sum = sum(math.hypot(nodes[nid][1], nodes[nid][2]) for nid in nids)
        if r_sum > 1e-6:
            # Torque about +X: t_x = y*Fz - z*Fy. With F_tangential = (0, -z/r, y/r)*f_t,
            # y*(y/r*f_t) - z*(-z/r*f_t) = r*f_t. Choose f_t = t_val / r_sum.
            ft_per_mm = t_val / r_sum
            for nid in nids:
                _, y, z = nodes[nid]
                r = math.hypot(y, z)
                if r > 1e-6:
                    fy = -ft_per_mm * (z / r)
                    fz = ft_per_mm * (y / r)
                    cloads.append("%d, 2, %.6f\n" % (nid, fy))
                    cloads.append("%d, 3, %.6f\n" % (nid, fz))

    # Step definition
    lines.append("*STEP\n")
    lines.append("*STATIC\n")
    lines.append("*BOUNDARY\n")
    lines.extend(bcs)
    if cloads:
        lines.append("*CLOAD\n")
        lines.extend(cloads)
    if gravity:
        lines.append("*DLOAD\n")
        if horizontal:
            lines.append("EALL, GRAV, 9806.65, 0.0, -1.0, 0.0\n")
        else:
            lines.append("EALL, GRAV, 9806.65, 1.0, 0.0, 0.0\n")
    lines.append("*NODE FILE\n")
    lines.append("U\n")
    lines.append("*EL FILE\n")
    lines.append("S\n")
    lines.append("*END STEP\n")

    with open(job_inp, "w", encoding="utf8") as f:
        f.writelines(lines)

    return job_inp, nodes, elem_count, elem_type


def _parse_frd(frd_path, nodes):
    """Parse nodal displacements (U) and extrapolated nodal stresses (S) from CalculiX .frd."""
    disp = {}
    stress_vm = {}
    if not os.path.isfile(frd_path):
        return disp, stress_vm

    block = None
    with open(frd_path, "r", encoding="utf8", errors="replace") as f:
        for line in f:
            if line.startswith(" -4"):
                if "DISP" in line:
                    block = "DISP"
                elif "STRESS" in line:
                    block = "STRESS"
                else:
                    block = None
            elif line.startswith(" -3"):
                block = None
            elif line.startswith(" -1") and block in ("DISP", "STRESS"):
                # Fixed-width CalculiX ASCII .frd format:
                # " -1" (3) + node_id (10) + 6*12-char floats
                try:
                    nid = int(line[3:13])
                    vals = []
                    pos = 13
                    while pos + 12 <= len(line):
                        vals.append(float(line[pos:pos + 12]))
                        pos += 12
                except ValueError:
                    continue
                if block == "DISP" and len(vals) >= 3:
                    ux, uy, uz = vals[0], vals[1], vals[2]
                    disp[nid] = math.sqrt(ux * ux + uy * uy + uz * uz)
                elif block == "STRESS" and len(vals) >= 6:
                    sxx, syy, szz, sxy, syz, szx = vals[:6]
                    vm = math.sqrt(0.5 * (
                        (sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2
                        + 6.0 * (sxy ** 2 + syz ** 2 + szx ** 2)
                    ))
                    stress_vm[nid] = vm
    return disp, stress_vm


def _export_shaft_brep(shaft_obj, data, brep_path):
    """Export FreeCAD Shaft shape to BRep, or build a clean stepped solid if headless."""
    if shaft_obj is not None and hasattr(shaft_obj, "Shape") and not shaft_obj.Shape.isNull():
        shaft_obj.Shape.exportBrep(brep_path)
        return
    import FreeCAD as App
    import Part
    from shaftwb.shaft_object import _profile_wire
    steps = list(zip(data["diameters"], data["lengths"], data.get("fillets", [0.0] * len(data["diameters"]))))
    wire, _ = _profile_wire(steps)
    solid = Part.Face(wire).revolve(App.Vector(0, 0, 0), App.Vector(1, 0, 0), 360)
    solid.exportBrep(brep_path)


def _run_gmsh_and_ccx(work_dir, brep_path, data, inputs, material, mesh_size, order, timeout):
    """Mesh brep_path with Gmsh at the given element order (2=C3D10, 1=C3D4) and run ccx."""
    gmsh, ccx = find_executables()
    geo_path = os.path.join(work_dir, "mesh_%d.geo" % order)
    mesh_inp = os.path.join(work_dir, "mesh_%d.inp" % order)
    with open(geo_path, "w", encoding="utf8") as f:
        f.write('Merge "%s";\n' % brep_path.replace("\\", "/"))
        f.write("Mesh.CharacteristicLengthMin = %.3f;\n" % (mesh_size * 0.35))
        f.write("Mesh.CharacteristicLengthMax = %.3f;\n" % mesh_size)
        f.write("Mesh.ElementOrder = %d;\n" % order)
        if order == 2:
            f.write("Mesh.SecondOrderLinear = 1;\n")
        f.write("Mesh.Optimize = 1;\n")
        f.write("Mesh.SaveAll = 0;\n")

    subprocess.run(
        [gmsh, geo_path, "-3", "-format", "inp", "-o", mesh_inp],
        cwd=work_dir, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=timeout,
    )

    job_inp, nodes, elem_count, elem_type = _write_ccx_job(
        work_dir, mesh_inp, data, inputs, material)

    proc = subprocess.run(
        [ccx, "shaft_fem"],
        cwd=work_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=timeout, text=True, errors="replace",
    )
    frd_path = os.path.join(work_dir, "shaft_fem.frd")
    disp, stress_vm = _parse_frd(frd_path, nodes)
    return proc, nodes, elem_count, elem_type, disp, stress_vm


def run_calculix(data, inputs, material, shaft_obj=None, mesh_size=None, timeout=120):
    """Run 3D FEM verification with Gmsh + CalculiX (ccx).

    Tries 2nd-order C3D10 first; if CalculiX reports a nonpositive Jacobian on
    tight fillets/slivers, automatically falls back to 1st-order C3D4.
    """
    gmsh, ccx = find_executables()
    if not gmsh or not ccx:
        missing = []
        if not gmsh:
            missing.append("gmsh")
        if not ccx:
            missing.append("ccx (CalculiX)")
        raise RuntimeError("Required FEM tool(s) not found: %s" % ", ".join(missing))

    if not inputs.get("supports"):
        raise ValueError("At least one support is required for 3D CalculiX FEM.")

    t0 = time.time()
    min_d = min(data["diameters"])
    total_len = sum(data["lengths"])
    if mesh_size is None:
        # Target ~1500-4000 elements so ccx finishes in a few seconds
        mesh_size = max(min(min_d / 3.5, total_len / 28.0), 4.0)

    work_dir = tempfile.mkdtemp(prefix="shaft_ccx_")
    try:
        brep_path = os.path.join(work_dir, "shaft.brep")
        _export_shaft_brep(shaft_obj, data, brep_path)

        proc, nodes, elem_count, elem_type, disp, stress_vm = _run_gmsh_and_ccx(
            work_dir, brep_path, data, inputs, material, mesh_size, order=2, timeout=timeout)
        if (not disp or not stress_vm) and "nonpositive jacobian" in proc.stdout.lower():
            # Clean old .frd before retrying with linear C3D4
            frd_old = os.path.join(work_dir, "shaft_fem.frd")
            if os.path.isfile(frd_old):
                os.remove(frd_old)
            proc, nodes, elem_count, elem_type, disp, stress_vm = _run_gmsh_and_ccx(
                work_dir, brep_path, data, inputs, material, mesh_size, order=1, timeout=timeout)

        if not disp or not stress_vm:
            raise RuntimeError("CalculiX did not produce nodal results.\n%s" % proc.stdout[-600:])

        max_vm_nid = max(stress_vm, key=lambda k: stress_vm[k])
        max_disp_nid = max(disp, key=lambda k: disp[k])

        # Build axial envelope (max von Mises and max displacement per x-bin) for plotting
        bins = np.linspace(0.0, total_len, 60)
        bin_x, bin_vm, bin_disp = [], [], []
        for x0, x1 in zip(bins[:-1], bins[1:]):
            vms = [stress_vm[nid] for nid, (x, _, _) in nodes.items()
                   if x0 - 1e-6 <= x <= x1 + 1e-6 and nid in stress_vm]
            ds = [disp[nid] for nid, (x, _, _) in nodes.items()
                  if x0 - 1e-6 <= x <= x1 + 1e-6 and nid in disp]
            if vms:
                bin_x.append(0.5 * (x0 + x1))
                bin_vm.append(max(vms))
                bin_disp.append(max(ds) if ds else 0.0)

        # Build compact node arrays for mesh visualization in the PDF report.
        # Subsample to at most 8000 nodes so the PNG stays reasonable.
        all_nids = list(nodes.keys())
        step = max(1, len(all_nids) // 8000)
        sub_nids = all_nids[::step]
        node_x = np.array([nodes[n][0] for n in sub_nids], dtype=float)
        node_y = np.array([nodes[n][1] for n in sub_nids], dtype=float)
        node_z = np.array([nodes[n][2] for n in sub_nids], dtype=float)
        node_vm = np.array([stress_vm.get(n, 0.0) for n in sub_nids], dtype=float)
        node_disp = np.array([disp.get(n, 0.0) for n in sub_nids], dtype=float)

        elapsed = time.time() - t0
        return {
            "solver": "CalculiX (ccx)",
            "mesh_tool": "Gmsh",
            "element_type": elem_type,
            "node_count": len(nodes),
            "element_count": elem_count,
            "mesh_size_mm": round(mesh_size, 2),
            "elapsed_s": round(elapsed, 2),
            "max_vm_mpa": float(stress_vm[max_vm_nid]),
            "max_vm_xyz": nodes[max_vm_nid],
            "max_disp_mm": float(disp[max_disp_nid]),
            "max_disp_xyz": nodes[max_disp_nid],
            "profile_x": bin_x,
            "profile_vm": bin_vm,
            "profile_disp": bin_disp,
            "converged": proc.returncode == 0,
            # Arrays for mesh visualization (subsampled)
            "mesh_x": node_x,
            "mesh_y": node_y,
            "mesh_z": node_z,
            "mesh_vm": node_vm,
            "mesh_disp": node_disp,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
