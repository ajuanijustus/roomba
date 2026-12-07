import asyncio
import binascii
import gc
import hashlib
import json
import os
import socket
import time

import machine

import config

try:
  import esp32
except ImportError:
  esp32 = None

# The page talks to the robot over ONE WebSocket that stays open, instead of a new HTTP
# request per command. Commands arrive in order and with far less lag.
#
# Messages from the page (plain text):
#   d <forward> <left> <spin>        drive, each -1..1 (sent ~20x a second while a stick is held)
#   n <forward> <left> <spin> <ms>   nudge: one short step
#   x                                stop right now (any page can send this)
#   k                                take control from whoever is driving
#   f <0|1>                          flipped off / on
#   m <trim> <0|1>                   drift trim, 1 = also save it
#   r <channel> <duty>               calibration: run one motor channel at a raw duty
#   c <json>                         save a new calibration
#   p <anything>                     ping, echoed straight back (the page times it)
#   b                                reboot the board
# Messages to the page:
#   h <json>                         hello - calibration, flipped state, why the board last restarted
#   t <w0> <w1> <w2> <uptime s> <chip C> <free KB> <driving 0|1> <pages>    4x a second
#   saved / err <why>

WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
PAGE = "www/index.html"
UPLOADABLE = ("main.py", "config.py", "drive.py", "motors.py", "server.py", "www/index.html")

drive = None
my_ip = "192.168.4.1"
clients = []     # every page that's open: {"w": writer, "lock": Lock}
driver = None    # the one page that is allowed to drive


def reset_reason():
  # Note: the ESP32 port reports a brownout (battery sagging) as a normal power on,
  # so the page works out "restarted while I was connected" by itself from the uptime.
  names = (("PWRON_RESET", "power on"), ("HARD_RESET", "hard reset"), ("WDT_RESET", "watchdog"),
           ("SOFT_RESET", "soft reset"), ("DEEPSLEEP_RESET", "deep sleep"))
  try:
    cause = machine.reset_cause()
    for attr, text in names:
      if getattr(machine, attr, None) == cause:
        return text
  except Exception:
    pass
  return "unknown"


def chip_temp():
  try:
    return int(esp32.mcu_temperature())
  except Exception:
    return -1


def free_kb():
  try:
    return gc.mem_free() // 1024
  except AttributeError:
    return 0


# ==========================================
# 1. WEBSOCKET
# ==========================================
async def ws_send(writer, text):
  data = text.encode()
  n = len(data)
  if n < 126:
    writer.write(bytes((0x81, n)))
  else:
    writer.write(bytes((0x81, 126, n >> 8, n & 0xFF)))
  writer.write(data)
  await writer.drain()


async def ws_recv(reader):
  """Returns (opcode, payload) for the next frame from the page."""
  head = await reader.readexactly(2)
  opcode = head[0] & 0x0F
  n = head[1] & 0x7F
  if n == 126:
    ext = await reader.readexactly(2)
    n = (ext[0] << 8) | ext[1]
  elif n == 127:
    raise ValueError("frame too big")
  mask = None
  if head[1] & 0x80:
    mask = await reader.readexactly(4)
  data = bytearray(await reader.readexactly(n))
  if mask:
    for i in range(n):
      data[i] ^= mask[i & 3]
  return opcode, data


async def send(c, text):
  # The telemetry task and the replies both write to the same socket, so take turns
  async with c["lock"]:
    await ws_send(c["w"], text)


async def reboot():
  drive.stop()
  await asyncio.sleep(0.5)
  machine.reset()


async def on_message(c, msg):
  global driver
  parts = msg.split(" ", 1)
  cmd = parts[0]
  arg = parts[1] if len(parts) > 1 else ""

  if cmd == "p":
    await send(c, msg)
    return
  if cmd == "x":
    drive.stop()
    return
  if cmd == "k":
    drive.stop()
    driver = c
    return

  # Everything below moves the robot or changes it, so only the driver gets to do it
  if driver is None:
    driver = c
  if c is not driver:
    return

  if cmd == "d":
    f, l, s = [float(v) for v in arg.split()]
    drive.command(f, l, s)
  elif cmd == "n":
    f, l, s, ms = [float(v) for v in arg.split()]
    drive.nudge(f, l, s, ms)
  elif cmd == "f":
    drive.flipped = arg == "1"
  elif cmd == "m":
    trim, keep = arg.split()
    cal = dict(drive.cal)
    cal["trim"] = float(trim)
    cal = config.clean_cal(cal)
    drive.cal = cal
    if keep == "1":
      config.save_cal(cal)
  elif cmd == "r":
    ch, duty = arg.split()
    drive.raw(int(ch), float(duty))
  elif cmd == "c":
    cal = config.clean_cal(json.loads(arg))
    drive.stop()
    drive.set_cal(cal)
    config.save_cal(cal)
    await send(c, "saved")
  elif cmd == "b":
    asyncio.create_task(reboot())


async def ws_session(reader, writer, key):
  global driver
  accept = binascii.b2a_base64(hashlib.sha1(key.encode() + WS_GUID).digest()).strip()
  writer.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
               b"Connection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
  await writer.drain()

  c = {"w": writer, "lock": asyncio.Lock()}
  clients.append(c)
  if driver is None:
    driver = c
  hello = {"cal": drive.cal, "flipped": drive.flipped,
           "names": config.WHEEL_NAMES, "pins": config.MOTOR_PINS,
           "up": time.ticks_ms() // 1000, "reset": reset_reason(), "upload": config.ALLOW_UPLOAD}
  try:
    await send(c, "h " + json.dumps(hello))
    while True:
      opcode, data = await ws_recv(reader)
      if opcode == 8:      # close
        break
      if opcode == 9:      # ping -> pong
        async with c["lock"]:
          writer.write(bytes((0x8A, len(data))) + data)
          await writer.drain()
      elif opcode == 1:
        try:
          await on_message(c, data.decode())
        except (ValueError, KeyError, TypeError) as e:
          await send(c, "err " + str(e))
  finally:
    if c in clients:
      clients.remove(c)
    if driver is c:
      driver = None
      drive.stop()   # the driver went away


async def telemetry():
  """Tells every open page what the robot is doing, 4 times a second."""
  while True:
    await asyncio.sleep(0.25)
    if not clients:
      continue
    w = drive.wheels
    line = "t {:.2f} {:.2f} {:.2f} {} {} {} ".format(
      w[0], w[1], w[2], time.ticks_ms() // 1000, chip_temp(), free_kb())
    for c in list(clients):
      try:
        await asyncio.wait_for(send(c, line + ("1 " if c is driver else "0 ") + str(len(clients))), 1)
      except Exception:
        # that page has gone (phone walked off). Close it so its session cleans up.
        if c in clients:
          clients.remove(c)
        try:
          c["w"].close()
        except Exception:
          pass


# ==========================================
# 2. HTTP (the page, and firmware uploads)
# ==========================================
async def reply(writer, status, body=b"", extra=""):
  if isinstance(body, str):
    body = body.encode()
  header = ("HTTP/1.1 {}\r\n"
            "Content-Type: text/plain\r\n"
            "Content-Length: {}\r\n"
            "{}Connection: close\r\n\r\n").format(status, len(body), extra)
  writer.write(header.encode())
  writer.write(body)
  await writer.drain()


async def send_page(writer):
  size = os.stat(PAGE)[6]
  header = ("HTTP/1.1 200 OK\r\n"
            "Content-Type: text/html; charset=utf-8\r\n"
            "Content-Length: {}\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n").format(size)
  writer.write(header.encode())
  with open(PAGE, "rb") as f:
    while True:
      chunk = f.read(1024)
      if not chunk:
        break
      writer.write(chunk)
      await writer.drain()


async def receive_file(reader, writer, path, headers):
  """POST /upload?name=<file>  - replaces one of the firmware files. Reboot afterwards."""
  name = path.split("name=", 1)[-1]
  size = int(headers.get("content-length", "0"))
  if not config.ALLOW_UPLOAD or name not in UPLOADABLE or not 0 < size < 200000:
    await reply(writer, "403 Forbidden", "not allowed")
    return
  drive.stop()
  tmp = name + ".new"
  with open(tmp, "wb") as f:
    left = size
    while left:
      chunk = await asyncio.wait_for(reader.read(min(512, left)), 5)
      if not chunk:
        raise OSError("upload cut short")
      f.write(chunk)
      left -= len(chunk)
  # Only swap the file in once the whole thing has arrived
  try:
    os.remove(name)
  except OSError:
    pass
  os.rename(tmp, name)
  await reply(writer, "200 OK", "OK")


async def handle(reader, writer):
  try:
    # Browsers open idle "pre-connect" sockets, so never wait forever for the request
    line = await asyncio.wait_for(reader.readline(), 3)
    parts = line.decode().split(" ")
    if len(parts) < 2:
      return
    method, path = parts[0], parts[1]
    headers = {}
    while True:
      h = await asyncio.wait_for(reader.readline(), 3)
      if h in (b"\r\n", b"\n", b""):
        break
      kv = h.decode().split(":", 1)
      if len(kv) == 2:
        headers[kv[0].strip().lower()] = kv[1].strip()

    if path == "/ws" and "sec-websocket-key" in headers:
      await ws_session(reader, writer, headers["sec-websocket-key"])
    elif method == "POST" and path.startswith("/upload"):
      await receive_file(reader, writer, path, headers)
    elif path == "/" or path.startswith("/?") or path.startswith("/index"):
      await send_page(writer)
    elif config.CAPTIVE_PORTAL and config.WIFI_MODE == "AP":
      # Phones ask for a test page when they join. Sending them here opens the controller.
      await reply(writer, "302 Found", extra="Location: http://" + my_ip + "/\r\n")
    else:
      await reply(writer, "404 Not Found")
  except (asyncio.TimeoutError, EOFError, OSError):
    pass
  except Exception as e:
    print("Request error:", e)
  finally:
    try:
      writer.close()
      await writer.wait_closed()
    except Exception:
      pass


# ==========================================
# 3. DNS (only so phones open the page by themselves)
# ==========================================
async def dns_server():
  s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
  s.setblocking(False)
  s.bind(("0.0.0.0", config.DNS_PORT))
  # Whatever name is asked for, the answer is "that's me"
  answer = (b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" +
            bytes(int(v) for v in my_ip.split(".")))
  while True:
    try:
      q, addr = s.recvfrom(512)
    except OSError:
      await asyncio.sleep(0.1)
      continue
    # The question is a list of length-prefixed labels ending in a zero, then 4 more bytes.
    # Copy just that back (some phones tack extra records on the end, which we drop).
    end = 12
    while end < len(q) and q[end] != 0:
      end += q[end] + 1
    end += 5
    if end <= len(q):
      try:
        s.sendto(q[:2] + b"\x81\x80\x00\x01\x00\x01\x00\x00\x00\x00" + q[12:end] + answer, addr)
      except OSError:
        pass
    await asyncio.sleep(0)


async def start(robot_drive, ip):
  global drive, my_ip
  drive = robot_drive
  my_ip = ip
  await asyncio.start_server(handle, "0.0.0.0", config.PORT)
  asyncio.create_task(telemetry())
  if config.CAPTIVE_PORTAL and config.WIFI_MODE == "AP":
    asyncio.create_task(dns_server())
