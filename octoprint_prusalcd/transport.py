import re


_ALLOWED_COMMAND = re.compile(r"(?:M940|M941 [WSBL])\Z")


class SerialUnavailable(RuntimeError):
    pass


class SerialBusy(RuntimeError):
    pass


class SerialWriteUncertain(RuntimeError):
    pass


class SerialConnectorTransport:
    def __init__(self, connection_getter, meatpack_enabled=lambda: False):
        self._connection_getter = connection_getter
        self._meatpack_enabled = meatpack_enabled

    def write_line(self, command):
        if not isinstance(command, str) or _ALLOWED_COMMAND.fullmatch(command) is None:
            raise SerialUnavailable("Only M940 and one-flag M941 requests are supported")
        if self._meatpack_enabled():
            raise SerialUnavailable("LCD requests are disabled while MeatPack is enabled")

        connection = self._connection_getter()
        if connection is None or getattr(connection, "connector", None) != "serial":
            raise SerialUnavailable("A connected OctoPrint serial connector is required")
        comm = getattr(connection, "_comm", None)
        if comm is None:
            raise SerialUnavailable("OctoPrint serial connector internals are unavailable")

        is_streaming = getattr(comm, "isStreaming", None)
        is_sd_printing = getattr(comm, "isSdPrinting", None)
        if not callable(is_streaming) or not callable(is_sd_printing):
            raise SerialUnavailable("Cannot verify OctoPrint SD transfer state")
        if is_streaming() or is_sd_printing():
            raise SerialUnavailable("LCD requests are disabled during SD transfers")

        serial = getattr(comm, "_serial", None)
        if serial is None or getattr(serial, "is_open", None) is not True:
            raise SerialUnavailable("OctoPrint serial connection is not open")
        send_queue = getattr(comm, "_send_queue", None)
        queue_mutex = getattr(send_queue, "mutex", None)
        if queue_mutex is None or not hasattr(send_queue, "unfinished_tasks"):
            raise SerialUnavailable("Cannot safely synchronize with OctoPrint's serial sender")

        payload = (command + "\n").encode("ascii")
        with queue_mutex:
            if send_queue.unfinished_tasks:
                raise SerialBusy("OctoPrint has a queued or in-flight serial write")
            try:
                written = serial.write(payload)
            except Exception as exc:
                raise SerialWriteUncertain("OctoPrint serial write failed") from exc
            if written != len(payload):
                raise SerialWriteUncertain("OctoPrint serial write was incomplete")
