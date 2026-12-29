# Radio screen, 128x64 pixels
#
#  y  0  signal, stereo, clock, volume
#  y 11  frequency in large digits
#  y 40  station name (or a message) and preset number
#  y 56  radio text, long text is shown in pages of whole words
#        (the LCD is too slow for smooth scrolling, it would be blurry)

from time import ticks_ms, ticks_diff

# Segments of digits 0-9, bit 0 = A (top) ... bit 6 = G (middle)
DIGITS = (0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F)
DIGIT_Y = 11
SEGMENTS = (            # x, y, width, height
    (2, 0, 12, 4),      # A
    (12, 2, 4, 11),     # B
    (12, 13, 4, 11),    # C
    (2, 22, 12, 4),     # D
    (0, 13, 4, 11),     # E
    (0, 2, 4, 11),      # F
    (2, 11, 12, 4),     # G
)

SIGNAL_LEVELS = (15, 25, 35, 45, 55)    # RSSI for 1-5 bars
LINE_CHARS = 16
PAGE_MS = 2500                          # Time to read one page of radio text


def split_text(text):
    """Split text into lines of whole words that fit the display."""
    lines = []
    line = ""
    for word in text.split():
        if line and len(line) + 1 + len(word) <= LINE_CHARS:
            line += " " + word
            continue
        if line:
            lines.append(line)
        while len(word) > LINE_CHARS:
            lines.append(word[:LINE_CHARS])
            word = word[LINE_CHARS:]
        line = word
    if line:
        lines.append(line)
    return lines


class Screen:

    def __init__(self, lcd):
        self.lcd = lcd
        self.reset_text()

    def reset_text(self):
        """Start again from the first page of radio text."""
        self.page = 0
        self.page_at = ticks_ms()

    def draw(self, freq, rssi, stereo, clock, volume,
             name, preset, text, volume_bar):
        lcd = self.lcd
        lcd.fill(0)

        self.draw_signal(rssi)
        if stereo:
            lcd.text("ST", 22, 0)
        if clock:
            lcd.text(clock, 46, 0)
        label = "V%d" % volume
        lcd.text(label, 128 - 8 * len(label), 0)

        self.draw_frequency(freq)

        if volume_bar:
            lcd.text("VOL", 0, 40)
            lcd.rect(32, 40, 94, 8)
            lcd.rect(34, 42, volume * 6, 4, 1, True)
        else:
            lcd.text(name, 0, 40)
            if preset:
                lcd.text("P%d" % preset, 112, 40)

        lcd.hline(0, 51, 128)
        self.draw_pages(text, 56)
        lcd.show_changed()

    def draw_message(self, line1, line2=""):
        self.lcd.fill(0)
        self.lcd.text(line1, 0, 24)
        self.lcd.text(line2, 0, 40)
        self.lcd.show_changed()

    def draw_signal(self, rssi):
        for i in range(5):
            height = 2 + i if rssi >= SIGNAL_LEVELS[i] else 1
            self.lcd.rect(i * 4, 7 - height, 3, height, 1, True)

    def draw_frequency(self, freq):
        mhz = freq // 1000
        if mhz >= 100:
            self.draw_digit(mhz // 100, 2)
        self.draw_digit(mhz // 10 % 10, 21)
        self.draw_digit(mhz % 10, 40)
        self.lcd.rect(59, DIGIT_Y + 22, 4, 4, 1, True)
        self.draw_digit(freq // 100 % 10, 66)
        self.lcd.text("MHz", 92, DIGIT_Y + 18)

    def draw_digit(self, digit, x):
        for i in range(7):
            if DIGITS[digit] & (1 << i):
                sx, sy, w, h = SEGMENTS[i]
                self.lcd.rect(x + sx, DIGIT_Y + sy, w, h, 1, True)

    def draw_pages(self, text, y):
        lines = split_text(text)
        if not lines:
            self.reset_text()
            return
        now = ticks_ms()
        if ticks_diff(now, self.page_at) >= PAGE_MS:
            self.page_at = now
            self.page += 1
        if self.page >= len(lines):
            self.page = 0
        self.lcd.text(lines[self.page], 0, y)
