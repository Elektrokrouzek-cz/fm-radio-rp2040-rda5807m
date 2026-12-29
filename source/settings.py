# Settings stored in flash: last station, volume and presets

import json
import os
from time import ticks_diff

FILE = "settings.json"
TEMP_FILE = "settings.tmp"
SAVE_DELAY_MS = 5000    # Wait for the last change, to save the flash

FREQ_MIN = 87500        # kHz
FREQ_MAX = 108000


def valid_freq(freq):
    return isinstance(freq, int) and FREQ_MIN <= freq <= FREQ_MAX


class Settings:

    def __init__(self):
        self.freq = 93700
        self.volume = 6
        self.presets = [None] * 4
        self.dirty = False
        self.changed_at = 0
        self.load()

    def load(self):
        try:
            with open(FILE) as f:
                data = json.load(f)
            freq = data["freq"]
            volume = data["volume"]
            presets = data["presets"]
            if valid_freq(freq):
                self.freq = freq
            if isinstance(volume, int) and 0 <= volume <= 15:
                self.volume = volume
            for i in range(4):
                if valid_freq(presets[i]):
                    self.presets[i] = presets[i]
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            print("No valid settings, using defaults")

    def changed(self, now):
        self.dirty = True
        self.changed_at = now

    def update(self, now):
        if self.dirty and ticks_diff(now, self.changed_at) >= SAVE_DELAY_MS:
            self.save()

    def save(self):
        if not self.dirty:
            return
        self.dirty = False
        try:
            # Write a new file first, so that a power loss during writing
            # cannot destroy the old one
            with open(TEMP_FILE, "w") as f:
                json.dump({
                    "freq": self.freq,
                    "volume": self.volume,
                    "presets": self.presets,
                }, f)
            os.rename(TEMP_FILE, FILE)
        except OSError as e:
            print("Cannot save settings:", e)
