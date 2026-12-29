
# RDA5807 MicroPython driver
# Converted from RDA5807_RDS by Alexander Bely
# Target: RP2040 / MicroPython

# RDS characters 0x80-0xFF (EBU Latin) reduced to plain ASCII, because the
# built-in display font has no accented letters.
RDS_TO_ASCII = (
    "aaeeiioouuNCSs!I"
    "aaeeiioouuncsgij"
    "aac%GenopEL$<^>v"
    "o123+Inuu?/o123S"
    "AAEEIIOOUURCSZDL"
    "AAEEIIOOUUrcszdl"
    "AAAOyYOOPNRCSZTd"
    "aaaowyoopnrcszt "
)


def rds_string(data):
    result = ""
    for c in data:
        if c == 0x0D:       # End of radio text
            break
        if c >= 0x80:
            result += RDS_TO_ASCII[c - 0x80]
        elif 32 <= c <= 126:
            result += chr(c)
        else:
            result += " "
    return result.rstrip()


class RDA5807:

    ADDR = 0x10
    ADDR_RANDOM = 0x11

    # Register 0x02
    DHIZ = 1 << 15
    DMUTE = 1 << 14
    BASS = 1 << 12
    SEEK = 1 << 8
    ENABLE = 1
    RDS_EN = 1 << 3
    NEW_METHOD = 1 << 2

    # Register 0x03
    WWBAND = 0b10 << 2

    # Register 0x04
    DE_50US = 1 << 11       # De-emphasis: 50 us in Europe, 75 us in the USA

    def __init__(self, i2c):
        self.i2c = i2c
        self.old_ablock = None
        self.old_flag_2a = 0
        self.ignored_group = None
        self.control = 0    # Last value written to register 0x02

        self.station_name = bytearray(b" " * 8)
        self.radio_text = bytearray(b" " * 64)
        self.unix_time = 0

    # ---------------------------------
    # I2C random register access
    # ---------------------------------

    def read_random_register(self, reg):
        self.i2c.writeto(self.ADDR_RANDOM, bytes([reg]))
        data = self.i2c.readfrom(self.ADDR_RANDOM, 2)
        return (data[0] << 8) | data[1]

    def write_random_register(self, reg, value):
        data = bytes([
            reg,
            (value >> 8) & 0xFF,
            value & 0xFF
        ])
        self.i2c.writeto(self.ADDR_RANDOM, data)

    # ---------------------------------
    # Basic radio controls
    # ---------------------------------

    def init(self, mute=False):
        value = (
            self.ENABLE |
            self.BASS |
            self.DHIZ |
            self.DMUTE |
            self.RDS_EN |
            self.NEW_METHOD
        )
        if mute:
            value &= ~self.DMUTE

        self.control = value
        self.write_random_register(0x02, value)

        value = self.read_random_register(0x03)
        value |= self.WWBAND
        self.write_random_register(0x03, value)

        value = self.read_random_register(0x04)
        value |= self.DE_50US
        self.write_random_register(0x04, value)

        value = self.read_random_register(0x07)
        value |= 1
        self.write_random_register(0x07, value)

    def set_freq(self, freq):
        """
        Set frequency in kHz.
        Example: 99500 = 99.5 MHz
        """
        if freq < 76000 or freq > 108000:
            raise ValueError("Frequency out of range")

        self.write_random_register(0x08, freq - 76000)

    def set_frequency(self, freq_mhz):
        """Set frequency in MHz, e.g. 99.5."""
        self.set_freq(round(freq_mhz * 1000))

    def set_vol(self, vol):
        if vol > 15:
            vol = 15
        if vol < 0:
            vol = 0

        value = self.read_random_register(0x05)
        value = (value & 0xFFF0) | vol
        self.write_random_register(0x05, value)

    def set_mute(self, mute):
        if mute:
            self.control &= ~self.DMUTE
        else:
            self.control |= self.DMUTE
        self.write_random_register(0x02, self.control)

    def get_signal(self):
        """Return (rssi, True if the chip detects a station here)."""
        value = self.read_random_register(0x0B)
        return (value >> 9) & 0x7F, bool(value & (1 << 8))

    def is_stereo(self):
        return bool(self.read_random_register(0x0A) & (1 << 10))

    def get_rssi(self):
        value = self.read_random_register(0x0B)
        return (value >> 9) & 0x7F

    # ---------------------------------
    # RDS block validation
    # ---------------------------------

    def clear_rds(self):
        """Forget the texts of the previous station."""
        self.old_ablock = None
        self.station_name[:] = b" " * 8
        self.radio_text[:] = b" " * 64

    def ignore_current_group(self):
        """
        Call shortly after tuning. The chip may still hold the last RDS
        group of the previous station, this prevents decoding it.
        """
        self.ignored_group = self.i2c.readfrom(self.ADDR, 14)[4:12]

    def test_a_block(self, ablock):
        if ablock == self.old_ablock:
            return 0

        self.old_ablock = ablock
        return 1

    def get_abcd2(self):
        """
        Sequential read of registers 0x0A-0x10.
        Returns (status, [A, B, C, D]).
        status:
          0 = valid new block
          1 = RDS data not ready / invalid
          2 = repeated A block
        """
        data = self.i2c.readfrom(self.ADDR, 14)

        if len(data) != 14:
            return 1, None

        if self.ignored_group is not None:
            if data[4:12] == self.ignored_group:
                return 1, None
            self.ignored_group = None

        registers = []
        for i in range(0, 14, 2):
            registers.append(
                (data[i] << 8) | data[i + 1]
            )

        # registers[0] = 0x0A
        # registers[1] = 0x0B
        # registers[2] = 0x0C
        # registers[3] = 0x0D
        # registers[4] = 0x0E
        # registers[5] = 0x0F
        # registers[6] = 0x10

        if (
            (registers[0] & 0x8000) and
            not (registers[1] & 0x000F) and
            not (registers[6] & 0xF000)
        ):
            abcd = registers[2:6]

            if self.test_a_block(abcd[0]):
                return 2, None

            return 0, abcd

        return 1, None

    # ---------------------------------
    # RDS random register reading
    # ---------------------------------

    def get_abcd(self):
        ah = self.read_random_register(0x0A)
        bh = self.read_random_register(0x0B)
        h10 = self.read_random_register(0x10)

        if (
            (ah & 0x8000) and
            not (bh & 0x000F) and
            not (h10 & 0xF000)
        ):
            abcd = [
                self.read_random_register(0x0C),
                self.read_random_register(0x0D),
                self.read_random_register(0x0E),
                self.read_random_register(0x0F)
            ]

            if self.test_a_block(abcd[0]):
                return 2, None

            return 0, abcd

        return 1, None

    # ---------------------------------
    # RDS station name
    # ---------------------------------

    def get_station_name(self):
        status, temp = self.get_abcd2()

        if status != 0:
            return status

        block_type = temp[1] >> 12

        if block_type == 0:
            index = temp[1] & 0x03

            self.station_name[index * 2] = (
                temp[3] >> 8
            ) & 0xFF

            self.station_name[index * 2 + 1] = (
                temp[3] & 0xFF
            )

            return 1

        return 2

    # ---------------------------------
    # RDS decoder
    # ---------------------------------

    def rds_decode(self):
        """
        Decode one RDS group.

        Returns:
          status bit 0: station name updated
          status bit 1: date/time updated
          status bit 2: radio text updated
          0: no valid new group
        """
        status, temp = self.get_abcd2()

        if status != 0:
            return 0

        block_type = temp[1] >> 12
        block_ver = (temp[1] >> 11) & 1

        result = 0

        # 0A / 0B - Station name
        if block_type == 0:
            index = temp[1] & 0x03

            self.station_name[index * 2] = (
                temp[3] >> 8
            ) & 0xFF

            self.station_name[index * 2 + 1] = (
                temp[3] & 0xFF
            )

            result |= 1

        # 2A - Radio text
        if block_type == 2 and block_ver == 0:

            flag_2a = temp[1] & (1 << 5)

            if flag_2a != self.old_flag_2a:
                self.old_flag_2a = flag_2a
                self.radio_text[:] = b" " * 64

            index = temp[1] & 0x0F

            self.radio_text[index * 4] = (
                temp[2] >> 8
            ) & 0xFF

            self.radio_text[index * 4 + 1] = (
                temp[2] & 0xFF
            )

            self.radio_text[index * 4 + 2] = (
                temp[3] >> 8
            ) & 0xFF

            self.radio_text[index * 4 + 3] = (
                temp[3] & 0xFF
            )

            result |= 1 << 2

        # 4A - Date and time
        if block_type == 4 and block_ver == 0:

            mjd = temp[1] & 0x03
            mjd = (mjd << 15) | (temp[2] >> 1)

            unix_time = (mjd - 40587) * 86400

            hours = (temp[3] >> 12) | (
                (temp[2] & 1) << 4
            )

            minutes = (temp[3] >> 6) & 0x3F
            if hours > 23 or minutes > 59:
                return result

            offset = temp[3] & 0x1F

            unix_time += hours * 3600 + minutes * 60

            if temp[3] & (1 << 5):
                unix_time -= offset * 1800
            else:
                unix_time += offset * 1800

            self.unix_time = unix_time
            result |= 1 << 1

        return result

    # ---------------------------------
    # RDS packet type
    # ---------------------------------

    def get_packet_type(self):
        status, temp = self.get_abcd2()

        if status != 0:
            return None

        group_type = temp[1] & 0xF000
        version = 0x0B if temp[1] & (1 << 11) else 0x0A

        return temp[0], (group_type >> 8) | version

    # ---------------------------------
    # Data access helpers
    # ---------------------------------

    def get_station_name_string(self):
        return rds_string(self.station_name)

    def get_radio_text_string(self):
        return rds_string(self.radio_text)

    def get_datetime(self):
        """
        Return (year, month, day, hour, minute)
        from decoded RDS time.
        """
        if not self.unix_time:
            return None

        import time
        t = time.gmtime(self.unix_time)

        return t[0], t[1], t[2], t[3], t[4]
