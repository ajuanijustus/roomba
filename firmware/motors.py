from machine import Pin, PWM

import config

FULL = 65535


class Motor:
  """One TT motor on an IN1/IN2 driver channel."""

  def __init__(self, in1_pin, in2_pin, freq=config.PWM_FREQ):
    # Pull both pins low BEFORE starting PWM. PWM() on its own starts at 50% duty,
    # which makes the wheels twitch every time the board boots.
    self.pin1 = PWM(Pin(in1_pin, Pin.OUT, value=0), freq=freq, duty_u16=0)
    self.pin2 = PWM(Pin(in2_pin, Pin.OUT, value=0), freq=freq, duty_u16=0)
    self.slow = True
    self.pol = 1
    self.min_f = 0.3
    self.min_r = 0.3
    self.gain = 1.0
    self.dir = 0     # which way it is turning right now (-1, 0, 1)
    self.kick = 0

  def load(self, cal, decay):
    self.pol = cal["pol"]
    self.min_f = cal["min_f"]
    self.min_r = cal["min_r"]
    self.gain = cal["gain"]
    self.slow = decay != "fast"

  def raw(self, duty):
    """Straight to the driver, -1.0 .. 1.0. No calibration applied (used by the calibration page)."""
    d = int(min(1.0, abs(duty)) * FULL)
    if d == 0:
      self.pin1.duty_u16(0)
      self.pin2.duty_u16(0)
    elif self.slow:
      # drive/brake: hold one side high and PWM the other. Speed follows duty much more
      # evenly than drive/coast, and the motor has more grunt at low speed.
      if duty > 0:
        self.pin1.duty_u16(FULL)
        self.pin2.duty_u16(FULL - d)
      else:
        self.pin1.duty_u16(FULL - d)
        self.pin2.duty_u16(FULL)
    else:
      # drive/coast
      if duty > 0:
        self.pin1.duty_u16(d)
        self.pin2.duty_u16(0)
      else:
        self.pin1.duty_u16(0)
        self.pin2.duty_u16(d)

  def set(self, speed):
    """speed: -1.0 .. 1.0, positive pushes the robot counter-clockwise. Call every loop tick."""
    if abs(speed) < 0.03:
      self.stop()
      return
    sign = 1 if speed > 0 else -1
    lo = self.min_f if sign > 0 else self.min_r

    # A TT motor does nothing until it gets about a third of full duty, so squeeze the
    # whole speed range into the part of the duty range where the wheel really turns.
    duty = lo + (1.0 - lo) * min(1.0, abs(speed)) * self.gain

    if sign != self.dir:
      self.kick = config.KICK_TICKS   # starting from rest (or reversing): short extra push
      self.dir = sign
    if self.kick > 0:
      self.kick -= 1
      duty = max(duty, lo + config.KICK_EXTRA)

    self.raw(sign * self.pol * min(1.0, duty))

  def stop(self):
    self.dir = 0
    self.kick = 0
    self.pin1.duty_u16(0)
    self.pin2.duty_u16(0)
