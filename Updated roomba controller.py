import network
import socket
import time
from machine import Pin, PWM

# =====================================================================
# ROOMBA - 3-wheel omni (kiwi) drive, Wi-Fi controller (MicroPython)
# =====================================================================
# Robot frame (same as the CAD):  +x = FRONT (kill switch at 0 deg),
#                                 +y = LEFT,  angles counter-clockwise from the front.
#
#                 FRONT (0 deg)
#        front-left      front-right
#        wheel 60 deg    wheel 300 deg
#               \          /
#                \        /
#                 [ robot ]
#                     |
#              back wheel 180 deg
#
# Each wheel's axle points out from the centre; its rollers let it slide sideways.
# Positive wheel speed = the wheel pushes the robot COUNTER-CLOCKWISE round its centre.

# ==========================================
# 1. HARDWARE & PIN CONFIGURATION
# ==========================================
# Driver 1 (TC78H653FTG)
M_BACK_IN1, M_BACK_IN2 = 4, 5     # back wheel        (180 deg)
M_FR_IN1, M_FR_IN2 = 6, 7         # front-right wheel (300 deg)
# Driver 2 (MX1616H)
M_FL_IN1, M_FL_IN2 = 8, 9         # front-left wheel  (60 deg)

# Wheel angles in the robot frame (degrees). Must match the order of the motors below.
WHEEL_ANGLES = (180.0, 300.0, 60.0)   # back, front-right, front-left

# Motor polarity: run "Test" for each wheel. Every wheel should spin so it pushes the robot
# COUNTER-CLOCKWISE (seen from above). If one goes the other way, change its 1 to -1.
POLARITY = [1, 1, 1]                  # back, front-right, front-left

# Upside-down handling. Roomba drives either way up; when it is flipped over, left/right and
# the spin direction swap. Press FLIPPED on the web page when it lands upside down.

# ==========================================
# Wi-Fi MODE
# ==========================================
# "AP"  -> the robot creates its OWN Wi-Fi network.
#          Join "Roomba_S3" on the laptop/phone, then open http://192.168.4.1
# "STA" -> the robot joins an existing network (e.g. a phone hotspot).
WIFI_MODE = "AP"

AP_SSID = "Roomba_S3"         # must NOT match your phone hotspot's name
AP_PASS = "omnibot123"        # >= 8 characters

STA_SSID = "Pixel_8856"       # your phone hotspot
STA_PASS = "kkkkkkkj"

# Motors stop if no command arrives within this time (lost Wi-Fi, finger off a button, tab closed)
WATCHDOG_MS = 500


# ==========================================
# 2. MOTOR & KINEMATICS ENGINE
# ==========================================
class TTController:

  def __init__(self, in1_pin, in2_pin, freq=1000):
    self.pin1 = PWM(Pin(in1_pin), freq=freq)
    self.pin2 = PWM(Pin(in2_pin), freq=freq)
    self.stop()

  def set_speed(self, speed):
    # speed: -1023 .. 1023  (mapped onto duty_u16 0..65535)
    speed = max(-1023, min(1023, int(speed)))
    duty = abs(speed) * 64
    if speed > 0:
      self.pin1.duty_u16(duty)
      self.pin2.duty_u16(0)
    elif speed < 0:
      self.pin1.duty_u16(0)
      self.pin2.duty_u16(duty)
    else:
      self.stop()

  def stop(self):
    self.pin1.duty_u16(0)
    self.pin2.duty_u16(0)


motors = [TTController(M_BACK_IN1, M_BACK_IN2),   # 180 deg
          TTController(M_FR_IN1, M_FR_IN2),       # 300 deg
          TTController(M_FL_IN1, M_FL_IN2)]       # 60 deg

# Precompute each wheel's push direction (the counter-clockwise tangent at its angle)
import math
_TANGENT = [(-math.sin(math.radians(a)), math.cos(math.radians(a))) for a in WHEEL_ANGLES]

state = {"moving": False, "last_cmd": time.ticks_ms(), "flipped": False}


def stop_all():
  for m in motors:
    m.stop()


def drive(forward, left, spin, speed_pct):
  """
  Drive the robot in its own frame.
    forward: -1.0 (backward) .. 1.0 (forward)
    left:    -1.0 (right)    .. 1.0 (left)
    spin:    -1.0 (clockwise).. 1.0 (counter-clockwise), seen from above
    speed_pct: 0..100, the speed of the fastest wheel
  """
  speed_pct = max(0.0, min(100.0, speed_pct))
  if state["flipped"]:
    # Upside down: the robot's left and right swap, and so does the spin direction.
    left, spin = -left, -spin

  # Inverse kinematics: wheel speed = (robot velocity . wheel push direction) + spin
  w = [tx * forward + ty * left + spin for (tx, ty) in _TANGENT]

  # Scale so the fastest wheel runs at speed_pct - full speed in EVERY direction
  max_mag = max(abs(v) for v in w)
  if max_mag < 1e-6:
    stop_all()
    return
  scale = (speed_pct / 100.0) * 1023.0 / max_mag
  for m, v, pol in zip(motors, w, POLARITY):
    m.set_speed(v * scale * pol)


# Named moves: (forward, left, spin). Diagonals use 0.707 so they're the same speed as straight moves.
D = 0.707
MOVES = {
  "F":  (1, 0, 0),   "B":  (-1, 0, 0),
  "L":  (0, 1, 0),   "R":  (0, -1, 0),
  "FL": (D, D, 0),   "FR": (D, -D, 0),
  "BL": (-D, D, 0),  "BR": (-D, -D, 0),
  "SL": (0, 0, 1),   "SR": (0, 0, -1),     # spin left (CCW) / spin right (CW) on the spot
}


# ==========================================
# 3. EMBEDDED WEB INTERFACE (HTML/CSS/JS)
# ==========================================
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<title>Roomba Controller</title>
<link rel="icon" href="data:,">
<style>
  body {
    font-family: system-ui, -apple-system, sans-serif;
    background: #121212; color: #f0f0f0;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    min-height: 100vh; margin: 0;
    user-select: none; -webkit-user-select: none;
  }
  h2 { margin: 10px 0 5px; font-size: 1.3rem; letter-spacing: 1px; }
  .status { font-size: 0.85rem; color: #4caf50; margin-bottom: 15px; min-height: 1em; }
  .status.err { color: #ff5252; }
  .pad {
    display: grid;
    grid-template-columns: repeat(3, 82px);
    grid-template-rows: repeat(3, 82px);
    gap: 10px; margin-bottom: 20px;
  }
  button {
    background: #252525; color: #fff;
    border: 2px solid #383838; border-radius: 14px;
    font-size: 1.2rem; font-weight: bold; cursor: pointer;
    touch-action: none;
    transition: background 0.1s, transform 0.05s;
  }
  button.active { background: #007bff; border-color: #339aff; transform: scale(0.95); }
  .stop-btn { background: #b71c1c; border-color: #e53935; font-size: 1rem; }
  .stop-btn:active { background: #ff1744; }
  .rot-row { display: flex; gap: 15px; margin-bottom: 20px; }
  .rot-btn { width: 130px; height: 55px; font-size: 1rem; background: #1e293b; border-color: #334155; }
  .slider-box {
    width: 266px; background: #1e1e1e; padding: 12px 16px;
    border-radius: 12px; text-align: center; margin-bottom: 18px;
  }
  input[type=range] { width: 100%; margin-top: 8px; }
  .test-row { display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; }
  .test-btn { padding: 8px 12px; font-size: 0.8rem; background: #2a2a2a; }
  .flip-btn { padding: 8px 12px; font-size: 0.8rem; background: #3b2a12; border-color: #7a5a20; }
  .flip-btn.on { background: #ff9800; color: #000; }
  .keys { font-size: 0.75rem; color: #888; margin-top: 10px; text-align: center; }
</style>
</head>
<body>
  <h2>ROOMBA</h2>
  <div class="status" id="status">Connected</div>

  <div class="pad">
    <button data-move="FL">&#8598;</button>
    <button data-move="F">&#8593;</button>
    <button data-move="FR">&#8599;</button>

    <button data-move="L">&#8592;</button>
    <button class="stop-btn" id="stopBtn">STOP</button>
    <button data-move="R">&#8594;</button>

    <button data-move="BL">&#8601;</button>
    <button data-move="B">&#8595;</button>
    <button data-move="BR">&#8600;</button>
  </div>

  <div class="rot-row">
    <button class="rot-btn" data-move="SL">&#8634; Spin L</button>
    <button class="rot-btn" data-move="SR">Spin R &#8635;</button>
  </div>

  <div class="slider-box">
    <label>Max Speed: <span id="spdVal">80</span>%</label>
    <input type="range" id="spd" min="30" max="100" value="80"
      oninput="document.getElementById('spdVal').innerText=this.value">
  </div>

  <div class="test-row">
    <button class="test-btn" data-test="1">Test BACK</button>
    <button class="test-btn" data-test="2">Test FRONT-R</button>
    <button class="test-btn" data-test="3">Test FRONT-L</button>
    <button class="flip-btn" id="flipBtn">FLIPPED: off</button>
  </div>
  <div class="keys">Keyboard: W A S D move &middot; Q E diagonals forward &middot; Z C diagonals back &middot; J L spin &middot; Space stop</div>

<script>
  const statusEl = document.getElementById('status');
  const flipBtn = document.getElementById('flipBtn');
  let timer = null, current = null, activeBtn = null, inFlight = false;

  function spd() { return document.getElementById('spd').value; }
  function setStatus(t, err) { statusEl.innerText = t; statusEl.className = err ? 'status err' : 'status'; }

  function send(url) {
    if (inFlight) return;            // don't pile requests onto the single-threaded server
    inFlight = true;
    fetch(url, {cache: 'no-store'})
      .then(r => r.text())
      .then(t => { if (current) setStatus('Moving'); showFlip(t); })
      .catch(() => setStatus('Robot not reachable', true))
      .finally(() => { inFlight = false; });
  }

  function showFlip(t) {
    if (t === 'OK F') { flipBtn.classList.add('on'); flipBtn.innerText = 'FLIPPED: on'; }
    else if (t === 'OK U') { flipBtn.classList.remove('on'); flipBtn.innerText = 'FLIPPED: off'; }
  }

  function start(url, btn) {
    halt(false);
    current = url;
    activeBtn = btn; if (btn) btn.classList.add('active');
    const tick = () => send(current + '&spd=' + spd());
    tick();
    timer = setInterval(tick, 150);  // keep-alive for the robot's watchdog
  }

  function halt(sendStop = true) {
    if (timer) { clearInterval(timer); timer = null; }
    current = null;
    if (activeBtn) { activeBtn.classList.remove('active'); activeBtn = null; }
    if (sendStop) {
      setStatus('Stopped');
      fetch('/stop', {cache: 'no-store'}).catch(() => setStatus('Robot not reachable', true));
    }
  }

  function urlFor(btn) {
    return btn.dataset.move ? '/move?d=' + btn.dataset.move : '/test?m=' + btn.dataset.test;
  }

  document.querySelectorAll('button[data-move], button[data-test]').forEach(btn => {
    btn.addEventListener('pointerdown', e => { e.preventDefault(); btn.setPointerCapture(e.pointerId); start(urlFor(btn), btn); });
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(ev =>
      btn.addEventListener(ev, () => { if (activeBtn === btn) halt(); }));
  });
  document.getElementById('stopBtn').addEventListener('pointerdown', e => { e.preventDefault(); halt(); });
  flipBtn.addEventListener('click', () => {
    fetch('/flip', {cache: 'no-store'}).then(r => r.text()).then(showFlip)
      .catch(() => setStatus('Robot not reachable', true));
  });

  // Keyboard driving (laptop)
  const KEYS = {w:'F', s:'B', a:'L', d:'R', q:'FL', e:'FR', z:'BL', c:'BR', j:'SL', l:'SR'};
  let keyDown = null;
  document.addEventListener('keydown', e => {
    if (e.repeat) return;
    if (e.key === ' ') { e.preventDefault(); keyDown = null; halt(); return; }
    const m = KEYS[e.key.toLowerCase()];
    if (m) { keyDown = e.key.toLowerCase(); start('/move?d=' + m, document.querySelector('[data-move="' + m + '"]')); }
  });
  document.addEventListener('keyup', e => { if (keyDown && e.key.toLowerCase() === keyDown) { keyDown = null; halt(); } });

  window.addEventListener('blur', () => halt());
  document.addEventListener('visibilitychange', () => { if (document.hidden) halt(); });
  document.addEventListener('contextmenu', e => e.preventDefault());
</script>
</body>
</html>
"""


# ==========================================
# 4. WI-FI
# ==========================================
def start_ap():
  network.WLAN(network.STA_IF).active(False)
  ap = network.WLAN(network.AP_IF)
  ap.active(True)
  ap.config(essid=AP_SSID, password=AP_PASS, authmode=network.AUTH_WPA_WPA2_PSK)
  while not ap.active():
    time.sleep(0.1)
  ip = ap.ifconfig()[0]
  print("Wi-Fi AP active:", AP_SSID, "| password:", AP_PASS)
  return ip


def start_sta():
  network.WLAN(network.AP_IF).active(False)
  sta = network.WLAN(network.STA_IF)
  sta.active(True)
  if not sta.isconnected():
    print("Joining", STA_SSID, "...")
    sta.connect(STA_SSID, STA_PASS)
    for _ in range(200):  # ~20 s
      if sta.isconnected():
        break
      time.sleep(0.1)
  if not sta.isconnected():
    raise RuntimeError("Could not join Wi-Fi '" + STA_SSID + "'")
  return sta.ifconfig()[0]


# ==========================================
# 5. HTTP SERVER
# ==========================================
def parse_params(path):
  params = {}
  if "?" in path:
    query = path.split("?", 1)[1]
    for pair in query.split("&"):
      if "=" in pair:
        k, v = pair.split("=", 1)
        params[k] = v
  return params


def send_response(conn, body, ctype="text/plain"):
  if isinstance(body, str):
    body = body.encode()
  header = ("HTTP/1.1 200 OK\r\n"
            "Content-Type: {}\r\n"
            "Content-Length: {}\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n").format(ctype, len(body))
  conn.sendall(header.encode())
  conn.sendall(body)


HTML_BYTES = HTML_PAGE.encode()


def ok():
  # Tell the page which way up the robot thinks it is, so the FLIPPED button stays in sync
  return "OK F" if state["flipped"] else "OK U"


def handle(conn):
  # Browsers open idle "pre-connect" sockets. Without a timeout, recv() blocks forever.
  conn.settimeout(2)
  try:
    request = conn.recv(1024)
    if not request:
      return
    first_line = request.decode("utf-8", "ignore").split("\r\n")[0]
    parts = first_line.split(" ")
    if len(parts) < 2:
      return
    path = parts[1]

    if path.startswith("/move"):
      p = parse_params(path)
      mv = MOVES.get(p.get("d", ""))
      if mv:
        drive(mv[0], mv[1], mv[2], float(p.get("spd", 80)))
        state["moving"] = True
        state["last_cmd"] = time.ticks_ms()
      send_response(conn, ok())

    elif path.startswith("/cmd"):
      # Free-form: /cmd?f=<forward>&l=<left>&w=<spin CCW>&spd=<0..100>, each -1..1
      p = parse_params(path)
      drive(float(p.get("f", 0)), float(p.get("l", 0)), float(p.get("w", 0)), float(p.get("spd", 80)))
      state["moving"] = True
      state["last_cmd"] = time.ticks_ms()
      send_response(conn, ok())

    elif path.startswith("/test"):
      # Spins ONE wheel in its positive direction: it should push the robot counter-clockwise
      p = parse_params(path)
      m = int(p.get("m", 0))
      pwm_val = int((float(p.get("spd", 80)) / 100.0) * 1023)
      stop_all()
      if 1 <= m <= 3:
        motors[m - 1].set_speed(pwm_val * POLARITY[m - 1])
      state["moving"] = True
      state["last_cmd"] = time.ticks_ms()
      send_response(conn, ok())

    elif path.startswith("/flip"):
      state["flipped"] = not state["flipped"]
      send_response(conn, ok())

    elif path.startswith("/stop"):
      stop_all()
      state["moving"] = False
      send_response(conn, "STOPPED")

    elif path == "/" or path.startswith("/?") or path.startswith("/index"):
      send_response(conn, HTML_BYTES, "text/html; charset=utf-8")

    else:
      # favicon, captive-portal probes, etc.
      conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")

  except Exception as e:
    print("Request error:", e)
  finally:
    conn.close()


def run_server():
  ip = start_ap() if WIFI_MODE == "AP" else start_sta()
  print("=" * 40)
  print("Open in browser:  http://" + ip)
  print("(NOT localhost - the page lives on the robot)")
  print("=" * 40)

  s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
  s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
  s.bind(socket.getaddrinfo("0.0.0.0", 80)[0][-1])
  s.listen(5)
  s.settimeout(0.05)  # short timeout so the watchdog keeps running

  try:
    while True:
      try:
        conn, addr = s.accept()
      except OSError:
        conn = None
      if conn:
        handle(conn)

      if state["moving"] and time.ticks_diff(time.ticks_ms(), state["last_cmd"]) > WATCHDOG_MS:
        stop_all()
        state["moving"] = False

  except KeyboardInterrupt:
    print("Server stopped safely.")
  finally:
    stop_all()
    s.close()


# Start the robot controller
run_server()
