from machine import Pin, PWM
import time

# --- Pin Configuration ---
# Driver 1 (TC78H653FTG) - Motors 1 & 2
M1_IN1, M1_IN2 = 4, 5
M2_IN3, M2_IN4 = 6, 7

# Driver 2 (MX1616H) - Motor 3
M3_IN1, M3_IN2 = 8, 9


class TTController:

  def __init__(self, in1_pin, in2_pin, freq=1000):
    self.pin1 = PWM(Pin(in1_pin), freq=freq)
    self.pin2 = PWM(Pin(in2_pin), freq=freq)
    self.stop()

  def set_speed(self, speed):
    """Sets speed from -1023 (full reverse) to 1023 (full forward)."""
    speed = max(-1023, min(1023, speed))

    if speed > 0:
      self.pin1.duty(speed)
      self.pin2.duty(0)
    elif speed < 0:
      self.pin1.duty(0)
      self.pin2.duty(abs(speed))
    else:
      self.stop()

  def stop(self):
    """Stops the motor."""
    self.pin1.duty(0)
    self.pin2.duty(0)


# Initialize all 3 independent motor channels
motor1 = TTController(M1_IN1, M1_IN2)
motor2 = TTController(M2_IN3, M2_IN4)
motor3 = TTController(M3_IN1, M3_IN2)

print("Starting 3-motor independent control test...")

try:
  while True:
    print("Moving all motors forward")
    motor1.set_speed(600)
    motor2.set_speed(600)
    motor3.set_speed(600)
    time.sleep(2)

    print("Stopping all motors")
    motor1.stop()
    motor2.stop()
    motor3.stop()
    time.sleep(1)

    print("Testing each motor individually")
    motor1.set_speed(700)
    time.sleep(1)
    motor1.stop()

    motor2.set_speed(700)
    time.sleep(1)
    motor2.stop()

    motor3.set_speed(700)
    time.sleep(1)
    motor3.stop()

    time.sleep(2)

except KeyboardInterrupt:
  motor1.stop()
  motor2.stop()
  motor3.stop()
  print("Motors stopped safely.")
