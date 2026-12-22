"""
PZEM-004T v3.0 Modbus-RTU Driver for MicroPython (ESP32-WROOM-32).

Reads all 10 input registers (0x0000 - 0x0009) in a single Modbus-RTU frame:
  - Voltage (V)
  - Current (A)
  - Active Power (W)
  - Accumulated Energy (kWh)
  - Frequency (Hz)
  - Power Factor (0.00 - 1.00)
  - High-Power Alarm Flag
"""

import time


def modbus_crc16(data: bytes) -> int:
    """Computes standard Modbus-RTU CRC-16 (polynomial 0xA001, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def build_read_input_registers_frame(slave_addr: int = 0xF8) -> bytes:
    """Builds the 8-byte Modbus-RTU frame to read 10 input registers from 0x0000."""
    payload = bytes([slave_addr & 0xFF, 0x04, 0x00, 0x00, 0x00, 0x0A])
    crc = modbus_crc16(payload)
    return payload + bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def parse_pzem_response(frame: bytes):
    """Validates a 25-byte PZEM-004T v3.0 response and returns a telemetry dict or None."""
    if not frame or len(frame) < 25:
        return None

    # Locate valid header in case leading noise byte exists
    for offset in range(len(frame) - 24):
        chunk = frame[offset : offset + 25]
        if chunk[1] != 0x04 or chunk[2] != 0x14:
            continue

        expected_crc = modbus_crc16(chunk[:23])
        received_crc = chunk[23] | (chunk[24] << 8)
        if expected_crc != received_crc:
            continue

        def u16(idx: int) -> int:
            return (chunk[idx] << 8) | chunk[idx + 1]

        def u32(idx: int) -> int:
            low_word = (chunk[idx] << 8) | chunk[idx + 1]
            high_word = (chunk[idx + 2] << 8) | chunk[idx + 3]
            return (high_word << 16) | low_word

        return {
            "voltage": round(u16(3) / 10.0, 1),
            "current": round(u32(5) / 1000.0, 3),
            "power": round(u32(9) / 10.0, 1),
            "energy": round(u32(13) / 1000.0, 3),
            "frequency": round(u16(17) / 10.0, 1),
            "pf": round(u16(19) / 100.0, 2),
            "alarm": u16(21) == 0xFFFF,
        }

    return None


class PZEM004TReader:
    """Reads multiple PZEM-004T meters sequentially using ESP32 UART pin multiplexing."""

    def __init__(self, uart_id: int = 2, slave_addr: int = 0xF8):
        self.uart_id = uart_id
        self.slave_addr = slave_addr
        self.request_frame = build_read_input_registers_frame(slave_addr)

    def read_pins(self, rx_pin: int, tx_pin: int, timeout_ms: int = 450):
        """Re-routes ESP32 UART2 to (rx_pin, tx_pin), polls one PZEM meter, and parses reply."""
        from machine import UART  # Imported lazily so unit tests can run on CPython

        uart = UART(self.uart_id, baudrate=9600, bits=8, parity=None, stop=1, rx=rx_pin, tx=tx_pin)
        try:
            # Drain any stale RX buffer bytes
            while uart.any():
                uart.read()

            uart.write(self.request_frame)
            deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
            buf = bytearray()

            while time.ticks_diff(deadline, time.ticks_ms()) > 0:
                if uart.any():
                    chunk = uart.read()
                    if chunk:
                        buf.extend(chunk)
                        if len(buf) >= 25:
                            parsed = parse_pzem_response(bytes(buf))
                            if parsed is not None:
                                return parsed
                time.sleep_ms(15)

            return parse_pzem_response(bytes(buf))
        finally:
            try:
                uart.deinit()
            except Exception:
                pass
