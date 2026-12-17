# QuadPod Companion ("Buddy") — 12-DOF / 8-DOF AI Spider Robot

A friendly **12-DOF / 8-DOF quadruped robot** with **face recognition** and a **Gemini-powered conversational voice assistant**, ready out of the box for **Regis Hsu's 12-DOF Instructables Spider Robot** (`SG90 / MG90S` × 12) driven by an **ESP32**!

Buddy recognizes enrolled faces by name, waves hello and wiggles when it sees you, gently turns toward faces when idle, and holds natural voice conversations while walking, turning, sitting, or waving on command.

---

## Architecture (ESP32 Body + PC AI Brain)

Because an **ESP32** cannot run full face recognition + speech recognition + Gemini AI locally, Buddy splits the workload cleanly:
1. **ESP32 Body Controller ([firmware/esp32_quadpod/esp32_quadpod.ino](firmware/esp32_quadpod/esp32_quadpod.ino)):**
   Drives all **12× SG90 / MG90S servos** directly via ESP32 hardware **LEDC PWM** (no PCA9685 needed!) and receives smooth 50 Hz frames over **USB Serial** or **wireless Wi-Fi UDP**.
2. **PC / Laptop AI Brain (`main.py`):**
   Runs **OpenCV YuNet + SFace** face recognition (using your PC webcam, USB camera, or an **ESP32-CAM** Wi-Fi stream), microphone STT + TTS, Gemini AI conversation, and **Regis Hsu's 12-DOF Inverse Kinematics** (`src/kinematics_12dof.py`: `length_a=55`, `length_b=77.5`, `length_c=27.5`).

---

## Hardware Bill of Materials (Regis Hsu 12-DOF + ESP32)

| Component | Qty | Notes |
| --- | --- | --- |
| **ESP32 DevKit** (30-pin / 38-pin) | 1 | Drives all 12 SG90s directly via LEDC PWM |
| **SG90 / MG90S Micro Servos** | 12 | 3 per leg (Femur, Tibia, Coxa) for Regis Hsu's 100%-scale prints *(MG996R will NOT fit stock prints)* |
| **5V 4A–5A UBEC / Power Supply** | 1 | **Critical:** Never power 12 SG90s from ESP32 USB/VIN! Power servos externally + share GND |
| **Camera** | 1 | PC/USB webcam OR **ESP32-CAM** streaming MJPEG over Wi-Fi |
| **Microphone + Speaker** | 1 | Laptop mic/speakers or USB headset |

> [!CAUTION]
> **Power Warning:** Never power 12 servos through an ESP32 `5V`/`VIN` pin or USB port. Connect a `5V 4A–5A` UBEC (or 2S LiPo + 5V 5A buck converter) directly to the servo `+` power rail and connect its **GND** to an ESP32 **GND** pin.

---

## ESP32 12-DOF Wiring Table (Strapping-Safe GPIOs)

| Channel | Joint | Leg | ESP32 GPIO |
| --- | --- | --- | --- |
| `0` / `1` / `2` | `fr_femur` / `fr_tibia` / `fr_coxa` | Front-Right | `13` / `14` / `27` |
| `3` / `4` / `5` | `rr_femur` / `rr_tibia` / `rr_coxa` | Rear-Right | `26` / `25` / `33` |
| `6` / `7` / `8` | `fl_femur` / `fl_tibia` / `fl_coxa` | Front-Left | `32` / `18` / `19` |
| `9` / `10` / `11` | `rl_femur` / `rl_tibia` / `rl_coxa` | Rear-Left | `21` / `22` / `23` |

*(Building an 8-DOF robot instead? Set `robot.dof: 8` in `config.yaml` and see `cad/quadpod_8dof.scad` or `cad/quadpod_8dof_mg996r.scad`.)*

---

## Setup & Assembly Workflow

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

### 4. Center All 12 Servos Before Attaching Horns!
```bash
python scripts/calibrate_servos.py --port COM3
```
At `90°` on every servo:
- **Coxa (`90°`)** points straight out sideways perpendicular to the leg bracket.
- **Femur (`90°`)** is horizontal.
- **Tibia (`90°`)** points straight down 90° from the femur (`-77.5 mm`).

Attach the horns in this exact pose, then press **Enter**. *(Any slight angle mismatch can be fine-tuned later via `trim_deg` in `config.yaml`.)*

### 5. Set Your Gemini API Key & Enroll Your Face
```powershell
$env:GEMINI_API_KEY="your-api-key-here"
python scripts/enroll_face.py --name Owais --count 5
```

### 6. Run Buddy!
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
