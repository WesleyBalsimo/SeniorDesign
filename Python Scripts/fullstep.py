# This is mostly a test file to debug and showcase movement
from time import sleep
from functions import motor1, motor2, fullstep_forward, fullstep_backward, halfstep_forward, halfstep_backward, mSleep
  
def main():
    size = 0
    while(size < 100):
        halfstep_forward(motor1)
        size = size + 1
    mSleep(motor1)
    size = 0
    sleep(1)

    while(size < 100):
        halfstep_backward(motor1)
        size = size + 1
    mSleep(motor1)
    size = 0
    sleep(1)

    print(size)

    size = 0
    while(size < 100):
        halfstep_forward(motor2)
        size = size + 1
    mSleep(motor2)
    size = 0
    sleep(1)

    while(size < 100):
        halfstep_backward(motor2)
        size = size + 1
    mSleep(motor2)
    size = 0
    sleep(1)

    print(size)

if __name__ == "__main__":
    main()