# QuadPod Companion ("Buddy") — 8-DOF AI Spider Robot

A friendly **8-DOF quadruped robot** with **face recognition** and a **Gemini-powered conversational voice assistant**, supporting **ESP32 + MG996R** (recommended high-torque wireless/USB setup) as well as **Raspberry Pi + SG90**.

Buddy recognizes enrolled faces by name, waves hello and wiggles when it sees you, gently turns toward faces when idle, and holds natural voice conversations while walking, turning, sitting, or waving on command!

---

## Architecture for ESP32 + MG996R (Recommended)

Because an **ESP32** cannot run full face recognition + speech recognition + Gemini AI locally, Buddy splits the workload cleanly:
1. **ESP32 Body Controller ([firmware/esp32_quadpod/esp32_quadpod.ino](firmware/esp32_quadpod/esp32_quadpod.ino)):**
   Drives all **8× MG996R servos** directly via hardware **LEDC PWM** (no PCA9685 needed!) and receives smooth 50 Hz frames over **USB Serial** or **wireless Wi-Fi UDP**.
2. **PC / Laptop AI Brain (`main.py`):**
   Runs **OpenCV YuNet + SFace** face recognition (using your PC webcam, USB camera, or an **ESP32-CAM** Wi-Fi stream), microphone STT + TTS, Gemini AI conversation, and the **8-DOF static crawl gait engine**.

---

## Hardware Bill of Materials (ESP32 + MG996R)

| Component | Qty | Notes |
| --- | --- | --- |
| **ESP32 DevKit** (30-pin / 38-pin) | 1 | Drives all 8 MG996Rs directly via LEDC PWM |
| **MG996R Servos** | 8 | 4× Hip + 4× Knee + 20 mm round/cross horns |
| **2S 7.4V LiPo + 5V/6V 10A UBEC** | 1 | **Critical:** 8× MG996Rs draw `3–8A` spikes! Do NOT power from ESP32 USB/VIN |
| **Camera** | 1 | PC/USB webcam OR **ESP32-CAM** streaming MJPEG over Wi-Fi |
| **Microphone + Speaker** | 1 | Laptop mic/speakers or USB headset |

> [!CAUTION]
> **MG996R Power Warning:** Never power 8× MG996R servos through an ESP32 `5V`/`VIN` pin or USB port. Connect the external `5V–6V` (`10A` UBEC or dual `5A` buck converters) directly to the servo power rail and tie its **GND** to an ESP32 **GND** pin.

---

## ESP32 Wiring Table (Strapping-Safe GPIOs)

| Channel | Joint | ESP32 GPIO | Notes |
| --- | --- | --- | --- |
| `0` | `fl_hip` | `GPIO 13` | Front-Left Hip |
| `1` | `fl_knee` | `GPIO 14` | Front-Left Knee |
| `2` | `fr_hip` | `GPIO 27` | Front-Right Hip |
| `3` | `fr_knee` | `GPIO 26` | Front-Right Knee |
| `4` | `rl_hip` | `GPIO 25` | Rear-Left Hip |
| `5` | `rl_knee` | `GPIO 33` | Rear-Left Knee |
| `6` | `rr_hip` | `GPIO 32` | Rear-Right Hip |
| `7` | `rr_knee` | `GPIO 18` | Rear-Right Knee |

---

## Setup & Installation

### 1. Clone the repository
```bash
git clone https://github.com/Psynotch/quadpod-companion.git
cd quadpod-companion
```

### 2. Flash the ESP32 Servo Firmware
1. Open [firmware/esp32_quadpod/esp32_quadpod.ino](firmware/esp32_quadpod/esp32_quadpod.ino) in **Arduino IDE**.
2. Install **`ESP32Servo`** (by Kevin Harrington) from **Tools → Manage Libraries**.
3. *(Optional Wireless Mode)* Set `#define ENABLE_WIFI 1` and fill in your `WIFI_SSID` / `WIFI_PASS`; check Serial Monitor at `115200` baud for its IP address.
4. Select your ESP32 board & COM port and click **Upload**.

### 3. Install Python Dependencies on Your PC
```bash
pip install -r requirements.txt
```
*(Named face recognition uses OpenCV **YuNet + SFace** out of the box—no `dlib` or `cmake` compilation needed!)*

### 4. Set Your Gemini API Key
```powershell
$env:GEMINI_API_KEY="your-api-key-here"
```
*(Without `GEMINI_API_KEY`, Buddy falls back to an offline rule-based chat & movement brain.)*

---

## Assembly & Usage Workflow

### Step 1: Print the 3D Parts
Use **[cad/quadpod_8dof_mg996r.scad](cad/quadpod_8dof_mg996r.scad)** for MG996R + ESP32 (or `cad/quadpod_8dof.scad` for SG90 + Raspberry Pi). See [cad/README.md](cad/README.md).

### Step 2: Center All 8 Servos Before Attaching Horns
```bash
python scripts/calibrate_servos.py --port COM3
# Or wirelessly: python scripts/calibrate_servos.py --udp 192.168.1.50
```
This commands all 8 MG996Rs to `90°` so you can attach the 20 mm horns squarely.

### Step 3: Enroll Your Face
```bash
python scripts/enroll_face.py --name Owais --count 5
```

### Step 4: Run Buddy!
```bash
# Auto-detect ESP32 over USB Serial + Mic + Webcam
python main.py

# Explicit COM port or Wireless Wi-Fi UDP
python main.py --port COM3
python main.py --udp 192.168.1.50

# With an ESP32-CAM Wi-Fi video stream
python main.py --udp 192.168.1.50 --camera http://192.168.1.51:81/stream

# Simulation / keyboard chat without hardware
python main.py --mock --text
```

### Voice Commands You Can Try
- *"Hey Buddy, say hello!"* → Waves front-right leg and greets you
- *"Hey Buddy, walk forward"* / *"step back"* / *"turn left"* / *"turn right"*
- *"Hey Buddy, sit down"* / *"stand up"* / *"do a happy wiggle!"*
- Ask any question (*"Hey Buddy, tell me a space fact!"*) and Buddy chats naturally using Gemini.

---

## Running Unit Tests
```bash
python -m unittest discover -s tests -v
```

## License
MIT License — see [LICENSE](LICENSE).
