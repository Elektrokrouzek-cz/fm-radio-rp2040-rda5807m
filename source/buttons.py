# Buttons connected between a GPIO and GND (pressed = 0)

from machine import Pin
from time import ticks_diff

PRESS = 1       # Button was just pressed
CLICK = 2       # Button was released before HOLD
HOLD = 3        # Button has been held for hold_ms
REPEAT = 4      # Sent periodically after HOLD while still held

DEBOUNCE_MS = 20
REPEAT_MS = 120


class Button:

    def __init__(self, gpio, hold_ms):
        self.pin = Pin(gpio, Pin.IN, Pin.PULL_UP)
        self.hold_ms = hold_ms
        self.raw = False
        self.raw_since = 0
        self.pressed = False
        self.held = False
        self.ignored = False
        self.timer = 0

    def ignore(self):
        """Send no more events until the button is released."""
        self.ignored = True

    def idle(self):
        return not self.raw and not self.pressed

    def update(self, now, debounce_ms=DEBOUNCE_MS):
        """Call often. Returns an event or None."""
        raw = self.pin.value() == 0
        if raw != self.raw:
            self.raw = raw
            self.raw_since = now

        if (raw != self.pressed and
                ticks_diff(now, self.raw_since) >= debounce_ms):
            self.pressed = raw
            self.timer = now
            if raw:
                self.held = False
                self.ignored = False
                return PRESS
            if not self.held and not self.ignored:
                return CLICK
            return None

        if not self.pressed or self.ignored:
            return None

        elapsed = ticks_diff(now, self.timer)
        if not self.held:
            if elapsed >= self.hold_ms:
                self.held = True
                self.timer = now
                return HOLD
        elif elapsed >= REPEAT_MS:
            self.timer = now
            return REPEAT
        return None
