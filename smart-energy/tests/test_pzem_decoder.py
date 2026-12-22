import sys
import unittest
from pathlib import Path

ESP32_MP_DIR = Path(__file__).resolve().parents[2] / "esp32" / "micropython"
sys.path.insert(0, str(ESP32_MP_DIR))

from pzem004t import build_read_input_registers_frame, modbus_crc16, parse_pzem_response


class PZEMDriverTestCase(unittest.TestCase):
    def test_build_request_frame_crc(self):
        frame = build_read_input_registers_frame(0xF8)
        self.assertEqual(len(frame), 8)
        self.assertEqual(frame[:6], bytes([0xF8, 0x04, 0x00, 0x00, 0x00, 0x0A]))
        crc = modbus_crc16(frame[:6])
        self.assertEqual(frame[6], crc & 0xFF)
        self.assertEqual(frame[7], (crc >> 8) & 0xFF)

    def test_parse_valid_25_byte_response(self):
        # Voltage=231.5V (2315 = 0x090B)
        # Current=4.250A (4250 = 0x0000109A -> lo=0x109A, hi=0x0000)
        # Power=945.0W (9450 = 0x000024EA -> lo=0x24EA, hi=0x0000)
        # Energy=70.000kWh (70000 = 0x00011170 -> lo=0x1170, hi=0x0001)
        # Freq=50.0Hz (500 = 0x01F4), PF=0.96 (96 = 0x0060), Alarm=0x0000
        body = bytes([
            0xF8, 0x04, 0x14,
            0x09, 0x0B,
            0x10, 0x9A, 0x00, 0x00,
            0x24, 0xEA, 0x00, 0x00,
            0x11, 0x70, 0x00, 0x01,
            0x01, 0xF4,
            0x00, 0x60,
            0x00, 0x00,
        ])
        crc = modbus_crc16(body)
        packet = body + bytes([crc & 0xFF, (crc >> 8) & 0xFF])

        parsed = parse_pzem_response(packet)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["voltage"], 231.5)
        self.assertEqual(parsed["current"], 4.25)
        self.assertEqual(parsed["power"], 945.0)
        self.assertEqual(parsed["energy"], 70.0)
        self.assertEqual(parsed["frequency"], 50.0)
        self.assertEqual(parsed["pf"], 0.96)
        self.assertFalse(parsed["alarm"])

    def test_reject_corrupted_crc(self):
        body = bytes([0xF8, 0x04, 0x14] + [0x00] * 20)
        bad_packet = body + bytes([0x00, 0x00])
        self.assertIsNone(parse_pzem_response(bad_packet))


if __name__ == "__main__":
    unittest.main(verbosity=2)
