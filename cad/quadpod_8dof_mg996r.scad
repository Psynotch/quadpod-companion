// Parametric 3D-Printable 8-DOF Spider Quadpod (MG996R + ESP32 + 2S LiPo/UBEC)
//
// Print quantities:
//   - "chassis"    x1
//   - "coxa"       x4
//   - "tibia"      x4
//   - "cam_mount"  x1 (if mounting camera on robot nose)
//
// Change `part` below to export each STL with F6 -> Export as STL.

part = "all"; // "all" | "chassis" | "coxa" | "tibia" | "cam_mount"

tol = 0.30;

// MG996R Standard Servo dimensions (mm)
mg_w = 40.7 + tol;          // Body width
mg_d = 19.8 + tol;          // Body depth
mg_ears_w = 49.5;           // Longitudinal ear hole spacing
mg_ears_d = 10.0;           // Lateral ear hole spacing per end
mg_shaft_off = 10.0;        // Shaft offset from body center

cam_lens_dia = 18.0 + tol;
$fn = 48;

// ==========================================
// 1. CHASSIS DECK (180x180mm, 4x MG996R Hip Pockets, ESP32 + Battery Mount)
// ==========================================
module chassis() {
    size = 180;
    corner_r = 32;
    thick = 4.5;
    hip_r = 78;

    difference() {
        hull() {
            for (sx = [-1, 1], sy = [-1, 1]) {
                translate([sx * (size/2 - corner_r), sy * (size/2 - corner_r), 0])
                    cylinder(r = corner_r, h = thick);
            }
        }

        // Central cable pass-through & weight-saving slots
        translate([-18, -7, -1])
            cube([36, 14, thick + 2]);
        for (sx = [-1, 1]) {
            translate([sx * 36, 0, -1])
                cylinder(d = 16, h = thick + 2);
        }

        // 4x Hip MG996R pockets at 45, 135, 225, 315 deg
        for (a = [45, 135, 225, 315]) {
            rotate([0, 0, a]) {
                translate([hip_r - mg_d/2, -mg_w/2, -1])
                    cube([mg_d, mg_w, thick + 2]);
                for (sx = [-1, 1], sy = [-1, 1]) {
                    translate([hip_r + sx * mg_ears_d/2, sy * mg_ears_w/2, -1])
                        cylinder(d = 3.5, h = thick + 2);
                }
            }
        }

        // Battery / UBEC zip-tie slots (front & back)
        for (sy = [-1, 1], sx = [-1, 1]) {
            translate([sx * 16 - 3, sy * 36 - 2, -1])
                cube([6, 4, thick + 2]);
        }

        // ESP32 DevKit standoff mounting holes (48x24mm M2.5)
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * 24, sy * 12, -1])
                cylinder(d = 2.8, h = thick + 2);
        }

        // Front nose M3 mounting holes for cam_mount (+Y edge)
        for (sx = [-1, 1]) {
            translate([sx * 10, size/2 - 8, -1])
                cylinder(d = 3.2, h = thick + 2);
        }
    }
}

// ==========================================
// 2. COXA LINK (Hip 20mm round horn to Knee MG996R; print 4x)
// ==========================================
module coxa() {
    base_t = 5.0;
    wall_t = 5.0;
    wall_h = 34.0;
    wall_d = 58.0;          // Covers 49.5mm MG996R ear spacing cleanly
    wall_x = 44.0;          // Leaves 7mm clearance behind Knee MG996R to Hip horn

    difference() {
        union() {
            // Horizontal horn arm (flush on Z=0 for support-free printing)
            hull() {
                cylinder(d = 24, h = base_t);
                translate([wall_x, -14, 0])
                    cube([wall_t, 28, base_t]);
            }
            translate([wall_x, -wall_d/2, 0])
                cube([wall_t, wall_d, wall_h]);
        }

        // MG996R 20mm round/cross horn pattern (6.2mm center + 4x M2.5 at r=7.2)
        translate([0, 0, -1])
            cylinder(d = 6.2, h = base_t + 2);
        for (a = [0, 90, 180, 270]) {
            rotate([0, 0, a])
                translate([7.2, 0, -1])
                    cylinder(d = 2.5, h = base_t + 2);
        }

        // Knee MG996R horizontal cutout (insert from -X inside)
        translate([wall_x - 1, -mg_w/2, wall_h/2 - mg_d/2])
            cube([wall_t + 2, mg_w, mg_d]);

        // 4x M3.5 Knee MG996R ear holes
        for (sy = [-1, 1], sz = [-1, 1]) {
            translate([wall_x - 1, sy * mg_ears_w/2, wall_h/2 + sz * mg_ears_d/2])
                rotate([0, 90, 0])
                    cylinder(d = 3.5, h = wall_t + 2);
        }
    }
}

// ==========================================
// 3. TIBIA LEG (85mm sturdy spider leg for MG996R; print 4x)
// ==========================================
module tibia() {
    thick = 6.0;
    reach = 85.0;

    difference() {
        union() {
            cylinder(d = 24, h = thick);

            hull() {
                cylinder(d = 20, h = thick);
                translate([reach * 0.62, 22, 0]) cylinder(d = 14, h = thick);
            }
            hull() {
                translate([reach * 0.62, 22, 0]) cylinder(d = 14, h = thick);
                translate([reach, -48, 0]) cylinder(d = 11, h = thick);
            }
        }

        // MG996R 20mm round/cross horn pattern
        translate([0, 0, -1])
            cylinder(d = 6.2, h = thick + 2);
        for (a = [0, 90, 180, 270]) {
            rotate([0, 0, a])
                translate([7.2, 0, -1])
                    cylinder(d = 2.5, h = thick + 2);
        }
    }
}

// ==========================================
// 4. CAMERA BRACKET (15 deg upward tilt on front nose)
// ==========================================
module cam_mount() {
    plate_t = 3.5;

    difference() {
        union() {
            translate([-15, 0, 0])
                cube([30, 13, plate_t]);
            translate([0, 9, 0])
                rotate([15, 0, 0])
                    translate([-15, 0, 0])
                        cube([30, plate_t, 30]);
        }

        for (sx = [-1, 1]) {
            translate([sx * 10, 5, -1])
                cylinder(d = 3.2, h = plate_t + 2);
        }

        translate([0, 9, 0])
            rotate([15, 0, 0]) {
                translate([0, -1, 16])
                    rotate([-90, 0, 0])
                        cylinder(d = cam_lens_dia, h = plate_t + 2);
                for (sx = [-1, 1], sz = [-1, 1]) {
                    translate([sx * 10.5, -1, 16 + sz * 6.25])
                        rotate([-90, 0, 0])
                            cylinder(d = 2.1, h = plate_t + 2);
                }
                translate([-9, -1, 4])
                    cube([18, plate_t + 2, 3.5]);
            }
    }
}

// ==========================================
// Part Selector
// ==========================================
if (part == "chassis") {
    chassis();
} else if (part == "coxa") {
    coxa();
} else if (part == "tibia") {
    tibia();
} else if (part == "cam_mount") {
    cam_mount();
} else {
    chassis();
    translate([0, 77, 4.5]) cam_mount();
    for (a = [45, 135, 225, 315]) {
        rotate([0, 0, a])
            translate([78, 0, 14]) {
                coxa();
                translate([58, mg_shaft_off, 17])
                    rotate([90, 0, 0])
                        tibia();
            }
    }
}
