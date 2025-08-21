import RPi.GPIO as GPIO
import time


# Set up GPIO
GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.OUT, initial=GPIO.LOW)

print("Blinking LED. Press Ctrl+C to stop.")

try:
    while True:
        GPIO.output(17, GPIO.HIGH)  # Turn LED on
        time.sleep(1)
        print("LED ON")# Wait 1 second
        GPIO.output(17, GPIO.LOW)   # Turn LED off
        time.sleep(1)
        print("LED OFF")# Wait 1 second
except KeyboardInterrupt:
    print("Exiting program...")

finally:
    GPIO.cleanup()  # Clean up GPIO settings
