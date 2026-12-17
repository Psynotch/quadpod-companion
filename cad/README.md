# 3D Printable CAD Files — 8-DOF QuadPod

Two parametric, support-free OpenSCAD models are included depending on your servo size:

## 1. MG996R + ESP32 Edition (Recommended for your hardware)
Use **[quadpod_8dof_mg996r.scad](quadpod_8dof_mg996r.scad)** (`40.7 × 19.8 mm` standard servos, 20 mm round metal horns, ESP32 DevKit + 2S LiPo/UBEC mounts):
1. `"chassis"` × 1 *(180 × 180 mm deck with 45° MG996R hip pockets & ESP32 mount)*
2. `"coxa"` × 4 *(hip horn to knee MG996R bracket)*
3. `"tibia"` × 4 *(85 mm sturdy spider leg)*
4. `"cam_mount"` × 1 *(optional 15° nose camera bracket)*

**Print Settings (MG996R):** PETG or PLA+, `0.2 mm` layer height, **4 walls/perimeters**, **30–40% gyroid infill** (MG996Rs have high torque—make legs stiff!).

---

## 2. SG90 + Raspberry Pi Edition
Use **[quadpod_8dof.scad](quadpod_8dof.scad)** (`22.5 × 12.2 mm` micro servos, 112×112 mm deck, `44 mm` short legs):
1. `"chassis"` × 1 | `"coxa"` × 4 | `"tibia"` × 4 | `"cam_mount"` × 1

**Print Settings (SG90):** PLA+ or PETG, `0.2 mm`, `2–3` walls, `15–20%` infill to keep weight low.
