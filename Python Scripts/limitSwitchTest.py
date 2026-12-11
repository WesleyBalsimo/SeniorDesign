from time import sleep_ms
from machine import Pin

lim_x = Pin(0, Pin.IN, Pin.PULL_UP)
lim_y = Pin(1, Pin.IN, Pin.PULL_UP)

solenoid1 = Pin(26, Pin.OUT)
solenoid2 = Pin(27, Pin.OUT)
solenoid1.value(0)
solenoid2.value(0)

def solenoid_in():
    print("Solenoid going in")
    solenoid1.value(1)
    solenoid2.value(0)
    sleep_ms(2000)
    solenoid1.value(0)
def solenoid_out():
    print("Solenoid going out")
    solenoid1.value(0)
    solenoid2.value(1)
    sleep_ms(2000)
    solenoid2.value(0)


solenoid_out()

    