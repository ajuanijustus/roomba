import json

# ==========================================
# 1. PINS & GEOMETRY
# ==========================================
# Motor channels, in wiring order. Both driver boards are TC1508A:
#   A (4, 5) -> driver 1, IN1A / IN1B
#   B (6, 7) -> driver 1, IN2A / IN2B
#   C (8, 9) -> driver 2, IN1A / IN1B
MOTOR_PINS = ((4, 5), (6, 7), (8, 9))
PWM_FREQ = 1000

# Robot frame (same as the CAD):  +x = FRONT (kill switch at 0 deg),
#                                 +y = LEFT,  angles counter-clockwise from the front.
#
#                 FRONT (0 deg)
#        front-left      front-right
#        wheel 60 deg    wheel 300 deg
#               \          /
#                 [ robot ]
#                     |
#              back wheel 180 deg
WHEEL_NAMES = ("back", "front-right", "front-left")
WHEEL_ANGLES = (180.0, 300.0, 60.0)

# ==========================================
# 2. DRIVE TUNING
# ==========================================
LOOP_HZ = 50          # control loop rate
WATCHDOG_MS = 500     # motors stop if no command arrives within this time
ACCEL = 3.0           # how fast the robot speeds up   (1.0 = full speed, per second)
DECEL = 6.0           # how fast it slows down
KICK_TICKS = 2        # loop ticks of extra push when a wheel starts from rest (0 = off)
KICK_EXTRA = 0.25     # how much extra duty that push gets

# ==========================================
# 3. Wi-Fi
# ==========================================
# "AP"  -> the robot creates its OWN Wi-Fi network.
#          Join it on the laptop/phone, then open http://192.168.4.1
# "STA" -> the robot joins an existing network (e.g. a phone hotspot).
#
# These are only the defaults, so the robot works straight out of the box. Your real
# network names and passwords go in wifi_secrets.py (copy wifi_secrets_example.py),
# which git ignores. Anything set in there replaces what's here.
WIFI_MODE = "AP"
AP_SSID = "Roomba"
AP_PASS = "change-me-first"   # >= 8 characters. Anyone who knows it can drive the robot
STA_SSID = ""
STA_PASS = ""
try:
  from wifi_secrets import *
except ImportError:
  pass

PORT = 80

# AP mode only: answer every DNS lookup with the robot's own address, so phones pop the
# controller page up by themselves when they join the Wi-Fi. Off by default, because that
# pop-up is a cut-down browser. Open http://192.168.4.1 in a real one instead.
CAPTIVE_PORTAL = False
DNS_PORT = 53

# Lets the page upload new firmware files over Wi-Fi (no USB cable). Anyone on the robot's
# network can do it, so turn it off if you don't trust who else has the password.
ALLOW_UPLOAD = True

# ==========================================
# 4. CALIBRATION (saved on the board, edited from the web page)
# ==========================================
CAL_FILE = "calibration.json"


def default_cal():
  # wheel: which wheel this motor channel is driving (index into WHEEL_NAMES)
  # pol:   1 or -1. Positive must push the robot COUNTER-CLOCKWISE seen from above
  # min_f / min_r: duty where the wheel only just starts turning, each direction
  # gain:  turn a fast motor down a bit so all three match (0.5 .. 1.0)
  # trim:  a little spin added while moving, to cancel a slow curve (-0.3 .. 0.3)
  return {
    "decay": "slow",
    "trim": 0.0,
    "motors": [{"wheel": i, "pol": 1, "min_f": 0.3, "min_r": 0.3, "gain": 1.0} for i in range(3)],
  }


def _clamp(v, lo, hi):
  return max(lo, min(hi, float(v)))


def clean_cal(cal):
  """Checks a calibration dict and returns a tidy copy. Raises ValueError if it's wrong."""
  motors = cal.get("motors", [])
  if len(motors) != 3:
    raise ValueError("need 3 motors")
  if sorted(int(m["wheel"]) for m in motors) != [0, 1, 2]:
    raise ValueError("each motor needs a different wheel")
  out = {"decay": "fast" if cal.get("decay") == "fast" else "slow",
         "trim": _clamp(cal.get("trim", 0.0), -0.3, 0.3), "motors": []}
  for m in motors:
    out["motors"].append({
      "wheel": int(m["wheel"]),
      "pol": -1 if float(m.get("pol", 1)) < 0 else 1,
      "min_f": _clamp(m.get("min_f", 0.3), 0.0, 0.9),
      "min_r": _clamp(m.get("min_r", 0.3), 0.0, 0.9),
      "gain": _clamp(m.get("gain", 1.0), 0.5, 1.0),
    })
  return out


def load_cal():
  try:
    with open(CAL_FILE) as f:
      return clean_cal(json.load(f))
  except (OSError, ValueError, KeyError, TypeError):
    return default_cal()


def save_cal(cal):
  with open(CAL_FILE, "w") as f:
    json.dump(cal, f)
