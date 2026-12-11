from machine import Pin, Timer
from time import sleep_ms

x_limit_switch = Pin(0, Pin.IN, Pin.PULL_UP)
y_limit_switch = Pin(1, Pin.IN, Pin.PULL_UP)

#motor 1 output pins  x axis
pin0 = Pin(2, Pin.OUT)
pin1 = Pin(3, Pin.OUT)
pin3 = Pin(4, Pin.OUT)
pin2 = Pin(5, Pin.OUT)

motor1 = [pin0, pin1, pin2, pin3] #x axis

#motor 2 output pins  y axis
pin4 = Pin(6, Pin.OUT)
pin5 = Pin(7, Pin.OUT)
pin6 = Pin(8, Pin.OUT)
pin7 = Pin(9, Pin.OUT)

motor2 = [pin4, pin5, pin6, pin7] #y axis

#solonoid output pins
solenoid1 = Pin(26, Pin.OUT)
solenoid2 = Pin(27, Pin.OUT)
solenoid1.value(0)
solenoid2.value(0)

def pos1(motor):
    motor[0].value(0)
    motor[1].value(0)
    motor[2].value(0)
    motor[3].value(1)

def pos1_5(motor):
    motor[0].value(0)
    motor[1].value(0)
    motor[2].value(1)
    motor[3].value(1)   

def pos2(motor):
    motor[0].value(0)
    motor[1].value(0)
    motor[2].value(1)
    motor[3].value(0)

def pos2_5(motor):
    motor[0].value(0)
    motor[1].value(1)
    motor[2].value(1)
    motor[3].value(0)

def pos3(motor):
    motor[0].value(0)
    motor[1].value(1)
    motor[2].value(0)
    motor[3].value(0)

def pos3_5(motor):
    motor[0].value(1)
    motor[1].value(1)
    motor[2].value(0)
    motor[3].value(0)

def pos4(motor):
    motor[0].value(1)
    motor[1].value(0)
    motor[2].value(0)
    motor[3].value(0)

def pos4_5(motor):
    motor[0].value(1)
    motor[1].value(0)
    motor[2].value(0)
    motor[3].value(1)

def mSleep(motor):
    motor[0].value(0)
    motor[1].value(0)
    motor[2].value(0)
    motor[3].value(0)

STEP_SEQUENCE = (pos1, pos1_5, pos2, pos2_5, pos3, pos3_5, pos4, pos4_5)
STEP_FREQUENCY_HZ = 1500  # Adjust this value as needed

STEPS_PER_BIN_X = 580
STEPS_PER_BIN_Y = 450
GAP_BETWEEN_SETS = 347
BIN_1_POSITION = [1500, 2050]

motor1_state = [0, 1, 0, False, False]
motor2_state = [0, 1, 0, False, False]
tim1 = Timer(-1)
tim2 = Timer(-1)
done_flag = False
x_position = 0
y_position = 0
reps_since_calibration = 0
limit_tripped = [False, False]
limit_trip_pending = False
calibrating = False

def _tick_motor(timer, motor, state, limit_switch, axis):
    global done_flag, limit_trip_pending
    remaining, direction = state[0], state[1]
    if remaining == 0:
        return

    if limit_switch.value() == 0:
        if not state[4]:
            limit_tripped[axis] = True
            if not calibrating:
                limit_trip_pending = True
            state[0] = 0
            done_flag = True
            mSleep(motor)
            timer.deinit()
            return
    else:
        limit_tripped[axis] = False
        state[4] = False

    if state[3]:
        state[2] = (state[2] + direction) & 7
    elif direction > 0:
        state[2] = 0
    else:
        state[2] = 7
    state[3] = True
    STEP_SEQUENCE[state[2]](motor)

    remaining -= 1
    state[0] = remaining
    if remaining == 0:
        done_flag = True
        mSleep(motor)
        timer.deinit()


def tic(timer):
    _tick_motor(timer, motor1, motor1_state, x_limit_switch, 0)


def tic_motor2(timer):
    _tick_motor(timer, motor2, motor2_state, y_limit_switch, 1)


def _start_motor_steps(distance_ticks, motor, state, timer, callback,
                       axis, invert_direction=False):
    if type(distance_ticks) is not int:
        raise TypeError("distance_ticks must be an integer")
    if state[0] > 0:
        raise RuntimeError("motor is already moving")
    if distance_ticks == 0:
        mSleep(motor)
        return

    state[0] = abs(distance_ticks)
    state[1] = (-1 if distance_ticks < 0 else 1)
    if invert_direction:
        state[1] = -state[1]
    state[4] = distance_ticks > 0 and limit_tripped[axis]
    timer.init(freq=STEP_FREQUENCY_HZ, mode=Timer.PERIODIC,
               callback=callback)


def start_motor1_steps(distance_ticks):
    """Start motor1 for signed half-step ticks without blocking."""
    _start_motor_steps(distance_ticks, motor1, motor1_state, tim1, tic, 0)


def start_motor2_steps(distance_ticks):
    """Start motor2 for signed half-step ticks in the reversed direction."""
    _start_motor_steps(distance_ticks, motor2, motor2_state, tim2, tic_motor2,
                       1, invert_direction=True)


def start_motor_steps(distance_ticks):
    """Compatibility alias for starting motor1."""
    start_motor1_steps(distance_ticks)

def calibrate_motors():
    global x_position, y_position, reps_since_calibration
    global done_flag, limit_trip_pending, calibrating
    #print("Calibrating motors...")
    calibrating = True
    limit_trip_pending = False
    done_flag = False
    try:
        solenoid_in()
        start_motor1_steps(-100000)
        start_motor2_steps(-100000)
        while motor1_state[0] > 0 or motor2_state[0] > 0:
            sleep_ms(1)
    finally:
        calibrating = False
    done_flag = False
    x_position = 0
    y_position = 0
    reps_since_calibration = 0
    #print("Calibration complete.")

def solenoid_in():
    #print("Solenoid going in")
    solenoid1.value(1)
    solenoid2.value(0)
    sleep_ms(2000)
    solenoid1.value(0)
def solenoid_out():
    #print("Solenoid going out")
    solenoid1.value(0)
    solenoid2.value(1)
    sleep_ms(2000)
    solenoid2.value(0)

def calculate_steps_needed(input_y, input_x):
    global x_position, y_position

    #accout for 1-based indexing
    input_x = int(input_x) - 1 
    input_y = int(input_y) - 1
    #print("Input X:", input_x, "Input Y:", input_y)
    
    x_in_steps = input_x * (STEPS_PER_BIN_X) + BIN_1_POSITION[0]
    
    #account for gap between sets of bins
    if input_x > 8:
        x_in_steps = x_in_steps + GAP_BETWEEN_SETS 
    
    y_in_steps = input_y * (STEPS_PER_BIN_Y) + BIN_1_POSITION[1]

    delta_x = x_in_steps - x_position
    delta_y = y_in_steps - y_position
    #print("Delta X:", delta_x, "Delta Y:", delta_y)
    return delta_x, delta_y


def locationFromString(location: str):
    if "," in location:
        if location.count(",") != 1:
            raise ValueError("Location must contain one comma.")
        letters, number = location.split(",")
    else:
        i = 0
        while i < len(location) and location[i].isalpha():
            i += 1
        letters, number = location[:i], location[i:]

    if not letters or not letters.isalpha() or not number.isdigit():
        raise ValueError("Location must be letters followed by a number.")

    x = int(number)
    y = 0
    for char in letters.upper():
        y = y * 26 + (ord(char) - ord('A') + 1)

    return (x, y) # NOTE: Uses 1-based indexing

calibrate_motors()
while True:
    command = input().strip()

    if command in ("Calibrate", "calibrate", "C", "c"):
        calibrate_motors()
        continue

    try:
        bin_x, bin_y = locationFromString(command)
    except ValueError:
        #print("Invalid location. Enter a grid location such as A,6.")
        continue

    distance1, distance2 = calculate_steps_needed(bin_x, bin_y)
    done_flag = False
    try:
        start_motor1_steps(distance1)
        start_motor2_steps(distance2)
    except RuntimeError as error:
        #print("Move could not start:", error)
        continue

    while motor1_state[0] > 0 or motor2_state[0] > 0:
        sleep_ms(1)

    if limit_trip_pending:
        #print("Limit switch tripped; recalibrating.")
        limit_trip_pending = False
        calibrate_motors()
    elif done_flag:
        solenoid_out()
        solenoid_in()
        x_position += distance1
        y_position += distance2
        #print('X position:', x_position, 'Y position:', y_position)
        done_flag = False
        print("done")