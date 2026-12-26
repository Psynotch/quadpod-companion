/*
 * QuadPod Companion — Robust ESP32 12-DOF Spider Firmware + OLED Eyes
 *
 * Ported from Regis Hsu / SunFounder Arduino Nano sketches (Legs.ino, Program1.ino, Program2.ino)
 * and hardened for dual-core ESP32:
 *   - Replaces AVR-only FlexiTimer2 ISR with a mutex-protected 50 Hz FreeRTOS task
 *   - Guards division-by-zero and acos() domain limits so IK never produces NaN
 *   - Staggered servo attach (50ms/servo) to prevent power-up brownout spikes
 *   - Non-blocking OLED eye animations on Core 0 (I2C SDA=21, SCL=22)
 *   - Supports BOTH:
 *       1) Direct angle frames from PC Python brain: A:a0,...,a11\n / S:ch:deg\n
 *       2) Onboard Regis Hsu 12-DOF IK commands:   CMD:STAND / SIT / FWD:5 / BACK:5 /
 *                                                  LEFT:5 / RIGHT:5 / WAVE:3 / SHAKE:3 /
 *                                                  DANCE:8 / DEMO / CAL / STOP
 *       3) OLED mood/expression commands:          FACE:HAPPY:Hi Owais! / LISTEN / SPEAK / IDLE / SLEEP
 *
 * Required Arduino Libraries (Library Manager):
 *   - ESP32Servo (by Kevin Harrington)
 *   - Adafruit SSD1306
 *   - Adafruit GFX Library
 */

#include <Arduino.h>
#include <ESP32Servo.h>
#include <math.h>
#include "oled_eyes.h"

// ---------------- Feature Toggles ----------------
#define ENABLE_OLED 1
#define ENABLE_WIFI 1              // Enables Web Controller (port 80) + UDP (port 4210)
#define ENABLE_WEB_UI 1
#define RUN_DEMO_IF_NO_PC 0        // Set to 1 to run standalone Program1 demo on boot

#if ENABLE_WIFI
#include <WiFi.h>
#include <WiFiUdp.h>
#if ENABLE_WEB_UI
#include <WebServer.h>
#include "web_controller.h"
WebServer web_server(80);
#endif
// Set your router Wi-Fi below; if blank or unreachable, ESP32 creates "QuadPod-Buddy" hotspot (192.168.4.1)
const char *WIFI_SSID = "YOUR_WIFI_SSID";
const char *WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char *AP_SSID = "QuadPod-Buddy";
const char *AP_PASS = "buddy1234";
const uint16_t UDP_PORT = 4210;
WiFiUDP udp;
#endif

// ---------------- Hardware Pin Mapping (ESP32 DevKit) ----------------
// Note: GPIO 21 (SDA) and GPIO 22 (SCL) are reserved for the SSD1306 OLED.
// Avoids boot strapping pins (0, 2, 5, 12, 15), UART0 (1, 3), and input-only pins (34..39).
// Leg order matches Regis Hsu's Program1.ino:
//   Leg 0 (FR): {13, 14, 27}
//   Leg 1 (RR): {26, 25, 33}
//   Leg 2 (FL): {32, 18, 19}
//   Leg 3 (RL): {16,  4, 23}  (change 16 -> 17 or 5 if using a WROVER PSRAM board)
const int SERVO_PIN[4][3] = {
    {13, 14, 27},
    {26, 25, 33},
    {32, 18, 19},
    {16,  4, 23}
};

const int MIN_PULSE_US = 500;
const int MAX_PULSE_US = 2400;

// ---------------- Regis Hsu Robot Geometry (mm) ----------------
const float LENGTH_A = 55.0f;
const float LENGTH_B = 77.5f;
const float LENGTH_C = 27.5f;
const float LENGTH_SIDE = 71.0f;
const float Z_ABSOLUTE = -28.0f;

const float Z_DEFAULT = -50.0f;
const float Z_UP = -30.0f;
const float Z_BOOT = Z_ABSOLUTE;
const float X_DEFAULT = 62.0f;
const float X_OFFSET = 0.0f;
const float Y_START = 0.0f;
const float Y_STEP = 40.0f;
const float Y_DEFAULT = X_DEFAULT;
const float KEEP = 255.0f;

const float SPOT_TURN_SPEED = 4.0f;
const float LEG_MOVE_SPEED = 8.0f;
const float BODY_MOVE_SPEED = 3.0f;
const float STAND_SEAT_SPEED = 1.0f;

// Turn geometry (computed at startup)
float turn_x1, turn_y1, turn_x0, turn_y0;

// ---------------- Runtime State ----------------
Servo servo_obj[4][3];
bool servo_attached[4][3] = {{false}};
bool direct_angle_mode = false;
float direct_angles[12] = {90,90,90, 90,90,90, 90,90,90, 90,90,90};

float site_now[4][3];
float site_expect[4][3];
float temp_speed[4][3];
float move_speed = 1.0f;
float speed_multiple = 1.0f;

SemaphoreHandle_t state_mutex = nullptr;
QueueHandle_t cmd_queue = nullptr;
volatile bool abort_motion = false;
volatile bool halt_no_stand = false;

#if ENABLE_OLED
OledEyes oled;
#endif

struct MotionCmd {
    char name[16];
    int count;
};

// ---------------- Forward Declarations ----------------
void set_site(int leg, float x, float y, float z);
void wait_all_reach();
void cartesian_to_polar(float &alpha, float &beta, float &gamma, float x, float y, float z);
void polar_to_servo(int leg, float alpha, float beta, float gamma);

// ---------------- Servo Attach / Detach (Brownout-Safe Staggered) ----------------
void attach_all_servos() {
    for (int i = 0; i < 4; i++) {
        float leg_deg[3] = {90.0f, 90.0f, 90.0f};
        bool direct = false;
        if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            direct = direct_angle_mode;
            if (direct) {
                for (int j = 0; j < 3; j++) leg_deg[j] = direct_angles[i * 3 + j];
            } else {
                float a, b, g;
                cartesian_to_polar(a, b, g, site_now[i][0], site_now[i][1], site_now[i][2]);
                if (i == 0 || i == 3) {
                    leg_deg[0] = 90.0f - a;
                    leg_deg[1] = b;
                    leg_deg[2] = g + 90.0f;
                } else {
                    leg_deg[0] = a + 90.0f;
                    leg_deg[1] = 180.0f - b;
                    leg_deg[2] = 90.0f - g;
                }
            }
            xSemaphoreGive(state_mutex);
        }

        for (int j = 0; j < 3; j++) {
            if (!servo_attached[i][j]) {
                servo_obj[i][j].setPeriodHertz(50);
                servo_obj[i][j].attach(SERVO_PIN[i][j], MIN_PULSE_US, MAX_PULSE_US);
                servo_obj[i][j].write(constrain((int)roundf(leg_deg[j]), 0, 180));
                servo_attached[i][j] = true;
                vTaskDelay(pdMS_TO_TICKS(120));
            }
        }
    }
}

void detach_all_servos() {
    if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(100)) == pdTRUE) {
        for (int i = 0; i < 4; i++) {
            for (int j = 0; j < 3; j++) {
                if (servo_attached[i][j]) {
                    servo_obj[i][j].detach();
                    servo_attached[i][j] = false;
                }
            }
        }
        xSemaphoreGive(state_mutex);
    }
}

void set_mood(BotMood mood, const String &label = "") {
#if ENABLE_OLED
    oled.setMood(mood, label.c_str());
#else
    (void)mood;
    (void)label;
#endif
}

// ---------------- Inverse Kinematics & 50 Hz Interpolation Task ----------------
void cartesian_to_polar(float &alpha, float &beta, float &gamma, float x, float y, float z) {
    float w = (x >= 0.0f ? 1.0f : -1.0f) * sqrtf(x * x + y * y);
    float v = w - LENGTH_C;
    float r = fmaxf(1e-4f, sqrtf(v * v + z * z));

    float cos_a = (LENGTH_A * LENGTH_A - LENGTH_B * LENGTH_B + v * v + z * z) / (2.0f * LENGTH_A * r);
    cos_a = constrain(cos_a, -1.0f, 1.0f);
    alpha = (atan2f(z, v) + acosf(cos_a)) * (180.0f / PI);

    float cos_b = (LENGTH_A * LENGTH_A + LENGTH_B * LENGTH_B - v * v - z * z) / (2.0f * LENGTH_A * LENGTH_B);
    cos_b = constrain(cos_b, -1.0f, 1.0f);
    beta = acosf(cos_b) * (180.0f / PI);

    gamma = ((w >= 0.0f) ? atan2f(y, x) : atan2f(-y, -x)) * (180.0f / PI);
}

void polar_to_servo(int leg, float alpha, float beta, float gamma) {
    if (leg == 0 || leg == 3) {
        alpha = 90.0f - alpha;
        beta = beta;
        gamma += 90.0f;
    } else {
        alpha += 90.0f;
        beta = 180.0f - beta;
        gamma = 90.0f - gamma;
    }
    if (servo_attached[leg][0]) servo_obj[leg][0].write(constrain((int)roundf(alpha), 0, 180));
    if (servo_attached[leg][1]) servo_obj[leg][1].write(constrain((int)roundf(beta), 0, 180));
    if (servo_attached[leg][2]) servo_obj[leg][2].write(constrain((int)roundf(gamma), 0, 180));
}

void servo_service_task(void *param) {
    (void)param;
    const TickType_t period = pdMS_TO_TICKS(20); // ~50 Hz with guaranteed yield

    for (;;) {
        vTaskDelay(period);
        if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(10)) != pdTRUE) continue;

        if (direct_angle_mode) {
            for (int i = 0; i < 4; i++) {
                for (int j = 0; j < 3; j++) {
                    if (servo_attached[i][j]) {
                        int deg = constrain((int)roundf(direct_angles[i * 3 + j]), 0, 180);
                        servo_obj[i][j].write(deg);
                    }
                }
            }
        } else {
            float alpha, beta, gamma;
            for (int i = 0; i < 4; i++) {
                for (int j = 0; j < 3; j++) {
                    if (fabsf(site_now[i][j] - site_expect[i][j]) >= fabsf(temp_speed[i][j])) {
                        site_now[i][j] += temp_speed[i][j];
                    } else {
                        site_now[i][j] = site_expect[i][j];
                    }
                }
                cartesian_to_polar(alpha, beta, gamma, site_now[i][0], site_now[i][1], site_now[i][2]);
                polar_to_servo(i, alpha, beta, gamma);
            }
        }
        xSemaphoreGive(state_mutex);
    }
}

#if ENABLE_OLED
void oled_task(void *param) {
    (void)param;
    for (;;) {
        oled.update();
        vTaskDelay(pdMS_TO_TICKS(55));
    }
}
#endif

// ---------------- Regis Hsu Gait Primitives ----------------
void set_site(int leg, float x, float y, float z) {
    if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(50)) != pdTRUE) return;

    float lx = (x != KEEP) ? (x - site_now[leg][0]) : 0.0f;
    float ly = (y != KEEP) ? (y - site_now[leg][1]) : 0.0f;
    float lz = (z != KEEP) ? (z - site_now[leg][2]) : 0.0f;

    float length = sqrtf(lx * lx + ly * ly + lz * lz);
    if (length < 1e-4f) {
        temp_speed[leg][0] = 0.0f;
        temp_speed[leg][1] = 0.0f;
        temp_speed[leg][2] = 0.0f;
    } else {
        float scale = (move_speed * speed_multiple) / length;
        temp_speed[leg][0] = lx * scale;
        temp_speed[leg][1] = ly * scale;
        temp_speed[leg][2] = lz * scale;
    }

    if (x != KEEP) site_expect[leg][0] = x;
    if (y != KEEP) site_expect[leg][1] = y;
    if (z != KEEP) site_expect[leg][2] = z;

    xSemaphoreGive(state_mutex);
}

void wait_all_reach() {
    for (;;) {
        if (abort_motion) return;
        bool done = true;
        if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
            for (int i = 0; i < 4 && done; i++) {
                for (int j = 0; j < 3; j++) {
                    if (fabsf(site_now[i][j] - site_expect[i][j]) > 0.01f) {
                        done = false;
                        break;
                    }
                }
            }
            xSemaphoreGive(state_mutex);
        }
        if (done) break;
        vTaskDelay(pdMS_TO_TICKS(10)); // Yield cleanly to FreeRTOS / watchdog
    }
}

void sit() {
    move_speed = STAND_SEAT_SPEED;
    for (int leg = 0; leg < 4; leg++) set_site(leg, KEEP, KEEP, Z_BOOT);
    wait_all_reach();
}

void stand() {
    move_speed = STAND_SEAT_SPEED;
    for (int leg = 0; leg < 4; leg++) set_site(leg, KEEP, KEEP, Z_DEFAULT);
    wait_all_reach();
}

void turn_left(unsigned int step) {
    move_speed = SPOT_TURN_SPEED;
    while (step-- > 0 && !abort_motion) {
        if (fabsf(site_now[3][1] - Y_START) < 0.5f) {
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(0, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(1, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(2, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(3, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            wait_all_reach();
            set_site(3, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(0, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(1, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(2, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(3, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(1, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            set_site(2, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(3, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            wait_all_reach();
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        } else {
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(0, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            set_site(1, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(2, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(3, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            wait_all_reach();
            set_site(0, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(0, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(1, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(2, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(3, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            wait_all_reach();
            set_site(2, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(1, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        }
    }
}

void turn_right(unsigned int step) {
    move_speed = SPOT_TURN_SPEED;
    while (step-- > 0 && !abort_motion) {
        if (fabsf(site_now[2][1] - Y_START) < 0.5f) {
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(0, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(1, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(2, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            set_site(3, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            wait_all_reach();
            set_site(2, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(0, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(1, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(2, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(3, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            wait_all_reach();
            set_site(0, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            set_site(2, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(3, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        } else {
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(0, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(1, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            set_site(2, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(3, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(1, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(0, turn_x1 - X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(1, turn_x0 - X_OFFSET, turn_y0, Z_DEFAULT);
            set_site(2, turn_x1 + X_OFFSET, turn_y1, Z_DEFAULT);
            set_site(3, turn_x0 + X_OFFSET, turn_y0, Z_DEFAULT);
            wait_all_reach();
            set_site(3, turn_x0 + X_OFFSET, turn_y0, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(1, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        }
    }
}

void step_forward(unsigned int step) {
    move_speed = LEG_MOVE_SPEED;
    while (step-- > 0 && !abort_motion) {
        if (fabsf(site_now[2][1] - Y_START) < 0.5f) {
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(2, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(2, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = BODY_MOVE_SPEED;
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            set_site(1, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            set_site(2, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(3, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = LEG_MOVE_SPEED;
            set_site(1, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        } else {
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = BODY_MOVE_SPEED;
            set_site(0, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(1, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            set_site(3, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = LEG_MOVE_SPEED;
            set_site(3, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        }
    }
}

void step_back(unsigned int step) {
    move_speed = LEG_MOVE_SPEED;
    while (step-- > 0 && !abort_motion) {
        if (fabsf(site_now[3][1] - Y_START) < 0.5f) {
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(3, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(3, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = BODY_MOVE_SPEED;
            set_site(0, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            set_site(2, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(3, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = LEG_MOVE_SPEED;
            set_site(0, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(0, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        } else {
            set_site(1, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(1, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(1, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            wait_all_reach();

            move_speed = BODY_MOVE_SPEED;
            set_site(0, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(1, X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_DEFAULT);
            set_site(2, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_DEFAULT);
            set_site(3, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();

            move_speed = LEG_MOVE_SPEED;
            set_site(2, X_DEFAULT + X_OFFSET, Y_START + 2 * Y_STEP, Z_UP);
            wait_all_reach();
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_UP);
            wait_all_reach();
            set_site(2, X_DEFAULT + X_OFFSET, Y_START, Z_DEFAULT);
            wait_all_reach();
        }
    }
}

void body_left(int i) {
    set_site(0, site_now[0][0] + i, KEEP, KEEP);
    set_site(1, site_now[1][0] + i, KEEP, KEEP);
    set_site(2, site_now[2][0] - i, KEEP, KEEP);
    set_site(3, site_now[3][0] - i, KEEP, KEEP);
    wait_all_reach();
}

void body_right(int i) {
    set_site(0, site_now[0][0] - i, KEEP, KEEP);
    set_site(1, site_now[1][0] - i, KEEP, KEEP);
    set_site(2, site_now[2][0] + i, KEEP, KEEP);
    set_site(3, site_now[3][0] + i, KEEP, KEEP);
    wait_all_reach();
}

void hand_wave(int i) {
    move_speed = 1.0f;
    if (fabsf(site_now[3][1] - Y_START) < 0.5f) {
        body_right(15);
        float xt = site_now[2][0], yt = site_now[2][1], zt = site_now[2][2];
        move_speed = BODY_MOVE_SPEED;
        for (int j = 0; j < i && !abort_motion; j++) {
            set_site(2, turn_x1, turn_y1, 50);
            wait_all_reach();
            set_site(2, turn_x0, turn_y0, 50);
            wait_all_reach();
        }
        set_site(2, xt, yt, zt);
        wait_all_reach();
        move_speed = 1.0f;
        body_left(15);
    } else {
        body_left(15);
        float xt = site_now[0][0], yt = site_now[0][1], zt = site_now[0][2];
        move_speed = BODY_MOVE_SPEED;
        for (int j = 0; j < i && !abort_motion; j++) {
            set_site(0, turn_x1, turn_y1, 50);
            wait_all_reach();
            set_site(0, turn_x0, turn_y0, 50);
            wait_all_reach();
        }
        set_site(0, xt, yt, zt);
        wait_all_reach();
        move_speed = 1.0f;
        body_right(15);
    }
}

void hand_shake(int i) {
    move_speed = 1.0f;
    if (fabsf(site_now[3][1] - Y_START) < 0.5f) {
        body_right(15);
        float xt = site_now[2][0], yt = site_now[2][1], zt = site_now[2][2];
        move_speed = BODY_MOVE_SPEED;
        for (int j = 0; j < i && !abort_motion; j++) {
            set_site(2, X_DEFAULT - 30, Y_START + 2 * Y_STEP, 55);
            wait_all_reach();
            set_site(2, X_DEFAULT - 30, Y_START + 2 * Y_STEP, 10);
            wait_all_reach();
        }
        set_site(2, xt, yt, zt);
        wait_all_reach();
        move_speed = 1.0f;
        body_left(15);
    } else {
        body_left(15);
        float xt = site_now[0][0], yt = site_now[0][1], zt = site_now[0][2];
        move_speed = BODY_MOVE_SPEED;
        for (int j = 0; j < i && !abort_motion; j++) {
            set_site(0, X_DEFAULT - 30, Y_START + 2 * Y_STEP, 55);
            wait_all_reach();
            set_site(0, X_DEFAULT - 30, Y_START + 2 * Y_STEP, 10);
            wait_all_reach();
        }
        set_site(0, xt, yt, zt);
        wait_all_reach();
        move_speed = 1.0f;
        body_right(15);
    }
}

void head_up(int i) {
    set_site(0, KEEP, KEEP, site_now[0][2] - i);
    set_site(1, KEEP, KEEP, site_now[1][2] + i);
    set_site(2, KEEP, KEEP, site_now[2][2] - i);
    set_site(3, KEEP, KEEP, site_now[3][2] + i);
    wait_all_reach();
}

void head_down(int i) {
    set_site(0, KEEP, KEEP, site_now[0][2] + i);
    set_site(1, KEEP, KEEP, site_now[1][2] - i);
    set_site(2, KEEP, KEEP, site_now[2][2] + i);
    set_site(3, KEEP, KEEP, site_now[3][2] - i);
    wait_all_reach();
}

void body_dance(int i) {
    float dance_spd = 2.0f;
    sit();
    move_speed = 1.0f;
    for (int l = 0; l < 4; l++) set_site(l, X_DEFAULT, Y_DEFAULT, KEEP);
    wait_all_reach();
    for (int l = 0; l < 4; l++) set_site(l, X_DEFAULT, Y_DEFAULT, Z_DEFAULT - 20);
    wait_all_reach();
    move_speed = dance_spd;
    head_up(30);
    for (int j = 0; j < i && !abort_motion; j++) {
        if (j > i / 4) move_speed = dance_spd * 2.0f;
        if (j > i / 2) move_speed = dance_spd * 3.0f;
        set_site(0, KEEP, Y_DEFAULT - 20, KEEP);
        set_site(1, KEEP, Y_DEFAULT + 20, KEEP);
        set_site(2, KEEP, Y_DEFAULT - 20, KEEP);
        set_site(3, KEEP, Y_DEFAULT + 20, KEEP);
        wait_all_reach();
        set_site(0, KEEP, Y_DEFAULT + 20, KEEP);
        set_site(1, KEEP, Y_DEFAULT - 20, KEEP);
        set_site(2, KEEP, Y_DEFAULT + 20, KEEP);
        set_site(3, KEEP, Y_DEFAULT - 20, KEEP);
        wait_all_reach();
    }
    move_speed = dance_spd;
    head_down(30);
}

// ---------------- High-Level Motion Worker Task ----------------
void motion_worker_task(void *param) {
    (void)param;
    MotionCmd cmd;
    for (;;) {
        if (xQueueReceive(cmd_queue, &cmd, portMAX_DELAY) != pdTRUE) continue;
        abort_motion = false;
        halt_no_stand = false;
        if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            direct_angle_mode = false;
            xSemaphoreGive(state_mutex);
        }
        attach_all_servos();

        String op(cmd.name);
        int n = max(1, cmd.count);
        if (op == "STAND") stand();
        else if (op == "SIT") sit();
        else if (op == "FWD") step_forward(n);
        else if (op == "BACK") step_back(n);
        else if (op == "LEFT") turn_left(n);
        else if (op == "RIGHT") turn_right(n);
        else if (op == "WAVE") hand_wave(n);
        else if (op == "SHAKE") hand_shake(n);
        else if (op == "DANCE") body_dance(n);
        else if (op == "DEMO") {
            stand(); vTaskDelay(pdMS_TO_TICKS(1000));
            step_forward(3);
            step_back(3);
            turn_left(3);
            turn_right(3);
            hand_wave(3);
            hand_shake(3);
            body_dance(6);
            stand();
        }

        // If STOP aborted a walk mid-step (and not R/CAL), settle safely back to stand()
        if (abort_motion && !halt_no_stand && uxQueueMessagesWaiting(cmd_queue) == 0) {
            abort_motion = false;
            stand();
        }
    }
}

void enqueue_motion(const char *name, int count = 1) {
    MotionCmd cmd;
    strncpy(cmd.name, name, sizeof(cmd.name) - 1);
    cmd.name[sizeof(cmd.name) - 1] = '\0';
    cmd.count = count;
    xQueueSend(cmd_queue, &cmd, 0);
}

// ---------------- Serial & UDP Protocol Parser ----------------
void handle_command(String cmd, Stream *reply = nullptr) {
    cmd.trim();
    if (cmd.length() == 0) return;

    if (cmd == "PING") {
        if (reply) reply->println("PONG");
        return;
    }

    if (cmd == "STOP") {
        halt_no_stand = false;
        abort_motion = true;
        xQueueReset(cmd_queue);
        if (reply) reply->println("OK");
        return;
    }

    if (cmd == "R") {
        halt_no_stand = true;
        abort_motion = true;
        xQueueReset(cmd_queue);
        detach_all_servos();
        set_mood(BotMood::SLEEP);
        if (reply) reply->println("OK");
        return;
    }

    if (cmd == "CAL") {
        halt_no_stand = true;
        abort_motion = true;
        xQueueReset(cmd_queue);
        if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            direct_angle_mode = true;
            for (int i = 0; i < 12; i++) direct_angles[i] = 90.0f;
            xSemaphoreGive(state_mutex);
        }
        attach_all_servos();
        set_mood(BotMood::CALIBRATE);
        if (reply) reply->println("OK");
        return;
    }

    // Direct 12-servo angle frame: A:a0,...,a11
    if (cmd.startsWith("A:")) {
        String payload = cmd.substring(2);
        if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
            direct_angle_mode = true;
            int idx = 0, start = 0;
            while (idx < 12 && start <= payload.length()) {
                int comma = payload.indexOf(',', start);
                String tok = (comma == -1) ? payload.substring(start) : payload.substring(start, comma);
                direct_angles[idx++] = constrain(tok.toFloat(), 0.0f, 180.0f);
                if (comma == -1) break;
                start = comma + 1;
            }
            xSemaphoreGive(state_mutex);
        }
        attach_all_servos();
        if (reply) reply->println("OK");
        return;
    }

    // Single servo write: S:ch:deg
    if (cmd.startsWith("S:")) {
        int c1 = cmd.indexOf(':');
        int c2 = cmd.indexOf(':', c1 + 1);
        if (c2 > c1) {
            int ch = cmd.substring(c1 + 1, c2).toInt();
            float deg = constrain(cmd.substring(c2 + 1).toFloat(), 0.0f, 180.0f);
            if (ch >= 0 && ch < 12) {
                if (xSemaphoreTake(state_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
                    direct_angle_mode = true;
                    direct_angles[ch] = deg;
                    xSemaphoreGive(state_mutex);
                }
                attach_all_servos();
                if (reply) reply->println("OK");
            }
        }
        return;
    }

    // High-level onboard Regis Hsu commands: CMD:NAME[:count]
    if (cmd.startsWith("CMD:")) {
        String body = cmd.substring(4);
        int colon = body.indexOf(':');
        String name = (colon == -1) ? body : body.substring(0, colon);
        int cnt = (colon == -1) ? 3 : body.substring(colon + 1).toInt();
        name.toUpperCase();
        enqueue_motion(name.c_str(), cnt);
        if (reply) reply->println("OK");
        return;
    }

    // OLED Expression commands: FACE:MOOD[:label]
    if (cmd.startsWith("FACE:")) {
        String body = cmd.substring(5);
        int colon = body.indexOf(':');
        String moodStr = (colon == -1) ? body : body.substring(0, colon);
        String label = (colon == -1) ? "" : body.substring(colon + 1);
        moodStr.toUpperCase();
        if (moodStr == "HAPPY") set_mood(BotMood::HAPPY, label);
        else if (moodStr == "LISTEN") set_mood(BotMood::LISTEN, label);
        else if (moodStr == "SPEAK") set_mood(BotMood::SPEAK, label);
        else if (moodStr == "SLEEP") set_mood(BotMood::SLEEP, label);
        else if (moodStr == "CAL") set_mood(BotMood::CALIBRATE, label);
        else set_mood(BotMood::IDLE, label);
        if (reply) reply->println("OK");
        return;
    }
}

void setup() {
    Serial.begin(115200);
    delay(200);

    // Precompute Regis Hsu spot-turn coordinates
    float temp_a = sqrtf(powf(2 * X_DEFAULT + LENGTH_SIDE, 2) + powf(Y_STEP, 2));
    float temp_b = 2 * (Y_START + Y_STEP) + LENGTH_SIDE;
    float temp_c = sqrtf(powf(2 * X_DEFAULT + LENGTH_SIDE, 2) + powf(2 * Y_START + Y_STEP + LENGTH_SIDE, 2));
    float temp_alpha = acosf(constrain((temp_a * temp_a + temp_b * temp_b - temp_c * temp_c) / (2 * temp_a * temp_b), -1.0f, 1.0f));
    turn_x1 = (temp_a - LENGTH_SIDE) / 2.0f;
    turn_y1 = Y_START + Y_STEP / 2.0f;
    turn_x0 = turn_x1 - temp_b * cosf(temp_alpha);
    turn_y0 = temp_b * sinf(temp_alpha) - turn_y1 - LENGTH_SIDE;

    // Initial boot coordinates (matching Program1.ino)
    float init_sites[4][3] = {
        {X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_BOOT},
        {X_DEFAULT - X_OFFSET, Y_START + Y_STEP, Z_BOOT},
        {X_DEFAULT + X_OFFSET, Y_START,          Z_BOOT},
        {X_DEFAULT + X_OFFSET, Y_START,          Z_BOOT}
    };
    for (int i = 0; i < 4; i++) {
        for (int j = 0; j < 3; j++) {
            site_now[i][j] = init_sites[i][j];
            site_expect[i][j] = init_sites[i][j];
            temp_speed[i][j] = 0.0f;
        }
    }

    ESP32PWM::allocateTimer(0);
    ESP32PWM::allocateTimer(1);
    ESP32PWM::allocateTimer(2);
    ESP32PWM::allocateTimer(3);

    state_mutex = xSemaphoreCreateMutex();
    cmd_queue = xQueueCreate(8, sizeof(MotionCmd));

#if ENABLE_OLED
    if (oled.begin()) {
        Serial.println("SSD1306 OLED ready on GPIO 21/22");
        xTaskCreatePinnedToCore(oled_task, "OledTask", 4096, nullptr, 1, nullptr, 0);
    } else {
        Serial.println("SSD1306 OLED not detected; continuing without display");
    }
#endif

    String ipLabel = "";
#if ENABLE_WIFI
    WiFi.persistent(false);
    bool connected_sta = false;
    if (strcmp(WIFI_SSID, "YOUR_WIFI_SSID") != 0 && strlen(WIFI_SSID) > 0) {
        WiFi.mode(WIFI_STA);
        WiFi.begin(WIFI_SSID, WIFI_PASS);
        WiFi.setTxPower(WIFI_POWER_15dBm);
        unsigned long startWait = millis();
        while (WiFi.status() != WL_CONNECTED && millis() - startWait < 8000) {
            delay(250);
        }
        connected_sta = (WiFi.status() == WL_CONNECTED);
    }

    if (connected_sta) {
        ipLabel = WiFi.localIP().toString();
        Serial.print("Wi-Fi STA connected: http://");
        Serial.println(ipLabel);
    } else {
        WiFi.softAP(AP_SSID, AP_PASS);
        delay(350);
        WiFi.setTxPower(WIFI_POWER_15dBm);
        ipLabel = WiFi.softAPIP().toString();
        Serial.print("Wi-Fi Hotspot '");
        Serial.print(AP_SSID);
        Serial.print("' ready: http://");
        Serial.println(ipLabel);
    }

    udp.begin(UDP_PORT);

#if ENABLE_WEB_UI
    web_server.on("/", HTTP_GET, []() {
        web_server.send_P(200, "text/html", INDEX_HTML);
    });
    web_server.on("/cmd", HTTP_GET, []() {
        String c = web_server.hasArg("c") ? web_server.arg("c") : "STAND";
        int n = web_server.hasArg("n") ? web_server.arg("n").toInt() : 2;
        c.toUpperCase();
        enqueue_motion(c.c_str(), max(1, n));
        web_server.send(200, "text/plain", "CMD:" + c);
    });
    web_server.on("/raw", HTTP_GET, []() {
        String q = web_server.hasArg("q") ? web_server.arg("q") : "";
        handle_command(q, nullptr);
        web_server.send(200, "text/plain", "OK:" + q);
    });
    web_server.on("/speed", HTTP_GET, []() {
        if (web_server.hasArg("v")) {
            speed_multiple = constrain(web_server.arg("v").toFloat(), 0.4f, 2.0f);
        }
        web_server.send(200, "text/plain", "Speed " + String(speed_multiple, 1) + "x");
    });
    web_server.begin();
    Serial.println("Web Controller HTTP server started on port 80");
#endif
#endif

    set_mood(BotMood::IDLE, ipLabel);
    // Keep servos detached on boot to avoid 12-motor inrush current spikes;
    // servos wake up staggered (120 ms/servo) on the first Stand/Cal/Move command.
    xTaskCreatePinnedToCore(servo_service_task, "ServoIK", 4096, nullptr, 1, nullptr, 1);
    xTaskCreatePinnedToCore(motion_worker_task, "MotionWorker", 4096, nullptr, 2, nullptr, 1);

#if RUN_DEMO_IF_NO_PC
    enqueue_motion("DEMO", 1);
#endif

    Serial.println("QuadPod ESP32 Robust 12-DOF Ready (servos idle until command)");
}

String serial_buf;

void loop() {
    while (Serial.available() > 0) {
        char c = (char)Serial.read();
        if (c == '\n') {
            handle_command(serial_buf, &Serial);
            serial_buf = "";
        } else if (c != '\r') {
            serial_buf += c;
        }
    }

#if ENABLE_WIFI
#if ENABLE_WEB_UI
    web_server.handleClient();
#endif
    int pktSize = udp.parsePacket();
    if (pktSize > 0) {
        char buf[200];
        int len = udp.read(buf, sizeof(buf) - 1);
        if (len > 0) {
            buf[len] = '\0';
            handle_command(String(buf), nullptr);
        }
    }
#endif

    delay(5);
}
