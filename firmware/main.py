import asyncio
import time

import network

import config
import server
from drive import Drive
from motors import Motor

# =====================================================================
# ROOMBA - 3-wheel omni (kiwi) drive, Wi-Fi controller (MicroPython)
# =====================================================================
# Upload everything in this folder to the board (main.py runs on power-up):
#   mpremote cp -r . :
# Then join the robot's Wi-Fi and open http://192.168.4.1

# Motors first, so the pins are held low before anything else happens
motors = [Motor(in1, in2) for (in1, in2) in config.MOTOR_PINS]
drive = Drive(motors, config.load_cal())


# ==========================================
# Wi-Fi
# ==========================================
def start_ap():
  network.WLAN(network.STA_IF).active(False)
  ap = network.WLAN(network.AP_IF)
  ap.active(True)
  ap.config(essid=config.AP_SSID, password=config.AP_PASS, authmode=network.AUTH_WPA_WPA2_PSK)
  while not ap.active():
    time.sleep(0.1)
  print("Wi-Fi AP active:", config.AP_SSID)
  return ap.ifconfig()[0]


def start_sta():
  network.WLAN(network.AP_IF).active(False)
  sta = network.WLAN(network.STA_IF)
  sta.active(True)
  if not sta.isconnected():
    print("Joining", config.STA_SSID, "...")
    sta.connect(config.STA_SSID, config.STA_PASS)
    for _ in range(200):  # ~20 s
      if sta.isconnected():
        break
      time.sleep(0.1)
  if not sta.isconnected():
    raise RuntimeError("Could not join Wi-Fi '" + config.STA_SSID + "'")
  return sta.ifconfig()[0]


# ==========================================
# Control loop - the ONLY thing that moves the motors
# ==========================================
async def control_loop():
  period = 1.0 / config.LOOP_HZ
  last = time.ticks_ms()
  while True:
    t = time.ticks_ms()
    try:
      drive.step(time.ticks_diff(t, last) / 1000.0)
    except Exception as e:
      drive.stop()
      print("Drive error:", e)
    last = t
    await asyncio.sleep(period)


async def main():
  ip = start_ap() if config.WIFI_MODE == "AP" else start_sta()
  print("=" * 40)
  print("Open in browser:  http://" + ip)
  print("=" * 40)
  await server.start(drive, ip)
  await control_loop()


try:
  asyncio.run(main())
finally:
  drive.stop()
