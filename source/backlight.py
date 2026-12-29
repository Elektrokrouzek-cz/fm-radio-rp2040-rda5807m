# Display backlight with smooth switching and automatic turn off

from machine import Pin, PWM
from time import ticks_diff

# The backlight is switched by a P-channel MOSFET (Q1), so 0 = light on
ACTIVE_LOW = True

TIMEOUT_MS = 5000       # Turn off after this time without a button press
FADE_ON_MS = 300
FADE_OFF_MS = 1000
PWM_FREQ = 25000        # Above the audible range, not to disturb the sound

FULL = 1000             # Internal brightness range is 0 - FULL


class Backlight:

    def __init__(self, gpio, now):
        self.gpio = gpio
        self.pwm = None
        self.level = 0
        self.hold_off()
        self.updated_at = now
        self.touch(now)

    def touch(self, now):
        """Turn the light on, or keep it on for another TIMEOUT_MS."""
        self.on = True
        self.touched_at = now

    def is_dark(self):
        """True when completely off. PWM is not running then."""
        return not self.on and self.level == 0

    def update(self, now):
        """Call often, it does the timeout and the fading."""
        elapsed = ticks_diff(now, self.updated_at)
        self.updated_at = now

        if self.on and ticks_diff(now, self.touched_at) >= TIMEOUT_MS:
            self.on = False

        if self.on:
            level = min(FULL, self.level + elapsed * FULL // FADE_ON_MS)
        else:
            level = max(0, self.level - elapsed * FULL // FADE_OFF_MS)

        if level != self.level:
            self.level = level
            if level == 0:
                self.hold_off()
            else:
                self.write()

    def hold_off(self):
        # A steady output level, because PWM stops during light sleep
        self.stop()
        Pin(self.gpio, Pin.OUT, value=1 if ACTIVE_LOW else 0)

    def write(self):
        if self.pwm is None:
            self.pwm = PWM(Pin(self.gpio))
            self.pwm.freq(PWM_FREQ)

        # The eye is more sensitive to changes of weak light, the square
        # makes the fading look even
        duty = self.level * self.level * 65535 // (FULL * FULL)
        if ACTIVE_LOW:
            duty = 65535 - duty
        self.pwm.duty_u16(duty)

    def stop(self):
        if self.pwm:
            self.pwm.deinit()
            self.pwm = None
