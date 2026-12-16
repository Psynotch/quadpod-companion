// Parametric 3D-Printable 8-DOF Spider Quadpod (SG90 + RPi + PCA9685 + Fisheye Cam)
//
// Print quantities:
//   - "chassis"    x1 (or x2 for upper/lower sandwich)
//   - "coxa"       x4
//   - "tibia"      x4
//   - "cam_mount"  x1
//
// Change `part` below to export each STL with F6 -> Export as STL.

part = "all"; // "all" | "chassis" | "coxa" | "tibia" | "cam_mount"

tol = 0.25;
sg90_w = 22.5 + tol;
sg90_d = 12.2 + tol;
sg90_ears = 27.5;

cam_lens_dia = 18.0 + tol; // Fisheye RPi camera barrel
$fn = 48;

// ==========================================
// 1. CHASSIS DECK (112x112mm, 45-deg SG90 hip pockets, RPi + PCA9685 mounts)
// ==========================================
module chassis() {
    size = 112;
    corner_r = 18;
    thick = 3.5;
    hip_r = 50;             // Keeps 45-deg SG90 pockets clear of 58x49mm RPi holes

    difference() {
        hull() {
            for (sx = [-1, 1], sy = [-1, 1]) {
                translate([sx * (size/2 - corner_r), sy * (size/2 - corner_r), 0])
                    cylinder(r = corner_r, h = thick);
            }
        }

        // Weight-reduction cutouts
        for (a = [0, 90, 180, 270]) {
            rotate([0, 0, a])
                translate([26, 0, -1])
                    cylinder(d = 14, h = thick + 2);
        }

        // 4x Hip SG90 pockets at 45, 135, 225, 315 deg
        for (a = [45, 135, 225, 315]) {
            rotate([0, 0, a]) {
                translate([hip_r - sg90_d/2, -sg90_w/2, -1])
                    cube([sg90_d, sg90_w, thick + 2]);
                for (sy = [-1, 1]) {
                    translate([hip_r, sy * sg90_ears/2, -1])
                        cylinder(d = 2.0, h = thick + 2);
                }
            }
        }

        // Raspberry Pi 4/5 mounting pattern (58x49mm M2.5, centered)
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * 29, sy * 24.5, -1])
                cylinder(d = 2.8, h = thick + 2);
        }

        // PCA9685 16-ch PWM driver holes (56x19mm M2.5, shifted slightly back)
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * 28, -8 + sy * 9.5, -1])
                cylinder(d = 2.8, h = thick + 2);
        }

        // Front nose M3 mounting holes for cam_mount (+Y edge)
        for (sx = [-1, 1]) {
            translate([sx * 10, size/2 - 6, -1])
                cylinder(d = 3.2, h = thick + 2);
        }
    }
}

// ==========================================
// 2. COXA LINK (connects Hip SG90 horn to Knee SG90 pocket; print 4x)
// ==========================================
module coxa() {
    base_t = 3.5;
    wall_t = 4.0;
    wall_h = 22.0;
    wall_d = 34.0; // Covers 27.5mm SG90 ear spacing cleanly

    difference() {
        union() {
            // Horizontal arm attaching to Hip SG90 horn
            translate([-8, -8, 0])
                cube([28, 16, base_t]);

            // Vertical bracket holding Knee SG90 horizontally
            translate([18, -wall_d/2, 0])
                cube([wall_t, wall_d, wall_h]);
        }

        // Hip horn center spline + dual M2 screw holes
        translate([0, 0, -1])
            cylinder(d = 5.0, h = base_t + 2);
        for (r = [7.5, 11.5]) {
            translate([r, 0, -1])
                cylinder(d = 2.0, h = base_t + 2);
        }

        // Knee SG90 rectangular cutout (horizontal)
        translate([17, -sg90_w/2, wall_h/2 - sg90_d/2 + 1.5])
            cube([wall_t + 2, sg90_w, sg90_d]);

        // Knee SG90 M2 ear screw holes
        for (sy = [-1, 1]) {
            translate([17, sy * sg90_ears/2, wall_h/2 + 1.5])
                rotate([0, 90, 0])
                    cylinder(d = 2.0, h = wall_t + 2);
        }
    }
}

// ==========================================
// 3. TIBIA LEG (short 44mm lever arm tuned for SG90 torque; print 4x)
// ==========================================
module tibia() {
    thick = 4.0;
    reach = 44.0; // Keep <= 45mm so SG90s lift cleanly

    difference() {
        union() {
            // Knee horn hub
            cylinder(d = 16, h = thick);

            // Tapered leg strut + rounded foot tip
            hull() {
                translate([0, 0, 0]) cylinder(d = 12, h = thick);
                translate([reach * 0.65, 14, 0]) cylinder(d = 9, h = thick);
            }
            hull() {
                translate([reach * 0.65, 14, 0]) cylinder(d = 9, h = thick);
                translate([reach, -24, 0]) cylinder(d = 7, h = thick);
            }
        }

        // Knee horn spline + M2 screw holes
        translate([0, 0, -1])
            cylinder(d = 5.0, h = thick + 2);
        for (r = [7.5, 11.5]) {
            translate([r * 0.88, r * 0.47, -1])
                cylinder(d = 2.0, h = thick + 2);
        }
    }
}

// ==========================================
// 4. FISHEYE CAMERA BRACKET (15 deg upward tilt on front nose)
// ==========================================
module cam_mount() {
    plate_t = 3.5;

    difference() {
        union() {
            // Flat base tab bolting to chassis nose
            translate([-15, 0, 0])
                cube([30, 13, plate_t]);

            // 15-deg upward tilted camera plate seated on base tab
            translate([0, 9, 0])
                rotate([15, 0, 0])
                    translate([-15, 0, 0])
                        cube([30, plate_t, 30]);
        }

        // Base M3 holes (20mm spacing)
        for (sx = [-1, 1]) {
            translate([sx * 10, 5, -1])
                cylinder(d = 3.2, h = plate_t + 2);
        }

        // Camera cutouts in tilted coordinate frame
        translate([0, 9, 0])
            rotate([15, 0, 0]) {
                // Fisheye lens hole
                translate([0, -1, 16])
                    rotate([-90, 0, 0])
                        cylinder(d = cam_lens_dia, h = plate_t + 2);

                // 4x M2 RPi cam PCB holes (21 x 12.5mm)
                for (sx = [-1, 1], sz = [-1, 1]) {
                    translate([sx * 10.5, -1, 16 + sz * 6.25])
                        rotate([-90, 0, 0])
                            cylinder(d = 2.1, h = plate_t + 2);
                }

                // Bottom CSI ribbon slot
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
    translate([0, 45, 3.5]) cam_mount();
    for (a = [45, 135, 225, 315]) {
        rotate([0, 0, a])
            translate([50, 0, 8]) {
                coxa();
                translate([25, 0, 12.5])
                    rotate([90, 0, 0])
                        tibia();
            }
    }
}
