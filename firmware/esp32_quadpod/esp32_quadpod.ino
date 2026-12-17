/*
 * QuadPod Companion — ESP32 8-DOF Servo Firmware (MG996R / SG90)
 *
 * Drives 8 servos directly using ESP32 hardware LEDC PWM (jitter-free).
 * Supports BOTH USB Serial (115200 baud) and optional Wi-Fi UDP (port 4210).
 *
 * Required Library (Arduino Library Manager):
 *   - ESP32Servo by Kevin Harrington, John K. Bennett
 *
 * Protocol (newline-terminated ASCII):
 *   PING\n                      -> replies "PONG\n"
 *   A:a0,a1,a2,a3,a4,a5,a6,a7\n -> set all 8 servo angles (0..180)
 *   S:ch:angle\n                -> set single channel (0..7) to angle
 *   R\n                         -> detach/release all 8 servos safely
 */

#include <Arduino.h>
#include <ESP32Servo.h>

// Set to 1 to also accept wireless UDP commands over Wi-Fi
#define ENABLE_WIFI 0

#if ENABLE_WIFI
#include <WiFi.h>
#include <WiFiUdp.h>
const char *WIFI_SSID = "YOUR_WIFI_SSID";
const char *WIFI_PASS = "YOUR_WIFI_PASSWORD";
const uint16_t UDP_PORT = 4210;
WiFiUDP udp;
#endif

// Safe strapping-free GPIO pins on standard 30-pin / 38-pin ESP32 DevKits
// Channel order matches config.yaml:
//   0: fl_hip, 1: fl_knee, 2: fr_hip, 3: fr_knee,
//   4: rl_hip, 5: rl_knee, 6: rr_hip, 7: rr_knee
const int SERVO_PINS[8] = {13, 14, 27, 26, 25, 33, 32, 18};

// MG996R standard pulse range (us)
const int MIN_PULSE_US = 500;
const int MAX_PULSE_US = 2500;

Servo servos[8];
bool attached[8] = {false};
String serialBuf;

void attachAllIfNeeded() {
    for (int i = 0; i < 8; i++) {
        if (!attached[i]) {
            servos[i].setPeriodHertz(50);
            servos[i].attach(SERVO_PINS[i], MIN_PULSE_US, MAX_PULSE_US);
            attached[i] = true;
        }
    }
}

void releaseAll() {
    for (int i = 0; i < 8; i++) {
        if (attached[i]) {
            servos[i].detach();
            attached[i] = false;
        }
    }
}

void writeServo(int ch, float angle) {
    if (ch < 0 || ch >= 8) return;
    attachAllIfNeeded();
    int deg = constrain((int)roundf(angle), 0, 180);
    servos[ch].write(deg);
}

void handleCommand(String cmd, Stream *replyStream = nullptr) {
    cmd.trim();
    if (cmd.length() == 0) return;

    if (cmd == "PING") {
        if (replyStream) replyStream->println("PONG");
        return;
    }

    if (cmd == "R") {
        releaseAll();
        if (replyStream) replyStream->println("OK");
        return;
    }

    if (cmd.startsWith("A:")) {
        String payload = cmd.substring(2);
        int idx = 0;
        int start = 0;
        while (idx < 8 && start <= payload.length()) {
            int comma = payload.indexOf(',', start);
            String token = (comma == -1) ? payload.substring(start) : payload.substring(start, comma);
            writeServo(idx, token.toFloat());
            idx++;
            if (comma == -1) break;
            start = comma + 1;
        }
        if (replyStream) replyStream->println("OK");
        return;
    }

    if (cmd.startsWith("S:")) {
        int firstColon = cmd.indexOf(':');
        int secondColon = cmd.indexOf(':', firstColon + 1);
        if (secondColon > firstColon) {
            int ch = cmd.substring(firstColon + 1, secondColon).toInt();
            float angle = cmd.substring(secondColon + 1).toFloat();
            writeServo(ch, angle);
            if (replyStream) replyStream->println("OK");
        }
        return;
    }
}

void setup() {
    Serial.begin(115200);
    ESP32PWM::allocateTimer(0);
    ESP32PWM::allocateTimer(1);
    ESP32PWM::allocateTimer(2);
    ESP32PWM::allocateTimer(3);

    attachAllIfNeeded();
    for (int i = 0; i < 8; i++) {
        servos[i].write(90);
    }

#if ENABLE_WIFI
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    unsigned long startWait = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - startWait < 10000) {
        delay(250);
    }
    if (WiFi.status() == WL_CONNECTED) {
        udp.begin(UDP_PORT);
        Serial.print("UDP listening on ");
        Serial.print(WiFi.localIP());
        Serial.print(":");
        Serial.println(UDP_PORT);
    }
#endif

    Serial.println("QuadPod ESP32 Ready");
}

void loop() {
    while (Serial.available() > 0) {
        char c = (char)Serial.read();
        if (c == '\n') {
            handleCommand(serialBuf, &Serial);
            serialBuf = "";
        } else if (c != '\r') {
            serialBuf += c;
        }
    }

#if ENABLE_WIFI
    int pktSize = udp.parsePacket();
    if (pktSize > 0) {
        char buf[160];
        int len = udp.read(buf, sizeof(buf) - 1);
        if (len > 0) {
            buf[len] = '\0';
            handleCommand(String(buf), nullptr);
        }
    }
#endif
}
