# QuadPod Companion ("Buddy") — 8-DOF AI Spider Robot

A friendly **8-DOF quadruped robot** powered by **Raspberry Pi**, **8× SG90 servos + PCA9685 PWM driver**, **face recognition** (fisheye RPi camera), and a **Gemini-powered conversational voice assistant**.

Buddy recognizes people you enroll by name, waves hello and wiggles happily when it sees you, gently turns to look at faces when idle, and holds real conversations while walking, turning, sitting, or waving on command!

---

## Why 8-DOF + PCA9685 for SG90 Servos?

SG90 micro servos have modest torque (`~1.8 kg·cm`). To make an SG90 quadruped walk reliably:
1. **8-DOF Static Crawl Gait:** Only **1 leg lifts at a time** (`FL → RR → FR → RL`) so 3 legs always support the body.
2. **Short `44 mm` Tibias:** Minimizes lever arm load on the knee SG90s.
3. **PCA9685 16-Channel I2C PWM Board:** Eliminates Raspberry Pi GPIO jitter and drives all 8 servos over just 2 pins (`SDA`, `SCL`).
4. **External 5V 4A–5A Power:** Never power 8 servos from the Raspberry Pi 5V pin! Power the PCA9685 `V+` terminal from a dedicated 5V 5A BEC / wall supply (with shared **GND** to the Pi).

---

## Hardware Bill of Materials (BOM)

| Component | Qty | Notes |
| --- | --- | --- |
| **Raspberry Pi** (Pi 4 / Pi 5 / Pi Zero 2 W) | 1 | Pi 4 recommended for smooth vision + voice |
| **SG90 Micro Servos** | 8 | 4× Hip Yaw + 4× Knee Pitch *(MG90S is a drop-in metal-gear upgrade)* |
| **PCA9685 16-Ch I2C PWM Driver** | 1 | Connects to Pi `GPIO 2 (SDA)` & `GPIO 3 (SCL)` |
| **Fisheye Raspberry Pi Camera** | 1 | Connects to Pi CSI port |
| **USB Microphone + Speaker** | 1 | Any plug-and-play USB mic & mini speaker |
| **5V 5A UBEC / Power Supply** | 1 | Dedicated power for servos (`V+`) + shared GND |

---

## Wiring Summary

| PCA9685 Channel | Joint | Notes |
| --- | --- | --- |
| `0` / `1` | Front-Left Hip / Knee | `fl_hip` / `fl_knee` |
| `2` / `3` | Front-Right Hip / Knee | `fr_hip` / `fr_knee` |
| `4` / `5` | Rear-Left Hip / Knee | `rl_hip` / `rl_knee` |
| `6` / `7` | Rear-Right Hip / Knee | `rr_hip` / `rr_knee` |

- **PCA9685 → Raspberry Pi:** `VCC → 3.3V`, `GND → GND`, `SDA → GPIO 2 (Pin 3)`, `SCL → GPIO 3 (Pin 5)`
- **Servo Power:** External `5V 4–5A` supply → PCA9685 `V+` screw terminal + shared `GND`

---

## Setup & Installation

### 1. Clone the repository
```bash
git clone https://github.com/Psynotch/quadpod-companion.git
cd quadpod-companion
```

### 2. Enable I2C & install OS audio/vision deps on Raspberry Pi
```bash
sudo raspi-config   # Interface Options -> I2C -> Enable
sudo apt update
sudo apt install -y python3-pip python3-opencv portaudio19-dev espeak mpg123 i2c-tools
i2cdetect -y 1      # Should show 0x40 for PCA9685
```

### 3. Install Python dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
*(Named face recognition uses OpenCV **YuNet + SFace** out of the box—no `dlib`/`cmake` compilation required! Optional `face_recognition` and OpenCV Haar cascades are also supported as fallbacks.)*

### 4. Set your Gemini API key
```bash
export GEMINI_API_KEY="your-api-key-here"
```
*(Without `GEMINI_API_KEY`, Buddy automatically runs an offline rule-based voice/action brain so you can still test movements and commands.)*

---

## Assembly & Usage Workflow

### Step 1: Print the 3D Parts
See [cad/README.md](cad/README.md) and [cad/quadpod_8dof.scad](cad/quadpod_8dof.scad).

### Step 2: Center All 8 Servos Before Attaching Horns
```bash
python scripts/calibrate_servos.py
```
This commands all 8 channels to `90°` so you can snap the legs on squarely before running any gait.

### Step 3: Enroll Your Face
```bash
python scripts/enroll_face.py --name Owais --count 5
```

### Step 4: Run Buddy!
```bash
# Full Raspberry Pi mode (Camera + Mic + Speaker + PCA9685)
python main.py

# Headless over SSH
python main.py --headless

# Test on PC without hardware (Mock servos + keyboard chat + webcam)
python main.py --mock --text
```

### Voice Commands You Can Try
- *"Hey Buddy, say hello!"* → Waves front-right leg and greets you
- *"Hey Buddy, walk forward"* / *"step back"* / *"turn left"* / *"turn right"*
- *"Hey Buddy, sit down"* / *"stand up"* / *"do a happy wiggle!"*
- Ask any normal question (*"Hey Buddy, tell me a fun space fact!"*) and Buddy chats naturally using Gemini.

---

## Running Unit Tests
```bash
python -m unittest discover -s tests -v
```

## License
MIT License — see [LICENSE](LICENSE).
