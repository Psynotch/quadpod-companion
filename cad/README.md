# 3D Printable CAD Files — 8-DOF SG90 QuadPod

[quadpod_8dof.scad](quadpod_8dof.scad) generates all printable parts for an ultra-lightweight **8-DOF SG90 spider robot** carrying a Raspberry Pi, PCA9685 PWM driver, and Fisheye RPi Camera.

## Parts to Export & Print
Open `quadpod_8dof.scad` in OpenSCAD, set `part = "..."`, press **F6**, and export as STL:
1. `"chassis"` × 1 *(lightweight 112×112 mm main deck)*
2. `"coxa"` × 4 *(hip-to-knee SG90 bracket)*
3. `"tibia"` × 4 *(44 mm short leg tuned for SG90 torque)*
4. `"cam_mount"` × 1 *(15° upward-tilted fisheye RPi camera nose mount)*

## Print Settings (Keep Weight Low for SG90s!)
- **Material:** PLA+ or PETG
- **Layer Height:** `0.2 mm` | **Walls:** `2–3` | **Infill:** `15–20%` (Gyroid — keep legs light!)
- **Foot Grip:** Put a small drop of hot glue or short heat-shrink tubing on the `tibia` tips so feet grip desks and floors cleanly.
