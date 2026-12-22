import threading

from .protocol import ProtocolError, input_command, is_error_line, parse_snapshot
from .transport import SerialBusy, SerialUnavailable, SerialWriteUncertain


class BridgeError(Exception):
    pass


class BridgeBusy(BridgeError):
    pass


class BridgeUnavailable(BridgeError):
    pass


class BridgeTimeout(BridgeError):
    pass


class BridgeProtocolError(BridgeError):
    pass


class SerialLcdBridge:
    def __init__(self, write_line, timeout=3.0):
        self._write_line = write_line
        self._timeout = timeout
        self._request_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._pending = None
        self._poisoned = False

    def snapshot(self):
        return self._exchange("M940", "snapshot")

    def input(self, flag):
        try:
            command = input_command(flag)
        except ProtocolError as exc:
            raise BridgeProtocolError(str(exc)) from exc
        self._exchange(command, "input")
        return {"status": "ok", "flag": flag}

    def ingest_line(self, line):
        if not isinstance(line, str):
            return line
        frame_line = line.rstrip("\r\n")
        with self._state_lock:
            transaction = self._pending
            if transaction is None:
                return None if self._poisoned and frame_line.startswith("LCD ") else line
            if not frame_line.startswith("LCD "):
                return line

            transaction["lines"].append(frame_line)
            if len(transaction["lines"]) > 20:
                self._finish(transaction, error="LCD frame exceeds the line limit")
            elif is_error_line(frame_line):
                self._finish(transaction, error="Firmware rejected the request: " + frame_line[8:])
            elif transaction["kind"] == "input":
                if frame_line == "LCD OK":
                    self._finish(transaction, result=True)
                else:
                    self._finish(transaction, error="Unexpected LCD response to input request")
            elif frame_line == "LCD END":
                try:
                    result = parse_snapshot(transaction["lines"])
                except ProtocolError as exc:
                    self._finish(transaction, error=str(exc))
                else:
                    self._finish(transaction, result=result)
            return None

    def reset(self):
        with self._state_lock:
            pending = self._pending
            self._pending = None
            self._poisoned = False
            if pending is not None:
                pending["error"] = "Serial connection changed during the request"
                pending["event"].set()

    def _exchange(self, command, kind):
        if not self._request_lock.acquire(False):
            raise BridgeBusy("Another LCD request is already in progress")

        transaction = {"kind": kind, "lines": [], "event": threading.Event()}
        try:
            with self._state_lock:
                if self._poisoned:
                    raise BridgeUnavailable("LCD request state is uncertain; reconnect the printer")
                self._pending = transaction

            try:
                self._write_line(command)
            except SerialBusy as exc:
                with self._state_lock:
                    if self._pending is transaction:
                        self._pending = None
                raise BridgeBusy(str(exc)) from exc
            except SerialUnavailable as exc:
                with self._state_lock:
                    if self._pending is transaction:
                        self._pending = None
                raise BridgeUnavailable(str(exc)) from exc
            except (SerialWriteUncertain, OSError) as exc:
                with self._state_lock:
                    self._poisoned = True
                    if self._pending is transaction:
                        self._pending = None
                raise BridgeUnavailable(str(exc)) from exc
            except Exception as exc:
                with self._state_lock:
                    self._poisoned = True
                    if self._pending is transaction:
                        self._pending = None
                raise BridgeUnavailable("Could not write an LCD request") from exc

            if not transaction["event"].wait(self._timeout):
                with self._state_lock:
                    self._poisoned = True
                    if self._pending is transaction:
                        self._pending = None
                raise BridgeTimeout("Timed out waiting for the LCD response; reconnect to retry")

            with self._state_lock:
                if transaction.get("error"):
                    raise BridgeProtocolError(transaction["error"])
                if "result" not in transaction:
                    raise BridgeUnavailable("Serial connection changed during the request")
                return transaction["result"]
        finally:
            self._request_lock.release()

    @staticmethod
    def _finish(transaction, result=None, error=None):
        transaction["result"] = result
        transaction["error"] = error
        transaction["event"].set()
