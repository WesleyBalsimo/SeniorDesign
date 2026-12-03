"""
table_test.py - walks ONE motor through the 8 half-step states, slowly,
releasing the coils between states.

SAFETY (do this first):
  * Use a current-limited supply, or lower the motor supply to ~5-6 V.
  * Be ready to switch the motor supply off.
  * Test one motor at a time: set MOTOR below.

Watch for each state: does the shaft move a small, consistent amount, does the
supply current look sane, and do the L298N lights stay steady?
If the lights start flashing, note the state number that was active.
"""
import time
from stepper import HalfStepMotor

MOTOR = 0          # 0 = GPIO 0-3, 1 = GPIO 4-7
LAPS = 1           # how many times round the 8 states
HOLD_MS = 1500     # coils energised per state
GAP_MS = 1000      # coils off between states

m = HalfStepMotor(0 if MOTOR == 0 else 4)

try:
    for lap in range(LAPS):
        for _ in range(8):
            m.step(1)                       # forward to the next table entry
            bits = m.table[m.phase] >> m.base
            high = [m.base + b for b in range(4) if (bits >> b) & 1]
            print("state %d: GPIO %s high" % (m.phase, high))
            time.sleep_ms(HOLD_MS)
            m.release()
            print("   released")
            time.sleep_ms(GAP_MS)
    print("done, shaft moved a net %d half steps" % m.pos)
finally:
    m.release()
    print("coils released")