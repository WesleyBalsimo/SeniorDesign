"""
stepper.py - half-step driver + timer-driven XY motion engine for RP2040 / MicroPython

Layers
------
HalfStepMotor   : one motor on 4 consecutive GPIOs (motor[0]..motor[3] in the test code).
                  forward() / reverse() = one half step. No timing in here.
StepperEngine   : owns ONE periodic Timer and drives two motors together.
                  Straight-line (Bresenham) coordinated moves, trapezoidal speed
                  ramp, constant-speed jogging (for homing / calibration).

Timing model
------------
A single timer ticks at tick_hz. Every tick the engine adds the current speed
to a phase accumulator; when it overflows, the "major" (longer) axis takes a
step and the "minor" axis steps via Bresenham. Speed is therefore any value
from 1..tick_hz steps/s and can change every tick, which is what makes the
ramp smooth. Both axes always finish at the same instant.

The tick handler does integer math only and never allocates memory.
GPIO is written through the SIO XOR register: one glitch-free write per step.
"""
import gc
from machine import Pin, Timer, mem32

_SIO_GPIO_OUT_XOR = 0xD000001C

# Half-step sequence, taken from the verified test code.
# Bit n = GPIO (base_pin + n). Order matches pos1, pos1_5, pos2, ... pos4_5;
# stepping forward walks up this table, reverse walks down.
_HALF = (0b1000, 0b1100, 0b0100, 0b0110, 0b0010, 0b0011, 0b0001, 0b1001)


class HalfStepMotor:
    def __init__(self, base_pin, invert=False):
        """base_pin: first of 4 consecutive GPIOs (IN1). invert flips direction."""
        self.base = base_pin
        self.pins = [Pin(base_pin + i, Pin.OUT, value=0) for i in range(4)]
        self.table = tuple(p << base_pin for p in _HALF)  # pre-shifted to GPIO bits
        self.sign = -1 if invert else 1
        self.phase = 0
        self.pos = 0      # logical position in half steps
        self.cur = 0      # pin pattern currently driven (shifted)

    def step(self, d):
        """Take one half step. d = +1 (forward) or -1 (reverse)."""
        ph = (self.phase + self.sign * d) & 7
        self.phase = ph
        self.pos += d
        new = self.table[ph]
        mem32[_SIO_GPIO_OUT_XOR] = self.cur ^ new
        self.cur = new

    def forward(self):
        self.step(1)

    def reverse(self):
        self.step(-1)

    def release(self):
        """De-energise the coils (no holding torque)."""
        mem32[_SIO_GPIO_OUT_XOR] = self.cur
        self.cur = 0


class _NullMotor:
    """Stand-in for an axis with no motor fitted. Never touches a pin."""
    pos = 0

    def step(self, d):
        pass

    def release(self):
        pass


class StepperEngine:
    def __init__(self, motors, tick_hz=1000, v_min=100, v_max=600,
                 accel=1500, hold=False):
        """
        motors  : [motor0, motor1]   (X, Y). Use None for an axis with no
                  motor, e.g. [motor, None] for a single-motor setup. Moves
                  on a missing axis are ignored.
        tick_hz : timer rate. Must be >= max step rate (v_max).
        v_min   : start/stop speed, steps/s
        v_max   : default cruise speed, steps/s
        accel   : default acceleration, steps/s^2
        hold    : keep coils energised after a move finishes
        """
        motors = list(motors) + [None] * (2 - len(motors))
        self.enabled = (motors[0] is not None, motors[1] is not None)
        if not (self.enabled[0] or self.enabled[1]):
            raise ValueError("need at least one motor")
        self.motors = [m if m is not None else _NullMotor() for m in motors]
        self.hold = hold
        self.tick_hz = tick_hz
        self.thr = tick_hz << 8            # accumulator threshold (8-bit fixed point)

        self.running = False
        self.v = 0
        self.acc = 0
        self.err = 0
        self.remaining = 0
        self.mj = self.mn = motors[0]
        self.dj = self.dn = 1
        self.nmj = 1
        self.nmn = 0
        self.set_profile(v_min, v_max, accel)
        self._prepare_run(None, None)

        gc.collect()
        self._cb = self._tick              # keep one bound-method object
        self.timer = Timer(-1)
        self._timer_on = False             # timer only runs after the first move

    def _start_timer(self):
        if not self._timer_on:
            self.timer.init(freq=self.tick_hz, mode=Timer.PERIODIC,
                            callback=self._cb)
            self._timer_on = True

    def close(self):
        """Stop everything and de-energise the coils. Safe to call any time."""
        self.running = False
        if self._timer_on:
            self.timer.deinit()
            self._timer_on = False
        self.motors[0].release()
        self.motors[1].release()

    # ---------------------------------------------------------------- config
    def set_profile(self, v_min=None, v_max=None, accel=None):
        """Change default speed limits / acceleration (steps/s, steps/s^2)."""
        if v_min is not None:
            self.p_vmin = int(v_min)
        if v_max is not None:
            self.p_vmax = min(int(v_max), self.tick_hz)
        if accel is not None:
            self.p_accel = max(1, int(accel))

    def _prepare_run(self, speed, accel):
        vmax = min(int(speed), self.tick_hz) if speed else self.p_vmax
        a = int(accel) if accel else self.p_accel
        self.vmaxr = vmax << 8
        self.vminr = min(self.p_vmin, vmax) << 8
        self.dar = max(1, (a << 8) // self.tick_hz)   # speed change per tick
        self.a2r = 2 * a

    # ---------------------------------------------------------------- status
    @property
    def busy(self):
        return self.running

    @property
    def position(self):
        return (self.motors[0].pos, self.motors[1].pos)

    def set_position(self, x=0, y=0):
        if self.enabled[0]:
            self.motors[0].pos = x
        if self.enabled[1]:
            self.motors[1].pos = y

    def wait(self):
        import time
        while self.running:
            time.sleep_ms(1)

    # ---------------------------------------------------------------- motion
    def move_to(self, x, y, speed=None, accel=None):
        """Absolute move (half steps). Non-blocking. Straight line, both axes
        arrive together. speed = cruise speed of the longer axis (steps/s)."""
        return self.move_by(x - self.motors[0].pos, y - self.motors[1].pos,
                            speed, accel)

    def move_by(self, dx, dy, speed=None, accel=None):
        if not self.enabled[0]:
            dx = 0
        if not self.enabled[1]:
            dy = 0
        ax, ay = abs(dx), abs(dy)
        if ax == 0 and ay == 0:
            return False
        self.running = False                 # pause the tick while we set up
        if ax >= ay:
            self.mj, self.dj, self.nmj = self.motors[0], (1 if dx > 0 else -1), ax
            self.mn, self.dn, self.nmn = self.motors[1], (1 if dy > 0 else -1), ay
        else:
            self.mj, self.dj, self.nmj = self.motors[1], (1 if dy > 0 else -1), ay
            self.mn, self.dn, self.nmn = self.motors[0], (1 if dx > 0 else -1), ax
        self._go(self.nmj, speed, accel)
        return True

    def jog(self, axis, direction, speed=None, accel=None):
        """Run one axis continuously until stop() - use for homing/calibration.
        Returns False (and does nothing) if that axis has no motor."""
        if not self.enabled[axis]:
            return False
        self.running = False
        self.mj = self.motors[axis]
        self.dj = 1 if direction > 0 else -1
        self.nmj = 0x3FFFFFFF
        self.mn = self.motors[1 - axis]
        self.dn = 1
        self.nmn = 0
        self._go(0x3FFFFFFF, speed, accel)
        return True

    def _go(self, remaining, speed, accel):
        self._prepare_run(speed, accel)
        self.v = self.vminr
        self.acc = 0
        self.err = self.nmj >> 1
        self.remaining = remaining
        self._start_timer()
        self.running = True                  # last: arms the tick handler

    def stop(self, smooth=False):
        """Stop. smooth=True decelerates using the current ramp; otherwise
        stops immediately."""
        if smooth and self.running:
            vs = self.v >> 8
            self.remaining = min(self.remaining, (vs * vs) // self.a2r + 1)
            return
        self.running = False
        if not self.hold:
            self.motors[0].release()
            self.motors[1].release()

    def release(self):
        self.stop()
        self.motors[0].release()
        self.motors[1].release()

    # ----------------------------------------------------- timer tick (hot path)
    def _tick(self, t):
        if not self.running:
            return
        rem = self.remaining
        v = self.v
        vs = v >> 8
        # Trapezoid: brake once remaining steps <= v^2 / (2a), else accelerate
        if rem <= (vs * vs) // self.a2r:
            v -= self.dar
            if v < self.vminr:
                v = self.vminr
        elif v < self.vmaxr:
            v += self.dar
            if v > self.vmaxr:
                v = self.vmaxr
        self.v = v

        acc = self.acc + v
        if acc >= self.thr:
            acc -= self.thr
            self.mj.step(self.dj)
            err = self.err + self.nmn
            if err >= self.nmj:
                err -= self.nmj
                self.mn.step(self.dn)
            self.err = err
            rem -= 1
            self.remaining = rem
            if rem <= 0:
                self.running = False
                if not self.hold:
                    self.motors[0].release()
                    self.motors[1].release()
        self.acc = acc