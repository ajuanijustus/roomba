import math
import time

import config

# Each wheel's push direction (the counter-clockwise tangent at its angle)
_TANGENT = [(-math.sin(math.radians(a)), math.cos(math.radians(a))) for a in config.WHEEL_ANGLES]


def wheel_speeds(forward, left, spin):
  """
  Inverse kinematics for the 3-wheel omni (kiwi) chassis.
  Returns the speed of the (back, front-right, front-left) wheels, each -1..1.
  """
  w = [tx * forward + ty * left + spin for (tx, ty) in _TANGENT]
  # Only scale DOWN, and only when a wheel would go over 100%. A small input must stay small.
  top = max(abs(v) for v in w)
  if top > 1.0:
    w = [v / top for v in w]
  return w


def _step_towards(cur, target, limit):
  if target > cur + limit:
    return cur + limit
  if target < cur - limit:
    return cur - limit
  return target


class Drive:

  def __init__(self, motors, cal):
    self.motors = motors
    self.flipped = False
    self.target = [0.0, 0.0, 0.0]   # forward, left, spin - what the controller is asking for
    self.now = [0.0, 0.0, 0.0]      # what the wheels are doing right now (ramps towards target)
    self.raw_duty = None            # set while the calibration page is driving a motor directly
    self.wheels = [0.0, 0.0, 0.0]   # last speed sent to each wheel, for the bars on the page
    self.until = None               # when the current nudge ends
    self.active = False
    self.last_cmd = time.ticks_ms()
    self.set_cal(cal)

  def set_cal(self, cal):
    self.cal = cal
    for m, c in zip(self.motors, cal["motors"]):
      m.load(c, cal["decay"])

  def command(self, forward, left, spin):
    """
    Drive the robot in its own frame.
      forward: -1.0 (backward) .. 1.0 (forward)
      left:    -1.0 (right)    .. 1.0 (left)
      spin:    -1.0 (clockwise).. 1.0 (counter-clockwise), seen from above
    """
    mag = math.sqrt(forward * forward + left * left)
    if mag > 1.0:
      forward /= mag
      left /= mag
    self.target = [forward, left, max(-1.0, min(1.0, spin))]
    self.raw_duty = None
    self.until = None
    self.active = True
    self.last_cmd = time.ticks_ms()

  def nudge(self, forward, left, spin, ms):
    """One short step, timed on the robot so Wi-Fi lag doesn't change how far it goes."""
    self.command(forward, left, spin)
    self.until = time.ticks_add(time.ticks_ms(), max(20, min(400, int(ms))))

  def raw(self, channel, duty):
    """Calibration only: run ONE motor channel at a raw duty, everything else off."""
    self.target = [0.0, 0.0, 0.0]
    self.now = [0.0, 0.0, 0.0]
    self.raw_duty = [0.0, 0.0, 0.0]
    if 0 <= channel < 3:
      self.raw_duty[channel] = max(-1.0, min(1.0, duty))
    self.until = None
    self.active = True
    self.last_cmd = time.ticks_ms()

  def stop(self):
    """Stop right now, no ramp."""
    self.target = [0.0, 0.0, 0.0]
    self.now = [0.0, 0.0, 0.0]
    self.raw_duty = None
    self.until = None
    self.active = False
    self.wheels = [0.0, 0.0, 0.0]
    for m in self.motors:
      m.stop()

  def step(self, dt):
    """Run once per control loop tick. dt = seconds since the last tick."""
    if not self.active:
      return
    t = time.ticks_ms()
    if self.until is not None and time.ticks_diff(t, self.until) >= 0:
      self.target = [0.0, 0.0, 0.0]   # nudge finished, let it ramp down
      self.until = None
      self.last_cmd = t
    if time.ticks_diff(t, self.last_cmd) > config.WATCHDOG_MS:
      self.stop()   # lost Wi-Fi, tab closed, finger off the stick...
      return

    if self.raw_duty is not None:
      for m, c, d in zip(self.motors, self.cal["motors"], self.raw_duty):
        m.raw(d)
        self.wheels[c["wheel"]] = d * c["pol"]
      return

    dt = min(dt, 0.1)
    tf, tl, ts = self.target
    cf, cl, cs = self.now

    # Ramp the movement as one vector so the robot doesn't curve while it speeds up
    slowing = (tf * tf + tl * tl) < (cf * cf + cl * cl)
    limit = (config.DECEL if slowing else config.ACCEL) * dt
    df, dl = tf - cf, tl - cl
    dist = math.sqrt(df * df + dl * dl)
    if dist > limit:
      cf += df * limit / dist
      cl += dl * limit / dist
    else:
      cf, cl = tf, tl

    limit = (config.DECEL if abs(ts) < abs(cs) else config.ACCEL) * dt
    cs = _step_towards(cs, ts, limit)
    self.now = [cf, cl, cs]

    if cf == 0 and cl == 0 and cs == 0 and tf == 0 and tl == 0 and ts == 0:
      self.stop()
      return

    if self.flipped:
      # Upside down: the robot's left and right swap, and so does the spin direction.
      cl, cs = -cl, -cs

    # Drift trim: a touch of spin, in proportion to how fast it's moving
    cs += self.cal.get("trim", 0.0) * math.sqrt(cf * cf + cl * cl)

    w = wheel_speeds(cf, cl, cs)
    self.wheels = w
    for m, c in zip(self.motors, self.cal["motors"]):
      m.set(w[c["wheel"]])
