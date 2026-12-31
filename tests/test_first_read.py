"""Tests for waiting for the first valid measurement after a reset.

After a reset the BME280 DATA registers return a fixed pattern until the
first normal-mode conversion completes. Reading them too early returns that
pattern instead of a measurement, so every first reading is identical and
incorrect (upstream issue #35).
"""

from i2cdevice import MockSMBus

import bme280


class ConvertingDevice(MockSMBus):
    """Mock BME280 whose DATA registers hold the reset pattern until
    `live_after` reads have been performed, then switch to live values."""

    RESET_PATTERN = [0x80, 0x00, 0x00, 0x80, 0x00, 0x00, 0x80, 0x00]
    LIVE_PATTERN = [0x56, 0x6A, 0x50, 0x84, 0xD4, 0x30, 0x62, 0xAE]

    def __init__(self, live_after=2):
        super().__init__(1)
        self.regs[0xD0] = 0x60  # Fake chip ID
        self.regs[0xF7:0xFF] = list(self.RESET_PATTERN)
        self.live_after = live_after
        self.data_reads = 0

    def read_i2c_block_data(self, i2c_address, register, length):
        if register == 0xF7:
            self.data_reads += 1
            if self.data_reads > self.live_after:
                self.regs[0xF7:0xFF] = list(self.LIVE_PATTERN)
        return super().read_i2c_block_data(i2c_address, register, length)


def test_normal_mode_waits_for_live_data():
    dev = ConvertingDevice(live_after=2)
    sensor = bme280.BME280(i2c_dev=dev)
    sensor.setup()
    # setup() must have polled DATA until it changed from the reset pattern
    assert dev.data_reads >= 2
    raw = sensor._bme280.get("DATA")
    assert raw.pressure == (0x56 << 12) | (0x6A << 4) | (0x50 >> 4)
    assert raw.temperature == (0x84 << 12) | (0xD4 << 4) | (0x30 >> 4)


def test_forced_mode_does_not_wait():
    dev = ConvertingDevice(live_after=2)
    sensor = bme280.BME280(i2c_dev=dev)
    sensor.setup(mode="forced")
    # Forced mode triggers measurements on demand in update_sensor(), so
    # setup() must not poll the DATA registers
    assert dev.data_reads == 0


def test_stuck_device_times_out():
    dev = ConvertingDevice(live_after=10000)  # never goes live
    sensor = bme280.BME280(i2c_dev=dev)
    sensor.setup()  # must return, not hang forever
    assert dev.data_reads >= 2
    assert dev.data_reads <= 110  # bounded by the one-second deadline
