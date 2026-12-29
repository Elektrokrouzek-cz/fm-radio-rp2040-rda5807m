from machine import Pin, SPI
import framebuf
import time


class ST7567:
    WIDTH = 128
    HEIGHT = 64

    def __init__(
        self,
        spi,
        cs,
        dc,
        rst,
        bl=None,
    ):
        self.spi = spi
        self.cs = Pin(cs, Pin.OUT, value=1)
        self.dc = Pin(dc, Pin.OUT, value=1)
        self.rst = Pin(rst, Pin.OUT, value=1)
        self.bl = Pin(bl, Pin.OUT) if bl is not None else None

        self.buffer = bytearray(self.WIDTH * self.HEIGHT // 8)
        self.sent = bytearray(len(self.buffer))  # What the LCD shows now
        self.fb = framebuf.FrameBuffer(
            self.buffer,
            self.WIDTH,
            self.HEIGHT,
            framebuf.MONO_VLSB,
        )

        self.reset()
        self.init_display()

        if self.bl is not None:
            self.bl.value(0)

        self.fill(0)
        self.show()

    def reset(self):
        self.rst.value(1)
        time.sleep_ms(10)
        self.rst.value(0)
        time.sleep_ms(10)
        self.rst.value(1)
        time.sleep_ms(10)

    def command(self, cmd):
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(bytes([cmd & 0xFF]))
        self.cs.value(1)

    def init_display(self):
        # Ported from the EastRising ERM12864 demo
        commands = (
            0xA2,  # Bias: 1/9
            0xA1,  # ADC select
            0xA6,  # Normal display
            0xC8,  # Reverse COM scan
            0xF8,  # Booster ratio command
            0x00,  # Booster ratio: 4x
            0x2F,  # Power control
            0x26,  # Resistor ratio
            0x81,  # Electronic volume command
            12,    # Electronic volume value
            0x40,  # Start line = 0
            0xAF,  # Display ON
        )

        for cmd in commands:
            self.command(cmd)

    def show(self):
        # 8 pages, 8 vertical pixels per page
        for page in range(8):
            self.show_page(page)

    def show_changed(self):
        # Much faster than show() when only a part of the screen changed
        for page in range(8):
            start = page * 128
            if self.buffer[start:start + 128] != self.sent[start:start + 128]:
                self.show_page(page)

    def show_page(self, page):
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(bytes((
            0xB0 + page,  # Page address
            0x04,         # Low column address = 4
            0x10,         # High column address = 0
        )))

        self.dc.value(1)
        start = page * 128
        data = self.buffer[start:start + 128]
        self.spi.write(data)
        self.cs.value(1)
        self.sent[start:start + 128] = data

    def fill(self, color):
        self.fb.fill(color)

    def pixel(self, x, y, color=None):
        if color is None:
            return self.fb.pixel(x, y)
        self.fb.pixel(x, y, color)

    def text(self, string, x, y, color=1):
        self.fb.text(string, x, y, color)

    def hline(self, x, y, width, color=1):
        self.fb.hline(x, y, width, color)

    def vline(self, x, y, height, color=1):
        self.fb.vline(x, y, height, color)

    def line(self, x1, y1, x2, y2, color=1):
        self.fb.line(x1, y1, x2, y2, color)

    def rect(self, x, y, width, height, color=1, fill=False):
        self.fb.rect(x, y, width, height, color, fill)

    def invert(self):
        self.command(0xA7)
