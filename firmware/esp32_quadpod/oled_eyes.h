/*
 * QuadPod Companion — Animated SSD1306 128x64 I2C OLED Eyes (Dual-Core Safe)
 *
 * Wiring (Hardware I2C on ESP32):
 *   OLED VCC -> 3.3V
 *   OLED GND -> GND
 *   OLED SDA -> GPIO 21
 *   OLED SCL -> GPIO 22
 */

#pragma once

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define OLED_WIDTH 128
#define OLED_HEIGHT 64
#define OLED_I2C_ADDR 0x3C
#define OLED_SDA_PIN 21
#define OLED_SCL_PIN 22

enum class BotMood {
    IDLE = 0,
    HAPPY,
    LISTEN,
    SPEAK,
    SLEEP,
    CALIBRATE
};

class OledEyes {
public:
    OledEyes() : display_(OLED_WIDTH, OLED_HEIGHT, &Wire, -1) {}

    bool begin() {
        Wire.begin(OLED_SDA_PIN, OLED_SCL_PIN);
        Wire.setTimeOut(50);
        Wire.beginTransmission(OLED_I2C_ADDR);
        if (Wire.endTransmission() != 0) {
            ready_ = false;
            return false;
        }
        if (!display_.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR)) {
            ready_ = false;
            return false;
        }
        ready_ = true;
        display_.clearDisplay();
        display_.setTextColor(SSD1306_WHITE);
        display_.display();
        return true;
    }

    bool isReady() const { return ready_; }

    void setMood(BotMood mood, const char *label = "") {
        portENTER_CRITICAL(&mux_);
        mood_ = mood;
        strncpy(label_, label ? label : "", sizeof(label_) - 1);
        label_[sizeof(label_) - 1] = '\0';
        lastMoodChangeMs_ = millis();
        portEXIT_CRITICAL(&mux_);
    }

    void update() {
        if (!ready_) return;

        unsigned long now = millis();
        BotMood mood;
        char labelCopy[32];

        portENTER_CRITICAL(&mux_);
        if (mood_ == BotMood::HAPPY && (now - lastMoodChangeMs_ > 5000)) {
            mood_ = BotMood::IDLE;
            label_[0] = '\0';
        }
        mood = mood_;
        strncpy(labelCopy, label_, sizeof(labelCopy));
        portEXIT_CRITICAL(&mux_);

        bool blinking = false;
        if (mood == BotMood::IDLE || mood == BotMood::LISTEN) {
            if (now >= nextBlinkMs_) {
                if (now < nextBlinkMs_ + 140) {
                    blinking = true;
                } else {
                    nextBlinkMs_ = now + random(2400, 5200);
                }
            }
        }

        display_.clearDisplay();

        switch (mood) {
            case BotMood::SLEEP:
                drawClosedEye(38, 30);
                drawClosedEye(90, 30);
                drawBanner("Zzz...");
                break;

            case BotMood::HAPPY:
                drawHappyArcEye(38, 28);
                drawHappyArcEye(90, 28);
                drawBanner(labelCopy[0] ? labelCopy : "Happy!");
                break;

            case BotMood::LISTEN:
                drawRoundEye(38, 26, blinking ? 3 : 16, 0, -2);
                drawRoundEye(90, 26, blinking ? 3 : 16, 0, -2);
                drawBanner("Listening...");
                break;

            case BotMood::SPEAK: {
                int bounce = ((now / 140) % 2 == 0) ? 14 : 10;
                drawRoundEye(38, 24, bounce, 0, 0);
                drawRoundEye(90, 24, bounce, 0, 0);
                int mouthW = ((now / 110) % 2 == 0) ? 26 : 14;
                display_.fillRoundRect(64 - mouthW / 2, 49, mouthW, 6, 3, SSD1306_WHITE);
                break;
            }

            case BotMood::CALIBRATE:
                drawRoundEye(38, 24, 10, 0, 0);
                drawRoundEye(90, 24, 10, 0, 0);
                drawBanner("90 deg CAL");
                break;

            case BotMood::IDLE:
            default: {
                int lookX = 0;
                unsigned long phase = (now / 3000) % 4;
                if (phase == 1) lookX = -3;
                else if (phase == 3) lookX = 3;
                drawRoundEye(38, 28, blinking ? 3 : 15, lookX, 0);
                drawRoundEye(90, 28, blinking ? 3 : 15, lookX, 0);
                if (labelCopy[0]) drawBanner(labelCopy);
                break;
            }
        }

        display_.display();
    }

private:
    Adafruit_SSD1306 display_;
    portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;
    bool ready_ = false;
    BotMood mood_ = BotMood::IDLE;
    char label_[32] = "";
    unsigned long nextBlinkMs_ = 2500;
    unsigned long lastMoodChangeMs_ = 0;

    void drawRoundEye(int cx, int cy, int h, int px, int py) {
        int w = 24;
        int r = min(7, h / 2);
        display_.fillRoundRect(cx - w / 2, cy - h / 2, w, h, r, SSD1306_WHITE);
        if (h > 8) {
            display_.fillCircle(cx + px, cy + py, 4, SSD1306_BLACK);
        }
    }

    void drawHappyArcEye(int cx, int cy) {
        for (int t = 0; t < 3; t++) {
            display_.drawLine(cx - 12, cy + 4 + t, cx, cy - 6 + t, SSD1306_WHITE);
            display_.drawLine(cx, cy - 6 + t, cx + 12, cy + 4 + t, SSD1306_WHITE);
        }
    }

    void drawClosedEye(int cx, int cy) {
        display_.fillRoundRect(cx - 12, cy - 2, 24, 4, 2, SSD1306_WHITE);
    }

    void drawBanner(const char *text) {
        display_.setTextSize(1);
        int16_t x1, y1;
        uint16_t tw, th;
        display_.getTextBounds(text, 0, 0, &x1, &y1, &tw, &th);
        int x = max(0, (OLED_WIDTH - (int)tw) / 2);
        display_.setCursor(x, 54);
        display_.print(text);
    }
};
