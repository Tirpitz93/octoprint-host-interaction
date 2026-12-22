import queue
import threading
import unittest
from types import SimpleNamespace

from octoprint_prusalcd.bridge import (
    BridgeBusy,
    BridgeProtocolError,
    BridgeTimeout,
    BridgeUnavailable,
    SerialLcdBridge,
)
from octoprint_prusalcd.protocol import ProtocolError, input_command, parse_snapshot
from octoprint_prusalcd.transport import (
    SerialBusy,
    SerialConnectorTransport,
    SerialUnavailable,
    SerialWriteUncertain,
)


def snapshot_frame(width=2, height=1):
    lines = ["LCD V1 {} {}".format(width, height)]
    lines.extend("LCD R{} {}".format(row, "00" * width) for row in range(height))
    lines.extend("LCD G{} {}".format(slot, "0000000000000000") for slot in range(8))
    lines.append("LCD END")
    return lines


class ProtocolTests(unittest.TestCase):
    def test_snapshot_parses_rows_and_all_glyphs(self):
        lines = snapshot_frame()
        lines[1] = "LCD R0 0020"
        lines[2] = "LCD G0 1104000000000010"

        screen = parse_snapshot(lines)

        self.assertEqual((screen["width"], screen["height"]), (2, 1))
        self.assertEqual(screen["rows"], [[0, 32]])
        self.assertEqual(screen["glyphs"][0], [0x11, 0x04, 0, 0, 0, 0, 0, 0x10])
        self.assertEqual(len(screen["glyphs"]), 8)

    def test_snapshot_rejects_bad_order_size_and_bounds(self):
        wrong_order = snapshot_frame()
        wrong_order[1] = "LCD R1 0000"
        with self.assertRaises(ProtocolError):
            parse_snapshot(wrong_order)

        wrong_size = snapshot_frame()
        wrong_size[1] = "LCD R0 00"
        with self.assertRaises(ProtocolError):
            parse_snapshot(wrong_size)

        too_large = snapshot_frame(width=41)
        with self.assertRaises(ProtocolError):
            parse_snapshot(too_large)

    def test_input_command_accepts_only_one_protocol_flag(self):
        self.assertEqual([input_command(flag) for flag in "WSBL"], ["M941 W", "M941 S", "M941 B", "M941 L"])
        for invalid in ("", "WS", "w", "M941 B", None):
            with self.subTest(flag=invalid), self.assertRaises(ProtocolError):
                input_command(invalid)


class BridgeTests(unittest.TestCase):
    def make_bridge(self, writer, timeout=0.1):
        return SerialLcdBridge(writer, timeout=timeout)

    def test_snapshot_consumes_only_lcd_lines(self):
        bridge = None

        def writer(command):
            self.assertEqual(command, "M940")
            for line in snapshot_frame():
                self.assertIsNone(bridge.ingest_line(line + "\r\n"))

        bridge = self.make_bridge(writer)
        self.assertEqual(bridge.ingest_line("ok\n"), "ok\n")
        self.assertEqual(bridge.snapshot()["rows"], [[0, 0]])

    def test_input_ack_and_interleaved_ok(self):
        bridge = None

        def writer(command):
            self.assertEqual(command, "M941 L")
            self.assertEqual(bridge.ingest_line("ok\n"), "ok\n")
            self.assertIsNone(bridge.ingest_line("LCD OK\r\n"))

        bridge = self.make_bridge(writer)
        self.assertEqual(bridge.input("L"), {"status": "ok", "flag": "L"})

    def test_bad_input_does_not_write(self):
        writes = []
        bridge = self.make_bridge(writes.append)
        with self.assertRaises(BridgeProtocolError):
            bridge.input("WB")
        self.assertEqual(writes, [])

    def test_malformed_snapshot_fails_without_losing_normal_output(self):
        bridge = None

        def writer(_command):
            for line in snapshot_frame():
                if line.startswith("LCD R0"):
                    line = "LCD R4 0000"
                bridge.ingest_line(line)

        bridge = self.make_bridge(writer)
        with self.assertRaises(BridgeProtocolError):
            bridge.snapshot()
        self.assertEqual(bridge.ingest_line("ok\n"), "ok\n")

    def test_timeout_poison_requires_reset_and_swallows_late_frames(self):
        writes = []
        bridge = self.make_bridge(writes.append, timeout=0.02)
        with self.assertRaises(BridgeTimeout):
            bridge.snapshot()
        self.assertIsNone(bridge.ingest_line("LCD OK\n"))
        with self.assertRaises(BridgeUnavailable):
            bridge.input("B")
        self.assertEqual(writes, ["M940"])

        bridge.reset()
        bridge._write_line = lambda command: bridge.ingest_line("LCD OK\n")
        self.assertEqual(bridge.input("B")["status"], "ok")

    def test_only_one_request_can_be_pending(self):
        started = threading.Event()
        bridge = self.make_bridge(lambda _command: started.set(), timeout=0.1)
        errors = []

        def request():
            try:
                bridge.input("W")
            except Exception as exc:
                errors.append(exc)

        worker = threading.Thread(target=request)
        worker.start()
        self.assertTrue(started.wait(1))
        with self.assertRaises(BridgeBusy):
            bridge.snapshot()
        worker.join(1)
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], BridgeTimeout)

    def test_write_failure_poisoned_until_reset(self):
        bridge = self.make_bridge(lambda _command: (_ for _ in ()).throw(OSError("closed")))
        with self.assertRaises(BridgeUnavailable):
            bridge.snapshot()
        with self.assertRaises(BridgeUnavailable):
            bridge.snapshot()
        bridge.reset()

    def test_prewrite_unavailability_can_be_retried(self):
        attempts = []
        bridge = None

        def writer(_command):
            attempts.append(None)
            if len(attempts) == 1:
                raise SerialUnavailable("connector not ready")
            bridge.ingest_line("LCD OK\n")

        bridge = self.make_bridge(writer)
        with self.assertRaises(BridgeUnavailable):
            bridge.input("B")

        self.assertEqual(bridge.input("B"), {"status": "ok", "flag": "B"})
        self.assertEqual(len(attempts), 2)


class SerialTransportTests(unittest.TestCase):
    def make_transport(self, streaming=False, sd_printing=False, meatpack=False):
        serial = SimpleNamespace(is_open=True, writes=[], write=lambda data: len(data))
        comm = SimpleNamespace(
            _serial=serial,
            _send_queue=queue.Queue(),
            isStreaming=lambda: streaming,
            isSdPrinting=lambda: sd_printing,
        )
        connection = SimpleNamespace(connector="serial", _comm=comm)
        transport = SerialConnectorTransport(lambda: connection, lambda: meatpack)
        return transport, serial, comm, connection

    def test_raw_write_uses_exact_ascii_command(self):
        transport, serial, _comm, _connection = self.make_transport()
        serial.write = lambda data: serial.writes.append(data) or len(data)

        transport.write_line("M941 W")

        self.assertEqual(serial.writes, [b"M941 W\n"])

    def test_busy_octoprint_queue_blocks_write(self):
        transport, serial, comm, _connection = self.make_transport()
        comm._send_queue.put("ordinary")

        with self.assertRaises(SerialBusy):
            transport.write_line("M940")
        self.assertEqual(serial.writes, [])

    def test_nonserial_meatpack_sd_and_closed_connections_fail_closed(self):
        for options in (
            {"meatpack": True},
            {"streaming": True},
            {"sd_printing": True},
        ):
            transport, _serial, _comm, _connection = self.make_transport(**options)
            with self.subTest(options=options), self.assertRaises(SerialUnavailable):
                transport.write_line("M940")

        transport, _serial, _comm, connection = self.make_transport()
        connection.connector = "moonraker"
        with self.assertRaises(SerialUnavailable):
            transport.write_line("M940")

        transport, serial, _comm, _connection = self.make_transport()
        serial.is_open = False
        with self.assertRaises(SerialUnavailable):
            transport.write_line("M940")

    def test_command_injection_and_partial_write_are_rejected(self):
        transport, serial, _comm, _connection = self.make_transport()
        for command in ("M941 WS", "M940\nM112", "M941 X"):
            with self.subTest(command=command), self.assertRaises(SerialUnavailable):
                transport.write_line(command)

        serial.write = lambda _data: 1
        with self.assertRaises(SerialWriteUncertain):
            transport.write_line("M940")

        serial.write = lambda _data: (_ for _ in ()).throw(OSError("closed"))
        with self.assertRaises(SerialWriteUncertain):
            transport.write_line("M940")

    def test_missing_sender_state_is_not_assumed_safe(self):
        transport, _serial, comm, _connection = self.make_transport()
        del comm.isStreaming
        with self.assertRaises(SerialUnavailable):
            transport.write_line("M940")


if __name__ == "__main__":
    unittest.main()
