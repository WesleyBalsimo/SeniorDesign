"""
main.py - XY robot controller. The Pi 3 (or you, in a terminal) talks to this
over the USB serial port, one command per line.

Set TERMINAL = True to use it by hand from a serial terminal (PuTTY, screen,
mpremote, Thonny shell): typed characters are echoed, you get a "> " prompt,
and errors show a full traceback. With TERMINAL = False the output is terse so
the Pi can parse it.

You can also leave TERMINAL = False and, from the REPL (Ctrl-C), do:
    import main; main.run(terminal=True)

Commands
  G x y [spd]      move to absolute x,y in mm       -> "DONE x y" when finished
  H [x|y]          home both axes, or just one      -> "HOMED" / "HOME_FAIL"
  P                position in mm                   -> "POS x y"
  Z                declare the current spot as 0,0  -> "OK"
  X                stop immediately                 -> "OK"
  V vmax accel     set default speed (steps/s) and accel (steps/s^2)
 debug:
  S                status: steps, speed, limits, config
  M axis n [spd]   move one axis n half steps (relative, with ramp)
  J axis dir [spd] jog until X is sent (dir = 1 or -1)
  F axis [n]       n raw half steps forward, no ramp (wiring/direction check)
  B axis [n]       n raw half steps backward
  L                limit switch states
  R                release coils
  E                toggle echo
  ?                help
 (axis is x/y or 0/1)
"""
import sys
import select
import time
from machine import Pin
from stepper import HalfStepMotor, StepperEngine

# ------------------------------------------------------------- configuration
TERMINAL = False                   # True = human-friendly console

USE_X = True                       # set one to False to run a single motor
USE_Y = True

STEPS_PER_MM = (80.0, 80.0)        # half steps per mm - set from your mechanics
HOME_DIR = (-1, -1)                # direction that moves toward the limit switch
HOME_SPEED = 300                   # steps/s while seeking the switch
HOME_TIMEOUT_MS = 30000            # give up if the switch is never hit
LIMIT_ACTIVE = 0                   # pin level when a switch is pressed
LIMITS = (Pin(10, Pin.IN, Pin.PULL_UP),   # placeholder pins - X, Y
          Pin(11, Pin.IN, Pin.PULL_UP))

motor_x = HalfStepMotor(0) if USE_X else None   # GPIO 0-3
motor_y = HalfStepMotor(4) if USE_Y else None   # GPIO 4-7 (assumed)
# Test code ran at 1 ms/half step = 1000 steps/s, so stay at or below that.
engine = StepperEngine([motor_x, motor_y], tick_hz=4000,
                       v_min=100, v_max=800, accel=2000, hold=True)


# ------------------------------------------------------------- homing
def home_axis(axis, speed=HOME_SPEED):
    """Run toward the limit switch, stop when it triggers, call that 0."""
    if not engine.jog(axis, HOME_DIR[axis], speed):
        return False                       # no motor on this axis
    t0 = time.ticks_ms()
    while LIMITS[axis].value() != LIMIT_ACTIVE:
        if time.ticks_diff(time.ticks_ms(), t0) > HOME_TIMEOUT_MS:
            engine.stop()
            return False
        time.sleep_ms(1)
    engine.stop()
    engine.motors[axis].pos = 0
    return True


def home(axes=(0, 1)):
    ok = True
    found = False
    for a in axes:
        if engine.enabled[a]:
            found = True
            ok = home_axis(a) and ok
    return ok and found


# ------------------------------------------------------------- helpers
def pos_mm():
    x, y = engine.position
    return x / STEPS_PER_MM[0], y / STEPS_PER_MM[1]


def axis_arg(s):
    s = s.lower()
    if s in ("x", "0"):
        return 0
    if s in ("y", "1"):
        return 1
    raise ValueError("axis")


def switch_state(i):
    return "PRESSED" if LIMITS[i].value() == LIMIT_ACTIVE else "open"


def status():
    sx, sy = engine.position
    print("steps  x=%d y=%d   mm  x=%.3f y=%.3f" % ((sx, sy) + pos_mm()))
    print("busy=%s speed=%d steps/s remaining=%d" %
          (engine.busy, engine.v >> 8, engine.remaining))
    print("motors X=%s Y=%s   limits X=%s Y=%s" %
          (engine.enabled[0], engine.enabled[1], switch_state(0), switch_state(1)))
    print("profile vmin=%d vmax=%d accel=%d tick=%dHz hold=%s" %
          (engine.p_vmin, engine.p_vmax, engine.p_accel, engine.tick_hz, engine.hold))


def raw_steps(axis, direction, n):
    m = engine.motors[axis]
    if not engine.enabled[axis]:
        print("ERR no motor on that axis")
        return
    for _ in range(n):
        m.step(direction)
        time.sleep_ms(2)
    print("OK pos=%d" % m.pos)


# ------------------------------------------------------------- commands
MOTION = "GHMJFB"


def handle(line):
    global ECHO
    p = line.split()
    if not p:
        return
    c = p[0].upper()
    if c in MOTION and engine.busy:
        print("BUSY")
        return
    try:
        if c == "G":
            x, y = float(p[1]), float(p[2])
            spd = int(p[3]) if len(p) > 3 else None
            tx, ty = round(x * STEPS_PER_MM[0]), round(y * STEPS_PER_MM[1])
            if TERMINAL:
                cx, cy = engine.position
                print("target steps x=%d y=%d (from %d,%d)" % (tx, ty, cx, cy))
            if not engine.move_to(tx, ty, speed=spd):
                print("DONE %.3f %.3f" % pos_mm())      # already there
        elif c == "H":
            axes = (axis_arg(p[1]),) if len(p) > 1 else (0, 1)
            print("HOMED" if home(axes) else "HOME_FAIL")
        elif c == "P":
            print("POS %.3f %.3f" % pos_mm())
        elif c == "Z":
            engine.set_position(0, 0)
            print("OK")
        elif c == "X":
            engine.stop()
            print("OK")
        elif c == "V":
            engine.set_profile(v_max=int(p[1]), accel=int(p[2]))
            print("OK")
        elif c == "S":
            status()
        elif c == "M":
            a, n = axis_arg(p[1]), int(p[2])
            spd = int(p[3]) if len(p) > 3 else None
            d = [0, 0]
            d[a] = n
            if not engine.move_by(d[0], d[1], speed=spd):
                print("ERR nothing to move (axis missing or n=0)")
        elif c == "J":
            a, d = axis_arg(p[1]), int(p[2])
            spd = int(p[3]) if len(p) > 3 else None
            if not engine.jog(a, d, spd):
                print("ERR no motor on that axis")
            else:
                print("JOGGING (send X to stop)")
        elif c == "F" or c == "B":
            a = axis_arg(p[1])
            n = int(p[2]) if len(p) > 2 else 1
            raw_steps(a, 1 if c == "F" else -1, n)
        elif c == "L":
            print("LIMITS X=%s Y=%s" % (switch_state(0), switch_state(1)))
        elif c == "R":
            engine.release()
            print("OK")
        elif c == "E":
            ECHO = not ECHO
            print("echo", ECHO)
        elif c == "?":
            print(__doc__)
        else:
            print("ERR unknown command (? for help)")
    except (ValueError, IndexError):
        print("ERR bad args (? for help)")
    except Exception as e:
        if TERMINAL:
            sys.print_exception(e)
        else:
            print("ERR")


# ------------------------------------------------------------- main loop
ECHO = False


def prompt():
    if TERMINAL:
        sys.stdout.write("> ")


def run(terminal=TERMINAL):
    global TERMINAL, ECHO
    TERMINAL = terminal
    ECHO = terminal

    poll = select.poll()
    poll.register(sys.stdin, select.POLLIN)
    buf = ""
    prev = ""
    was_busy = False

    if TERMINAL:
        print("XY controller ready. '?' for help.")
        prompt()

    while True:
        while poll.poll(0):
            ch = sys.stdin.read(1)
            if not ch:
                break
            if ch == "\n" and prev == "\r":      # second half of CRLF
                prev = ch
                continue
            prev = ch
            if ch in "\r\n":
                if ECHO:
                    sys.stdout.write("\r\n")
                handle(buf)
                buf = ""
                prompt()
            elif ch in "\x08\x7f":
                if buf:
                    buf = buf[:-1]
                    if ECHO:
                        sys.stdout.write("\b \b")
            else:
                buf += ch
                if ECHO:
                    sys.stdout.write(ch)

        busy = engine.busy
        if was_busy and not busy:
            if ECHO:
                sys.stdout.write("\r\n")
            print("DONE %.3f %.3f" % pos_mm())
            prompt()
        was_busy = busy
        time.sleep_ms(1)


if __name__ == "__main__":
    run(TERMINAL)