
from machine import Pin, I2C, SPI
from rda5807 import RDA5807
from st7567 import ST7567
import time

# ESP32-C3 I2C
i2c = I2C(
    0,
    sda=Pin(8),
    scl=Pin(9),
    freq=40000
)

spi = SPI(
    0,
    baudrate=200000,
    polarity=0,
    phase=0,
    sck=Pin(2),
    mosi=Pin(3),
)

lcd = ST7567(
    spi=spi,
    cs=5,
    dc=4,
    rst=6,
    bl=11,
)

# Initialize display
lcd.fill(0)
lcd.text("Hello, world!", 0, 0, 1)
lcd.text("RP2040 + ST7567", 0, 16, 1)
lcd.rect(0, 32, 100, 28, 1)
lcd.line(0, 32, 99, 59, 1)
lcd.show()

# Initialize radio
radio = RDA5807(i2c)

print("Initializing RDA5807...")

print("I2C devices:", [hex(x) for x in i2c.scan()])

radio.init()
time.sleep_ms(100)

radio.set_frequency(93.7)
radio.set_vol(6)

print("Radio started: 99.5 MHz")

while True:

    rds_status = radio.rds_decode()

    if rds_status & 1:
        print("Station:", radio.get_station_name_string())

    if rds_status & 4:
        print("Radio text:", radio.get_radio_text_string())

    if rds_status & 2:
        print("RDS time:", radio.get_datetime())

    print("RSSI:", radio.get_rssi())

    time.sleep_ms(100)
