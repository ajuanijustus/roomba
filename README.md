# Roomba

A small three-wheeled omni robot you drive from your phone. It's not a vacuum, it just looks like one.

The ESP32 on board makes its own Wi-Fi network and serves a controller page, so there's no app to install. Join the network, open the page, drive.

![The robot](docs/media/hero.jpg)

<!-- driving clip goes here once it's filmed: docs/media/drive.gif -->

## What it can do

- Move in any direction without turning first (forward, sideways, diagonal), and spin on the spot
- Move and spin at the same time
- Drive upside down. The wheels stick out past the shell on both sides, so if it flips over you press Flipped and carry on
- Stop by itself if it loses the controller (Wi-Fi drops, phone locks, tab closes)
- Take small fixed steps for lining things up, and replay a move you recorded

## Parts

| Part | Notes |
| --- | --- |
| ESP32-S3 board | running MicroPython (tested on v1.29) |
| 3x TT gear motor | the yellow ones |
| 3x omni wheel | double row |
| 2x TC1508A motor driver board | two motors on the first, the third motor on the second |
| 4x AA battery holder | |
| Kill switch | this is the "front" of the robot |
| Printed shell | files are in `cad/` |

There are no encoders or sensors on it. Everything is open loop, so it's as accurate as the calibration and no more.

The robot as built is not exactly what's in `cad/`. The files are the design we started from; the real one has had parts left off and changed along the way.

<p>
  <img src="docs/media/top.jpg" height="225" alt="From above">
  <img src="docs/media/underside.jpg" height="225" alt="Underneath, with the battery holder">
  <img src="docs/media/side.jpg" height="225" alt="From the side">
</p>

## Wiring

![Wiring diagram](docs/media/wiring.svg)

| Motor | ESP32 pins | Driver pins | Motor output |
| --- | --- | --- | --- |
| A | GPIO 4, 5 | driver 1, IN1A and IN1B | driver 1, MOTOR1 |
| B | GPIO 6, 7 | driver 1, IN2A and IN2B | driver 1, MOTOR2 |
| C | GPIO 8, 9 | driver 2, IN1A and IN1B | driver 2, MOTOR1 |

The battery goes through the kill switch to VBAT+ on both drivers. Every GND (ESP32, both drivers, battery) is joined together. The second half of driver 2 isn't used.

![The electronics under the lid](docs/media/electronics.jpg)

It's all on mini breadboards under the lid: the ESP32 on the right, the two drivers on the left.

The wheels sit 120 degrees apart. Looking down on the robot with the kill switch at the front, there's one wheel front-left, one front-right and one at the back.

It doesn't matter which motor ends up on which wheel, or which way round you wired it. You sort that out from the calibration page afterwards. If you use different pins, change `MOTOR_PINS` in `firmware/config.py`.

## Getting it running

You need MicroPython on the board already. If it's a fresh board, follow the [ESP32-S3 instructions](https://micropython.org/download/ESP32_GENERIC_S3/) first.

Install the upload tool:

```bash
pip install mpremote
```

Plug the board in and find its port. On a Mac it shows up as something like `/dev/cu.usbmodem2101`:

```bash
ls /dev/cu.usb*
```

Before you upload, give the robot its own Wi-Fi name and password. Copy `firmware/wifi_secrets_example.py` to `firmware/wifi_secrets.py` and fill it in:

```python
AP_SSID = "my-robot"
AP_PASS = "pick-a-password"
```

Anyone who knows that password can drive the robot and upload code to it, so don't leave it on the default. `wifi_secrets.py` is git-ignored, so it won't get pushed by accident.

Copy the firmware over and restart:

```bash
cd firmware
mpremote connect /dev/cu.usbmodem2101 cp -r . :
mpremote connect /dev/cu.usbmodem2101 reset
```

Then join the Wi-Fi network you named and open `http://192.168.4.1` in your browser.

If nothing happens, open the REPL and press Ctrl-D to see what the board says when it boots:

```bash
mpremote connect /dev/cu.usbmodem2101 repl
```

## Calibrate it first

Don't skip this. Cheap TT motors are all a bit different, and out of the box the robot will wander.

Put the robot on the floor, open **Wheel calibration** on the page, and for each motor:

1. Hold **Test** and see which wheel moves. Pick that wheel from the list.
2. The wheel should push the robot counter-clockwise (looking from above). If it goes the other way, tick **Reverse** and test again.
3. Hold **Find fwd** and let go the moment the wheel starts turning. Same for **Find rev**.
4. Press **Save to robot**.

<img src="docs/media/calibration.gif" width="300" alt="Calibrating one motor">

If it still curves when you drive straight, use the **Drift trim** slider on the main page. If one wheel is clearly faster than the others, turn its gain down instead.

The settings are stored on the board, so you only redo this if you change a motor. **Export to file** keeps a copy on your phone or laptop.

## Driving

- **Left stick** moves the robot. Push it further to go faster.
- **Right stick** spins it.
- **Stop** stops. Any phone that's connected can press it.
- **Precision** drops everything to 40% for lining things up.
- **Flipped** when it's upside down.
- **Nudge** arrows move one small step at a time.
- **Record** then **Play** repeats a move. With no sensors it only roughly follows the same path, so treat it as a party trick.

<p>
  <img src="docs/media/controller.png" width="32%" alt="The controller page">
  <img src="docs/media/flipped.gif" width="32%" alt="Flipped mode swaps the wheels over">
  <img src="docs/media/nudge.gif" width="32%" alt="Nudging one step at a time">
</p>

The page, Flipped mode and Nudge. The clips are screen recordings of the page at phone size.

It's nicer in landscape, with one thumb on each stick. Max speed and precision are remembered between visits.

On a laptop: `W A S D` to move, `Q E` to spin, arrow keys to nudge, hold `Shift` for precision, `Space` to stop.

### What the page tells you

- **ping** is how long a message takes to get to the robot and back
- **up** is how long the board has been on, next to the chip temperature
- **Wheels** shows what each wheel is being told to do, which is handy for spotting a dead motor
- If a second phone connects, it watches until it presses **Take control**
- If the board restarts while you're connected you get a warning. Unless someone hit the kill switch, that usually means the batteries are sagging

There's no battery percentage, because nothing on the robot measures the battery.

## Updating without the cable

Once the firmware is on, you can update it over Wi-Fi. On the page open **Robot**, press **Upload files**, pick the changed files from `firmware/`, then **Restart robot**.

If an upload leaves it not booting, plug the cable in and use `mpremote` as above. To switch this off, set `ALLOW_UPLOAD = False` in `firmware/config.py`.

## Using a phone hotspot instead

By default the robot makes its own network. To have it join yours, put this in `firmware/wifi_secrets.py` and upload again:

```python
WIFI_MODE = "STA"
STA_SSID = "my-hotspot"
STA_PASS = "my-password"
```

The address to open is printed in the REPL when it boots.

## What's in here

```
firmware/     what runs on the robot
  main.py       starts Wi-Fi and the control loop
  config.py     pins, tuning numbers, Wi-Fi settings
  motors.py     PWM for one motor, with its calibration applied
  drive.py      turns "go this way" into three wheel speeds
  server.py     serves the page and the WebSocket
  www/          the controller page
cad/          Fusion 360 files and a 3MF for printing
docs/         images
```

## Tuning

These are all in `firmware/config.py`:

| Setting | What it does |
| --- | --- |
| `ACCEL`, `DECEL` | how quickly it speeds up and slows down. Lower is smoother, higher is snappier |
| `WATCHDOG_MS` | how long it keeps going without hearing from the controller |
| `KICK_TICKS`, `KICK_EXTRA` | the little extra push a wheel gets to start from a standstill |
| `PWM_FREQ` | motor PWM frequency |
| `CAPTIVE_PORTAL` | whether phones open the page by themselves on joining the Wi-Fi |
| `ALLOW_UPLOAD` | whether the page can upload new firmware |

## Known limits

- No sensors, so it drifts over distance and as the batteries run down
- The page is plain HTTP, only reachable while you're on the robot's network
- While you're on the robot's Wi-Fi your phone has no internet

## Credits

Built by Juan Martin Fajardo, Kevin K Alex and Aju Ani Justus.

## Licence

MIT, see [LICENSE](LICENSE). That covers the code and the CAD files.
