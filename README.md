# QuadPod Companion ("Buddy") — 12-DOF AI Spider Robot (ESP32 + OLED)

A friendly **12-DOF quadruped robot** with **animated SSD1306 OLED eyes**, **face recognition**, and a **Gemini-powered conversational voice assistant**, ported directly from **Regis Hsu's / SunFounder's Arduino Nano spider sketches** (`Legs.ino`, `Program1.ino`, `Program2.ino`) and hardened for **ESP32**.

---

## What Makes This ESP32 Port Robust

1. **Dual-Core FreeRTOS Engine (Replaces AVR `FlexiTimer2`):**
   - `ServoIK` task on **Core 1** runs Regis Hsu's 50 Hz (`20 ms`) straight-line Cartesian interpolation using a FreeRTOS mutex (no ISR race conditions and no Watchdog `while(1)` resets).
   - `OledTask` on **Core 0** animates blinking/happy/listening/speaking/sleeping eyes at ~18 FPS without adding any servo jitter.
2. **NaN / Domain Protection:** Guards division-by-zero in `set_site()` and clamps `acosf()` inputs inside `cartesian_to_polar()`.
3. **Brownout-Safe Staggered Attach:** Attaches servos one by one (`120 ms` apart) instead of spiking 12 motors simultaneously.
4. **Three Control Modes (All Built In):**
   - **ESP32 Active Web Controller (`http://192.168.4.1` or router IP):** Phone/laptop browser D-pad with **Hold-to-Walk**, speed slider, tricks (`Wave`, `Shake`, `Dance`), `90° Cal`, and live OLED eye mood buttons! Automatically creates a **`QuadPod-Buddy`** Wi-Fi hotspot (`buddy1234`) if no home Wi-Fi is configured.
   - **AI Companion Mode (PC + ESP32):** PC streams face-recognition greetings, Gemini voice replies, OLED mood faces (`FACE:HAPPY:Hi Owais!`), and 12-DOF angles over USB Serial or Wi-Fi UDP.
   - **Standalone / Serial Command Mode:** Accepts `CAL` (replaces `Legs.ino`), `CMD:STAND`, `CMD:SIT`, `CMD:FWD:5`, `CMD:BACK:5`, `CMD:LEFT:5`, `CMD:RIGHT:5`, `CMD:WAVE:3`, `CMD:SHAKE:3`, `CMD:DANCE:8`, `CMD:DEMO`, and `STOP`.

---

## Hardware & Wiring (ESP32 + 12× SG90 + SSD1306 OLED)

> [!CAUTION]
> **Power Warning:** Never power 12× SG90/MG90S servos from the ESP32 `5V`/`VIN` pin or USB port. Feed the servo power rail from a dedicated **5V 4A–5A UBEC** (or 2S LiPo + 5V 5A buck converter) and tie its **GND** to an ESP32 **GND** pin.

### 1. Servos (12 Strapping-Safe GPIOs)

| Channel | Joint | Leg | Nano Pin (Old) | ESP32 GPIO (New) |
| --- | --- | --- | --- | --- |
| `0` / `1` / `2` | `fr_femur` / `fr_tibia` / `fr_coxa` | Front-Right | `D2` / `D3` / `D4` | `GPIO 13` / `GPIO 14` / `GPIO 27` |
| `3` / `4` / `5` | `rr_femur` / `rr_tibia` / `rr_coxa` | Rear-Right | `D5` / `D6` / `D7` | `GPIO 26` / `GPIO 25` / `GPIO 33` |
| `6` / `7` / `8` | `fl_femur` / `fl_tibia` / `fl_coxa` | Front-Left | `D8` / `D9` / `D10` | `GPIO 32` / `GPIO 18` / `GPIO 19` |
| `9` / `10` / `11` | `rl_femur` / `rl_tibia` / `rl_coxa` | Rear-Left | `D11` / `D12` / `D13` | `GPIO 16` / `GPIO 4` / `GPIO 23` |

*(If using an ESP32-WROVER board with PSRAM, change `16` to `17` or `5` in `firmware/esp32_quadpod/esp32_quadpod.ino`.)*

### 2. SSD1306 128×64 I2C OLED (Optional Animated Eyes)

| OLED Pin | ESP32 Pin |
| --- | --- |
| `VCC` | `3.3V` |
| `GND` | `GND` |
| `SDA` | `GPIO 21` |
| `SCL` | `GPIO 22` |

*(If no OLED is connected yet, the firmware detects that cleanly and continues running without errors.)*

---

## Setup & Usage

### 1. Flash the ESP32 Firmware
1. Open [firmware/esp32_quadpod/esp32_quadpod.ino](firmware/esp32_quadpod/esp32_quadpod.ino) in **Arduino IDE** (keep `oled_eyes.h` and `web_controller.h` in the same folder).
2. Install these libraries from **Tools → Manage Libraries**:
   - **`ESP32Servo`** (by Kevin Harrington)
   - **`Adafruit SSD1306`**
   - **`Adafruit GFX Library`**
3. *(Optional)* Wi-Fi & the Active Web Controller are enabled by default (`#define ENABLE_WIFI 1`, `#define ENABLE_WEB_UI 1`)—connect to the **`QuadPod-Buddy`** hotspot (`buddy1234`) and open **`http://192.168.4.1`**, or edit `WIFI_SSID`/`WIFI_PASS` for your home router. Set `#define RUN_DEMO_IF_NO_PC 1` to run the standalone `Program1.ino` routine on boot.
4. Select your ESP32 Dev Module and upload.

### 2. Install Python Dependencies
```bash
pip install -r requirements.txt
```

### 3. Center All 12 Servos Before Attaching Horns
You can center servos **either** from Arduino Serial Monitor (`115200` baud → send `CAL`) **or** from Python:
```bash
python scripts/calibrate_servos.py --port COM3
```
Attach the horns in the `90°` assembly pose (coxa straight out, femur horizontal, tibia straight down).

### 4. Enroll Your Face & Launch Buddy
```powershell
$env:GEMINI_API_KEY="your-api-key-here"
python scripts/enroll_face.py --name Owais --count 5
python main.py --port COM3
# Or wireless Wi-Fi UDP:
python main.py --udp 192.168.1.50
```

### Voice Commands You Can Try
- *"Hey Buddy, say hello!"* / *"shake my hand!"* / *"do a dance!"*
- *"Hey Buddy, walk forward"* / *"step back"* / *"turn left"* / *"turn right"*
- *"Hey Buddy, sit down"* / *"stand up"* / *"do a happy wiggle!"*

---

## Running Unit Tests
```bash
python -m unittest discover -s tests -v
```

## License
MIT License — see [LICENSE](LICENSE).
