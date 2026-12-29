# FM radio: RP2040 Zero + RDA5807M + ST7567 128x64
#
# VOL+ / VOL-    press: one step          hold: repeat
# TUNE+ / TUNE-  press: 100 kHz step      hold: seek next station
# PRE1 - PRE4    press: recall station    hold: store station
# Any button stops seeking.
#
# The backlight turns off after 5 s. The next button press only turns it on.

import sys
from machine import Pin, I2C, SPI, lightsleep, freq as set_cpu_freq
from time import sleep_ms, ticks_ms, ticks_add, ticks_diff

from backlight import Backlight
from buttons import Button, PRESS, CLICK, HOLD, REPEAT
from rda5807 import RDA5807
from settings import Settings, FREQ_MIN, FREQ_MAX
from st7567 import ST7567
from ui import Screen

# Pins
PIN_POWER = 0           # 1 = radio and display are powered
PIN_SCK = 2
PIN_MOSI = 3
PIN_A0 = 4
PIN_CS = 5
PIN_RESET = 6
PIN_SDA = 8
PIN_SCL = 9
PIN_BACKLIGHT = 11
PIN_VOL_UP = 29
PIN_VOL_DOWN = 28
PIN_TUNE_UP = 27
PIN_TUNE_DOWN = 26
PINS_PRESET = (15, 14, 13, 12)

# Power saving: default is 125 MHz or more, USB needs at least 48 MHz
CPU_FREQ = 48000000

# Light sleep between button checks while the backlight is off.
# Set to False for development if the USB console disconnects.
# Older MicroPython versions may not wake up from it.
LIGHT_SLEEP = True
SLEEP_MS = 50           # Shorter presses may be missed when asleep
SLEEP_VERSION = (1, 24, 1)

# Tuning
STEP = 100              # kHz
CHANNELS = (FREQ_MAX - FREQ_MIN) // STEP + 1
SEEK_MIN_RSSI = 25      # Increase if seeking stops on noise
SETTLE_MS = 60          # Time after tuning before the signal is measured

# Periods in ms
RDS_MS = 40             # One RDS group takes about 88 ms
SIGNAL_MS = 500
DRAW_MS = 200           # Changes made by buttons are drawn at once
DARK_DRAW_MS = 1000     # With the backlight off
LOOP_MS = 10
MESSAGE_MS = 1500


class Timer:
    """ready() returns True once per period."""

    def __init__(self, period):
        self.period = period
        self.last = ticks_ms()

    def ready(self, now):
        if ticks_diff(now, self.last) < self.period:
            return False
        self.last = now
        return True


class Radio:

    def __init__(self):
        self.power = Pin(PIN_POWER, Pin.IN)
        self.settings = Settings()

        self.vol_up = Button(PIN_VOL_UP, 500)
        self.vol_down = Button(PIN_VOL_DOWN, 500)
        self.tune_up = Button(PIN_TUNE_UP, 600)
        self.tune_down = Button(PIN_TUNE_DOWN, 600)
        self.preset_buttons = [Button(pin, 1000) for pin in PINS_PRESET]
        self.buttons = [
            self.vol_up, self.vol_down, self.tune_up, self.tune_down
        ] + self.preset_buttons

        self.chip = None
        self.screen = None
        self.backlight = None
        self.redraw = False

        self.rssi = 0
        self.stereo = False
        self.rds_active = False
        self.tuned_at = 0

        self.seek_dir = 0           # 1 = up, -1 = down, 0 = not seeking
        self.seek_start = 0
        self.seek_steps = 0
        self.seek_last_rssi = 0
        self.seek_found = None      # (frequency, rssi)

        self.message = None
        self.message_until = 0
        self.volume_until = None

        self.clock = None           # Local time in seconds
        self.clock_at = 0

    # ---------------------------------
    # Power
    # ---------------------------------

    def run(self):
        set_cpu_freq(CPU_FREQ)
        self.can_sleep = LIGHT_SLEEP
        if tuple(sys.implementation.version[:3]) < SLEEP_VERSION:
            self.can_sleep = False
            print("Light sleep needs MicroPython 1.24.1 or newer")
        self.release_pins()
        while True:
            self.wait_for_power()
            try:
                self.start()
                while self.power.value():
                    self.update(ticks_ms())
                    self.sleep()
                print("Power lost")
            except OSError as e:
                # The radio chip does not answer. Either the power has just
                # been switched off, or something is wrong.
                print("Radio error:", e)
                if self.power.value() and self.screen:
                    self.screen.draw_message("Radio error", "Retrying...")
                    sleep_ms(1000)
            self.release_pins()
            if self.seek_dir:
                self.seek_dir = 0
                self.settings.freq = self.seek_start
            self.settings.save()

    def sleep(self):
        if (self.can_sleep and self.backlight.is_dark() and
                all([button.idle() for button in self.buttons])):
            lightsleep(SLEEP_MS)
            # Some versions wake up with the default frequency
            set_cpu_freq(CPU_FREQ)
        else:
            sleep_ms(LOOP_MS)

    def wait_for_power(self):
        stable = 0
        while stable < 20:
            stable = stable + 1 if self.power.value() else 0
            sleep_ms(10)

    def release_pins(self):
        # Outputs must not feed the radio and display when they are off
        if self.backlight:
            self.backlight.stop()
            self.backlight = None
        for pin in (PIN_SCK, PIN_MOSI, PIN_A0, PIN_CS, PIN_RESET,
                    PIN_SDA, PIN_SCL, PIN_BACKLIGHT):
            Pin(pin, Pin.IN, None)

    def start(self):
        """Both chips forget everything without power, set them up again."""
        self.screen = None
        self.backlight = Backlight(PIN_BACKLIGHT, ticks_ms())
        spi = SPI(0, baudrate=200000, polarity=0, phase=0,
                  sck=Pin(PIN_SCK), mosi=Pin(PIN_MOSI))
        self.screen = Screen(ST7567(spi, cs=PIN_CS, dc=PIN_A0,
                                    rst=PIN_RESET))

        i2c = I2C(0, sda=Pin(PIN_SDA), scl=Pin(PIN_SCL), freq=40000)
        self.chip = RDA5807(i2c)
        self.chip.init(mute=True)
        sleep_ms(100)

        self.seek_dir = 0
        self.message = None
        self.volume_until = None
        self.rssi = 0
        self.stereo = False
        self.tune(self.settings.freq)
        self.apply_volume()

        self.rds_timer = Timer(RDS_MS)
        self.signal_timer = Timer(SIGNAL_MS)
        self.draw_timer = Timer(DRAW_MS)

    # ---------------------------------
    # Main loop
    # ---------------------------------

    def update(self, now):
        self.update_buttons(now)
        self.backlight.update(now)

        if self.seek_dir:
            self.backlight.touch(now)
            self.update_seek(now)
        else:
            self.update_reception(now)
            self.settings.update(now)

        self.update_clock(now)
        self.draw_timer.period = (
            DARK_DRAW_MS if self.backlight.is_dark() else DRAW_MS)
        if self.draw_timer.ready(now) or self.redraw:
            self.redraw = False
            self.draw(now)

    def update_buttons(self, now):
        dark = not self.backlight.on
        for button in self.buttons:
            # Any contact may turn the light on, so do not wait for debounce
            event = (button.update(now, 0) if dark
                     else button.update(now))
            if button.pressed:
                self.backlight.touch(now)
            if event is None:
                continue
            self.redraw = True

            if dark:
                # This press only turns the backlight on
                button.ignore()
                continue

            if self.seek_dir:
                if event == PRESS:
                    button.ignore()
                    self.finish_seek(self.settings.freq)
                continue

            if button is self.vol_up:
                self.volume_event(event, 1, now)
            elif button is self.vol_down:
                self.volume_event(event, -1, now)
            elif button is self.tune_up:
                self.tune_event(event, 1)
            elif button is self.tune_down:
                self.tune_event(event, -1)
            else:
                self.preset_event(event, self.preset_buttons.index(button))

    def update_reception(self, now):
        if not self.rds_active:
            if ticks_diff(now, self.tuned_at) < SETTLE_MS:
                return
            self.chip.ignore_current_group()
            self.rds_active = True

        if self.rds_timer.ready(now):
            if self.chip.rds_decode() & 2:
                self.clock = self.chip.unix_time
                self.clock_at = now

        if self.signal_timer.ready(now):
            self.rssi = self.chip.get_signal()[0]
            self.stereo = self.chip.is_stereo()

    def update_clock(self, now):
        # Keeps running between the time messages (sent once a minute)
        if self.clock is not None and ticks_diff(now, self.clock_at) >= 60000:
            self.clock += 60
            self.clock_at = ticks_add(self.clock_at, 60000)

    # ---------------------------------
    # Button actions
    # ---------------------------------

    def volume_event(self, event, direction, now):
        if event == CLICK:
            return
        volume = min(15, max(0, self.settings.volume + direction))
        if volume != self.settings.volume:
            self.settings.volume = volume
            self.settings.changed(now)
            self.apply_volume()
        self.message = None
        self.volume_until = ticks_add(now, MESSAGE_MS)

    def tune_event(self, event, direction):
        if event == CLICK:
            self.tune(self.next_channel(direction))
            self.settings.changed(ticks_ms())
        elif event == HOLD:
            self.start_seek(direction)

    def preset_event(self, event, index):
        presets = self.settings.presets
        if event == CLICK:
            if presets[index] is None:
                self.show_message("P%d is empty" % (index + 1))
            elif presets[index] != self.settings.freq:
                self.tune(presets[index])
                self.settings.changed(ticks_ms())
        elif event == HOLD:
            presets[index] = self.settings.freq
            self.settings.changed(ticks_ms())
            self.settings.save()
            self.show_message("Stored to P%d" % (index + 1))

    def apply_volume(self):
        self.chip.set_vol(self.settings.volume)
        self.chip.set_mute(self.settings.volume == 0)

    # ---------------------------------
    # Tuning
    # ---------------------------------

    def next_channel(self, direction):
        freq = self.settings.freq + direction * STEP
        if freq > FREQ_MAX:
            return FREQ_MIN
        if freq < FREQ_MIN:
            return FREQ_MAX
        return freq

    def tune(self, freq):
        self.settings.freq = freq
        self.chip.set_freq(freq)
        self.chip.clear_rds()
        self.tuned_at = ticks_ms()
        self.rds_active = False
        self.message = None
        self.redraw = True
        self.screen.reset_text()

    # Seeking goes through the channels one by one. A strong station is also
    # detected on the neighbouring channels, so the strongest one is used.

    def start_seek(self, direction):
        self.chip.set_mute(True)
        self.seek_dir = direction
        self.seek_start = self.settings.freq
        self.seek_steps = 0
        self.seek_last_rssi = 0
        self.seek_found = None
        self.stereo = False
        self.volume_until = None
        self.seek_step()

    def seek_step(self):
        self.seek_steps += 1
        self.tune(self.next_channel(self.seek_dir))

    def update_seek(self, now):
        if ticks_diff(now, self.tuned_at) < SETTLE_MS:
            return

        self.rssi, station = self.chip.get_signal()
        station = station and self.rssi >= SEEK_MIN_RSSI

        if self.seek_found:
            if not station or self.rssi <= self.seek_found[1]:
                self.finish_seek(self.seek_found[0])
                return
            self.seek_found = (self.settings.freq, self.rssi)
        elif (station and self.seek_steps >= 2 and
                self.rssi >= self.seek_last_rssi):
            # The first step is skipped, it is next to the original station
            self.seek_found = (self.settings.freq, self.rssi)

        self.seek_last_rssi = self.rssi
        if self.seek_steps >= CHANNELS:
            self.finish_seek(self.seek_start)
            self.show_message("No station")
            return
        self.seek_step()

    def finish_seek(self, freq):
        self.seek_dir = 0
        self.tune(freq)
        self.apply_volume()
        self.settings.changed(ticks_ms())

    # ---------------------------------
    # Display
    # ---------------------------------

    def show_message(self, message):
        self.message = message
        self.message_until = ticks_add(ticks_ms(), MESSAGE_MS)
        self.volume_until = None

    def draw(self, now):
        if self.message and ticks_diff(now, self.message_until) >= 0:
            self.message = None
        if (self.volume_until is not None and
                ticks_diff(now, self.volume_until) >= 0):
            self.volume_until = None

        freq = self.settings.freq
        preset = 0
        if self.seek_dir:
            name = "Seeking..."
        elif self.message:
            name = self.message
        else:
            name = self.chip.get_station_name_string()
            if freq in self.settings.presets:
                preset = self.settings.presets.index(freq) + 1

        clock = None
        if self.clock is not None:
            minutes = self.clock // 60 % 1440
            clock = "%02d:%02d" % (minutes // 60, minutes % 60)

        self.screen.draw(
            freq, self.rssi, self.stereo, clock, self.settings.volume,
            name, preset, self.chip.get_radio_text_string(),
            self.volume_until is not None)


if __name__ == "__main__":
    Radio().run()
