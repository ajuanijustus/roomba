import network
import socket
import time
from machine import Pin, PWM

# ==========================================
# 1. HARDWARE & PIN CONFIGURATION
# ==========================================
# Driver 1 (TC78H653FTG)
M1_IN1, M1_IN2 = 4, 5  # Back Wheel (270 deg)
M2_IN3, M2_IN4 = 6, 7  # Front-Right Wheel (30 deg)

# Driver 2 (MX1616H)
M3_IN1, M3_IN2 = 8, 9  # Front-Left Wheel (150 deg)

# Motor Polarity Calibration: Change 1 to -1 if a wheel spins backward
POLARITY = [1, 1, 1]

# Wi-Fi Access Point Credentials
WIFI_SSID = "Pixel_8856"
WIFI_PASS = "kkkkkkkj"  # Must be at least 8 characters


# ==========================================
# 2. MOTOR & KINEMATICS ENGINE
# ==========================================
class TTController:

  def __init__(self, in1_pin, in2_pin, freq=1000):
    self.pin1 = PWM(Pin(in1_pin), freq=freq)
    self.pin2 = PWM(Pin(in2_pin), freq=freq)
    self.stop()

  def set_speed(self, speed):
    speed = max(-1023, min(1023, int(speed)))
    if speed > 0:
      self.pin1.duty(speed)
      self.pin2.duty(0)
    elif speed < 0:
      self.pin1.duty(0)
      self.pin2.duty(abs(speed))
    else:
      self.stop()

  def stop(self):
    self.pin1.duty(0)
    self.pin2.duty(0)


motor1 = TTController(M1_IN1, M1_IN2)
motor2 = TTController(M2_IN3, M2_IN4)
motor3 = TTController(M3_IN1, M3_IN2)


def stop_all():
  motor1.stop()
  motor2.stop()
  motor3.stop()


def move_omni(vx, vy, omega, speed_pct):
  """
    Computes wheel speeds for a 3-wheel 120-degree holonomic chassis.
    vx: -1.0 (Left) to 1.0 (Right)
    vy: -1.0 (Backward) to 1.0 (Forward)
    omega: -1.0 (Rotate CCW) to 1.0 (Rotate CW)
    """
  # Inverse kinematics matrix for wheels at 270°, 30°, and 150°
  w1 = -vx + omega
  w2 = (0.5 * vx) - (0.866 * vy) + omega
  w3 = (0.5 * vx) + (0.866 * vy) + omega

  # Normalize velocities so no motor exceeds 100% PWM
  max_mag = max(abs(w1), abs(w2), abs(w3), 1.0)
  scale = (speed_pct / 100.0) * 1023.0 / max_mag

  motor1.set_speed(w1 * scale * POLARITY[0])
  motor2.set_speed(w2 * scale * POLARITY[1])
  motor3.set_speed(w3 * scale * POLARITY[2])


# ==========================================
# 3. EMBEDDED WEB INTERFACE (HTML/CSS/JS)
# ==========================================
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<title>OmniBot S3 Controller</title>
<style>
  body {
    font-family: system-ui, -apple-system, sans-serif;
    background: #121212;
    color: #f0f0f0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    min-height: 100vh;
    margin: 0;
    user-select: none;
    -webkit-user-select: none;
  }
  h2 { margin: 10px 0 5px; font-size: 1.3rem; letter-spacing: 1px; }
  .status { font-size: 0.85rem; color: #4caf50; margin-bottom: 15px; }
  .pad {
    display: grid;
    grid-template-columns: repeat(3, 82px);
    grid-template-rows: repeat(3, 82px);
    gap: 10px;
    margin-bottom: 20px;
  }
  button {
    background: #252525;
    color: #fff;
    border: 2px solid #383838;
    border-radius: 14px;
    font-size: 1.2rem;
    font-weight: bold;
    cursor: pointer;
    touch-action: manipulation;
    transition: background 0.1s, transform 0.05s;
  }
  button:active, button.active {
    background: #007bff;
    border-color: #339aff;
    transform: scale(0.95);
  }
  .stop-btn {
    background: #b71c1c;
    border-color: #e53935;
    font-size: 1rem;
  }
  .stop-btn:active { background: #ff1744; }
  .rot-row {
    display: flex;
    gap: 15px;
    margin-bottom: 20px;
  }
  .rot-btn {
    width: 130px;
    height: 55px;
    font-size: 1rem;
    background: #1e293b;
    border-color: #334155;
  }
  .slider-box {
    width: 266px;
    background: #1e1e1e;
    padding: 12px 16px;
    border-radius: 12px;
    text-align: center;
    margin-bottom: 18px;
  }
  input[type=range] { width: 100%; margin-top: 8px; }
  .test-row {
    display: flex;
    gap: 8px;
  }
  .test-btn {
    padding: 8px 12px;
    font-size: 0.8rem;
    background: #2a2a2a;
  }
</style>
</head>
<body>
  <h2>OMNIBOT S3</h2>
  <div class="status" id="status">Connected</div>

  <div class="pad">
    <button onmousedown="go(-0.7,0.7,0)" onmouseup="stop()" ontouchstart="go(-0.7,0.7,0,event)" ontouchend="stop(event)">&#8598;</button>
    <button onmousedown="go(0,1,0)" onmouseup="stop()" ontouchstart="go(0,1,0,event)" ontouchend="stop(event)">&#8593;</button>
    <button onmousedown="go(0.7,0.7,0)" onmouseup="stop()" ontouchstart="go(0.7,0.7,0,event)" ontouchend="stop(event)">&#8599;</button>

    <button onmousedown="go(-1,0,0)" onmouseup="stop()" ontouchstart="go(-1,0,0,event)" ontouchend="stop(event)">&#8592;</button>
    <button class="stop-btn" onclick="stop()">STOP</button>
    <button onmousedown="go(1,0,0)" onmouseup="stop()" ontouchstart="go(1,0,0,event)" ontouchend="stop(event)">&#8594;</button>

    <button onmousedown="go(-0.7,-0.7,0)" onmouseup="stop()" ontouchstart="go(-0.7,-0.7,0,event)" ontouchend="stop(event)">&#8601;</button>
    <button onmousedown="go(0,-1,0)" onmouseup="stop()" ontouchstart="go(0,-1,0,event)" ontouchend="stop(event)">&#8595;</button>
    <button onmousedown="go(0.7,-0.7,0)" onmouseup="stop()" ontouchstart="go(0.7,-0.7,0,event)" ontouchend="stop(event)">&#8600;</button>
  </div>

  <div class="rot-row">
    <button class="rot-btn" onmousedown="go(0,0,-1)" onmouseup="stop()" ontouchstart="go(0,0,-1,event)" ontouchend="stop(event)">&#8634; Spin L</button>
    <button class="rot-btn" onmousedown="go(0,0,1)" onmouseup="stop()" ontouchstart="go(0,0,1,event)" ontouchend="stop(event)">Spin R &#8635;</button>
  </div>

  <div class="slider-box">
    <label>Max Speed: <span id="spdVal">80</span>%</label>
    <input type="range" id="spd" min="30" max="100" value="80" oninput="document.getElementById('spdVal').innerText=this.value">
  </div>

  <div class="test-row">
    <button class="test-btn" onmousedown="testM(1)" onmouseup="stop()" ontouchstart="testM(1,event)" ontouchend="stop(event)">Test M1</button>
    <button class="test-btn" onmousedown="testM(2)" onmouseup="stop()" ontouchstart="testM(2,event)" ontouchend="stop(event)">Test M2</button>
    <button class="test-btn" onmousedown="testM(3)" onmouseup="stop()" ontouchstart="testM(3,event)" ontouchend="stop(event)">Test M3</button>
  </div>

<script>
  function go(vx, vy, w, e) {
    if (e) e.preventDefault();
    const spd = document.getElementById('spd').value;
    document.getElementById('status').innerText = `Moving (vx:${vx}, vy:${vy}, w:${w})`;
    fetch(`/cmd?vx=${vx}&vy=${vy}&w=${w}&spd=${spd}`).catch(()=>{});
  }
  function testM(m, e) {
    if (e) e.preventDefault();
    const spd = document.getElementById('spd').value;
    document.getElementById('status').innerText = `Testing Motor ${m}`;
    fetch(`/test?m=${m}&spd=${spd}`).catch(()=>{});
  }
  function stop(e) {
    if (e) e.preventDefault();
    document.getElementById('status').innerText = 'Stopped';
    fetch('/stop').catch(()=>{});
  }
</script>
</body>
</html>
"""


# ==========================================
# 4. WI-FI ACCESS POINT & HTTP SERVER
# ==========================================
def start_ap():
  ap = network.WLAN(network.AP_IF)
  ap.active(True)
  ap.config(essid=WIFI_SSID, password=WIFI_PASS, authmode=network.AUTH_WPA_WPA2_PSK)
  while not ap.active():
    time.sleep(0.1)
  print("Wi-Fi AP Active!")
  print("Network:", WIFI_SSID, "| Password:", WIFI_PASS)
  print("Open browser at: http://" + ap.ifconfig()[0])


def parse_params(path):
  params = {}
  if "?" in path:
    query = path.split("?", 1)[1]
    for pair in query.split("&"):
      if "=" in pair:
        k, v = pair.split("=", 1)
        params[k] = v
  return params


def run_server():
  start_ap()
  s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
  s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
  s.bind(("", 80))
  s.listen(5)

  try:
    while True:
      conn, addr = s.accept()
      try:
        request = conn.recv(1024).decode("utf-8")
        if not request:
          continue

        first_line = request.split("\r\n")[0]
        path = first_line.split(" ")[1]

        if path.startswith("/cmd"):
          p = parse_params(path)
          vx = float(p.get("vx", 0))
          vy = float(p.get("vy", 0))
          w = float(p.get("w", 0))
          spd = float(p.get("spd", 80))
          move_omni(vx, vy, w, spd)
          conn.send("HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\nOK")

        elif path.startswith("/test"):
          p = parse_params(path)
          m = int(p.get("m", 0))
          pwm_val = int((float(p.get("spd", 80)) / 100.0) * 1023)
          stop_all()
          if m == 1:
            motor1.set_speed(pwm_val * POLARITY[0])
          elif m == 2:
            motor2.set_speed(pwm_val * POLARITY[1])
          elif m == 3:
            motor3.set_speed(pwm_val * POLARITY[2])
          conn.send("HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\nOK")

        elif path.startswith("/stop"):
          stop_all()
          conn.send("HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\nSTOPPED")

        else:
          conn.send("HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n")
          conn.sendall(HTML_PAGE)

      except Exception as e:
        print("Request error:", e)
      finally:
        conn.close()

  except KeyboardInterrupt:
    stop_all()
    s.close()
    print("Server stopped safely.")


# Start the robot controller
run_server()
