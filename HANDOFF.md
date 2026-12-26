# QuadPod Companion ("Buddy") — Project Handoff

**Last Updated:** 2026-12-26  
**Local Project Folder:** `c:\Users\moham\OneDrive\Documents\QuadPod Companion`  
**GitHub Repository:** `https://github.com/Psynotch/quadpod-companion` (`branch: main`, synced through `142c274`)  
*(Note: The companion workspace folder `c:\Users\moham\OneDrive\Documents\Cam Turrent` holds the earlier `Psynotch/ai-laser-turret` project and serves as the terminal startup directory in the original session.)*

---

## 1. Current Project Status Snapshot

### What Is Done & Verified
- **ESP32 Firmware Flashed & Serial-Verified on New Board (`COM11`):**
  - Active ESP32 chip: **`ESP32-D0WDQ6 (revision v1.0)`**, `4MB` SPI flash (`Manufacturer: d8`, `Device: 4016`, status `0x0200` unlocked), **`MAC: 7c:9e:bd:61:1d:fc`**. *(Previous ESP32 `ec:94:cb:49:ae:04` had flash write-protect bit `CMP = 0x4200` cleared via `esptool`, then was replaced with `7c:9e:bd:61:1d:fc`.)*
  - Firmware binary: **`1,021,479 bytes` (`77%` flash)**, **`49,288 bytes` (`15%` RAM)**.
  - Verified live boot log on `COM11`:
    - `SSD1306 OLED not detected; continuing without display`
    - `Wi-Fi Hotspot 'QuadPod-Buddy' ready: http://192.168.4.1`
    - `Web Controller HTTP server started on port 80`
    - `QuadPod ESP32 Robust 12-DOF Ready (servos idle until command)`
  - Verified live Serial commands on `COM11`: `PING` → `PONG`, `CAL` → `OK`, `R` → `OK`.
- **ESP32 Active Web Controller (`web_controller.h`):**
  - Mobile-friendly dark UI served from ESP32 at `http://192.168.4.1` (`QuadPod-Buddy` / `buddy1234`, or home router IP if `WIFI_SSID` / `WIFI_PASS` are configured).
  - Supports **Hold-to-Walk (Active)** (`pointerdown` → 25 steps, release → `STOP` settling back to `stand()`), **2-step tap mode**, speed slider (`0.5x–1.8x`), tricks (`Stand`, `Sit`, `Wave`, `Shake`, `Dance`, `Demo`), OLED mood buttons (`Idle`, `Happy`, `Listen`, `Speak` + text banner), `90° Cal`, `Sleep / Off`, and `Ping`.
- **Python Brain & Tests:**
  - `python -m unittest discover -s tests -v`: **9 / 9 tests pass** (`0.021s`).
  - *(Note: The current global Python environment printed `cannot import name 'genai' from 'google'` and `No face detector backend available in this OpenCV build`—run `pip install -r requirements.txt` before launching `main.py` with camera/Gemini.)*

### What Still Needs Hardware Verification
1. **Live single-servo & full-leg bench test** on the new ESP32 (`7c:9e:bd:61:1d:fc`) over buck power (`S:<ch>:20` → `S:<ch>:90` → `S:1:160` and `QuadPod-Buddy` browser UI).
2. **Mechanical print-to-servo fit:** Existing SG90-sized 3D-printed pockets are slightly short for the longer **MG90S** servo bodies (`1–3 mm` longer); user also has **TowerPro SG90 9g** (`180°` positional) servos and explored **MG996R** quadruped options.
3. **90° horn calibration & full walking test** with horns installed *after* `90° Cal`.
4. **SSD1306 OLED hookup** on `GPIO 21` / `GPIO 22` (`0x3C`) and confirming `SSD1306 OLED ready on GPIO 21/22` at boot.
5. **PC AI Companion setup** (`pip install -r requirements.txt`, `GEMINI_API_KEY`, face enrollment, and `main.py`).

---

## 2. Hardware & Wiring Map

### Power Circuit (Parallel Distribution)
```text
Battery (7.4V–12.6V, e.g. 2S LiPo / 2× 18650)
   └──► Buck Converter (HY-P351, user-rated 6A) IN+ / IN-
           └── OUT+ tuned to 5.0V (4.9V–5.2V) ──┬──► All 12 Servo Red (+5V)
                                                ├──► 1000 µF 25V Cap (+ leg; striped - leg to OUT-)
                                                └──► ESP32 VIN (UNPLUG when USB is connected!)
           └── OUT- (Common GND) ───────────────┬──► All 12 Servo Brown/Black (GND)
                                                ├──► 1000 µF 25V Cap (- striped leg)
                                                └──► ESP32 GND (keep connected even on USB)
```

> **Safety Rule:** Always disconnect the `+5.0V` wire from ESP32 **`VIN`** whenever plugging the ESP32 into PC **USB**, while keeping **`GND`** connected.

### 12-DOF Servo Signal Pins (Active in Firmware, Config, and README)
| Leg | Channel | Joint | Function | ESP32 GPIO |
| --- | --- | --- | --- | --- |
| **Front-Right (FR)** | `0` | `fr_femur` | Up/down shoulder | `GPIO 13` |
| **Front-Right (FR)** | `1` | `fr_tibia` | Outer knee/foot | `GPIO 14` |
| **Front-Right (FR)** | `2` | `fr_coxa` | Body horizontal pivot | `GPIO 27` |
| **Rear-Right (RR)** | `3` | `rr_femur` | Up/down shoulder | `GPIO 26` |
| **Rear-Right (RR)** | `4` | `rr_tibia` | Outer knee/foot | `GPIO 25` |
| **Rear-Right (RR)** | `5` | `rr_coxa` | Body horizontal pivot | `GPIO 33` |
| **Front-Left (FL)** | `6` | `fl_femur` | Up/down shoulder | `GPIO 32` |
| **Front-Left (FL)** | `7` | `fl_tibia` | Outer knee/foot | `GPIO 18` |
| **Front-Left (FL)** | `8` | `fl_coxa` | Body horizontal pivot | `GPIO 19` |
| **Rear-Left (RL)** | `9` | `rl_femur` | Up/down shoulder | `GPIO 16` *(swapped with 23)* |
| **Rear-Left (RL)** | `10` | `rl_tibia` | Outer knee/foot | `GPIO 4` |
| **Rear-Left (RL)** | `11` | `rl_coxa` | Body horizontal pivot | `GPIO 23` *(swapped with 16)* |

### SSD1306 128×64 I2C OLED (`0x3C`)
| OLED Pin | ESP32 Pin |
| --- | --- |
| `VCC` | `3.3V` |
| `GND` | `GND` |
| `SDA` | `GPIO 21` |
| `SCL` | `GPIO 22` |

---

## 3. Firmware Architecture & Hardening Applied

Located in `firmware/esp32_quadpod/`:
- `esp32_quadpod.ino` — Dual-core FreeRTOS 12-DOF Regis Hsu IK engine + Serial/UDP/HTTP control.
- `oled_eyes.h` — Core 0 animated OLED eye moods (`IDLE`, `HAPPY`, `LISTEN`, `SPEAK`, `SLEEP`, `CALIBRATE`).
- `web_controller.h` — `PROGMEM` HTML/CSS/JS controller served by built-in `WebServer.h`.

### Key Fixes Already Implemented
1. **Wi-Fi SoftAP & LwIP Stability:** Initializes `WiFi.persistent(false)`, calls `WiFi.softAP(AP_SSID, AP_PASS)` directly (avoiding the `WiFi.mode(WIFI_AP)` `AP_STOP`/`AP_START` bounce in ESP32 Arduino core `3.3.4`), waits `350 ms`, caps TX power at `WIFI_POWER_15dBm`, and starts `web_server` + `udp` before touching servos.
2. **Non-Starving `ServoIK` Task:** Runs on Core 1 at priority `1` using `vTaskDelay(pdMS_TO_TICKS(20))` instead of `vTaskDelayUntil()`, preventing `loop()`/`handleClient()` starvation and post-detach catch-up bursts.
3. **Brownout-Safe Zero-Inrush Boot:** Servos stay **detached at boot (`0 mA`)** until the first `Stand`/`CAL`/`Move`/`A:`/`S:` command, then `attach_all_servos()` enables **one servo every `120 ms`** and immediately writes its target angle.
4. **Accurate I2C OLED Probe:** `oled_eyes.h` sets `Wire.setTimeOut(50)` and checks `Wire.beginTransmission(0x3C)` ACK before `display_.begin()`, cleanly skipping `OledTask` when no OLED is attached.
5. **ESP32 Flash Options (`d8:4016` 4MB SPI Flash):** Must compile/upload with `FlashMode=dio,FlashFreq=40` (`UploadSpeed=512000` works reliably; default `QIO/80MHz` fails). If any board reports MD5 mismatch with status `0x4200` (`CMP` bit set), clear via `esptool --port COM11 write-flash-status --non-volatile --bytes 2 0x0200`.

### Build & Flash Command Reference
- **Arduino CLI:** `C:\Users\moham\Downloads\arduino-cli_1.6.1_Windows_64bit\arduino-cli.exe` (`v1.6.1`)
- **Core & Libraries Installed:** `esp32:esp32@3.3.4`, `ESP32Servo@3.1.2`, `Adafruit SSD1306@2.5.16`, `Adafruit GFX Library@1.12.4`, `Adafruit BusIO@1.17.4`
- **Exact Compile + Upload Command:**
  ```powershell
  $cli = "C:\Users\moham\Downloads\arduino-cli_1.6.1_Windows_64bit\arduino-cli.exe"
  & $cli compile --upload -p COM11 --fqbn esp32:esp32:esp32:FlashMode=dio,FlashFreq=40,UploadSpeed=512000 "c:\Users\moham\OneDrive\Documents\QuadPod Companion\firmware\esp32_quadpod"
  ```

### Control Protocols (Case-Sensitive Commands)
- **Web Routes (`http://192.168.4.1`):**
  - `GET /` → Web controller UI
  - `GET /cmd?c=<STAND|SIT|FWD|BACK|LEFT|RIGHT|WAVE|SHAKE|DANCE|DEMO>&n=<count>`
  - `GET /raw?q=<PING|CAL|R|STOP|S:ch:deg|A:...|FACE:MOOD[:label]>` *(uppercase `S:`, `A:`, `FACE:` required; angles clamped `0–180`)*
  - `GET /speed?v=<0.4..2.0>`
- **UDP Port:** `4210` (accepts the same text commands as Serial).

---

## 4. Repository File Structure

- `main.py` — PC AI companion entry point (`--port COM11` or `--udp <ip>`, `--text` mode).
- `config.yaml` — Robot config (`dof: 12`, channel map `13,14,27, 26,25,33, 32,18,19, 16,4,23`, Regis Hsu geometry `55.0 / 77.5 / 27.5 mm`, vision/voice settings).
- `requirements.txt` — Python dependencies for OpenCV YuNet/SFace, Gemini, SpeechRecognition, pyttsx3, pyserial.
- `README.md` — Setup, wiring table, and usage documentation.
- `firmware/esp32_quadpod/` — `esp32_quadpod.ino`, `oled_eyes.h`, `web_controller.h`.
- `src/` — `config.py`, `servos.py`, `kinematics_12dof.py`, `gait.py`, `vision.py`, `voice.py`, `robot.py`.
- `scripts/` — `calibrate_servos.py`, `enroll_face.py`.
- `tests/test_quadpod.py` — 9 unit tests (`python -m unittest discover -s tests -v`).
- `cad/` — Earlier 8-DOF OpenSCAD drafts (`quadpod_8dof.scad`, `quadpod_8dof_mg996r.scad`, `README.md`) — unused for the current 12-DOF Regis Hsu build.
- `data/` — `faces/.gitkeep`, `models/face_detection_yunet_2023mar.onnx`.

---

## 5. Immediate Next Steps for Resuming

1. **Single-Servo Bench Verification (New ESP32):**
   - Disconnect USB (or unplug `VIN` if using USB), ensure **common `GND`** between Buck `OUT-` and ESP32 `GND`, power buck at `5.0V`.
   - Connect to `QuadPod-Buddy` (`buddy1234`) and test one tibia on `GPIO 14` (channel `1`):
     - `http://192.168.4.1/raw?q=S:1:20` *(wait ~1.5s)* → `S:1:90` → `S:1:160`.
   - If using `Stand`/`Sit`, remember tibia angle only shifts `~17°` (`34°` → `51°`), and `Wave`/`Shake` only move one front leg.
2. **Resolve Mechanical Print Fit & Calibrate Horns:**
   - Either trim tight pockets / reprint tight parts from Regis Hsu's Thingiverse **`MG90` version** (same `55.0 / 77.5 / 27.5 mm` IK geometry), or switch to a premade **MG996R** 12-DOF frame and update `LENGTH_A` / `LENGTH_B` / `LENGTH_C` in `esp32_quadpod.ino` and `config.yaml`.
   - Always remove servo horns, tap **`90° Cal`**, wait ~2s, then snap horns on in the `90°` neutral pose (coxa straight out, femur horizontal, tibia straight down).
3. **Wire OLED & Run PC Companion (Optional):**
   - Connect SSD1306 (`3.3V`, `GND`, `SDA=21`, `SCL=22`) and verify boot message `SSD1306 OLED ready on GPIO 21/22`.
   - Install Python packages (`pip install -r requirements.txt`), set `$env:GEMINI_API_KEY`, run `python scripts/enroll_face.py --name <Name> --count 5`, and launch `python main.py --port COM11` (or `--udp 192.168.4.1`).
