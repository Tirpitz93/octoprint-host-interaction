import flask
import octoprint.plugin
from octoprint.access.permissions import Permissions

from .bridge import BridgeBusy, BridgeError, BridgeTimeout, SerialLcdBridge
from .transport import SerialConnectorTransport


class PrusaLcdPlugin(
    octoprint.plugin.AssetPlugin,
    octoprint.plugin.EventHandlerPlugin,
    octoprint.plugin.SettingsPlugin,
    octoprint.plugin.SimpleApiPlugin,
    octoprint.plugin.TemplatePlugin,
):
    def __init__(self):
        self._transport = SerialConnectorTransport(
            self._serial_connection,
            meatpack_enabled=lambda: self._settings.get_boolean(["meatpack_active"]),
        )
        self._bridge = SerialLcdBridge(self._transport.write_line)

    def get_settings_defaults(self):
        return {"meatpack_active": False}

    def get_template_configs(self):
        return [
            {"type": "generic", "template": "prusalcd_generic.jinja2", "custom_bindings": True},
            {"type": "settings", "custom_bindings": False},
        ]

    def get_assets(self):
        return {
            "js": ["js/prusalcd.js"],
            "css": ["css/prusalcd.css"],
        }

    def get_api_commands(self):
        return {"input": ["flag"]}

    def is_api_protected(self):
        return True

    def is_api_adminonly(self):
        return False

    def on_api_get(self, request):
        self._require_control()
        return flask.jsonify(self._request(self._bridge.snapshot))

    def on_api_command(self, command, data):
        self._require_control()
        if command != "input" or not isinstance(data, dict):
            flask.abort(400, description="Expected an input command and one flag")
        flag = data.get("flag")
        if flag not in ("W", "S", "B", "L"):
            flask.abort(400, description="flag must be exactly one of W, S, B or L")
        return flask.jsonify(self._request(lambda: self._bridge.input(flag)))

    def received_hook(self, comm_instance, line, *args, **kwargs):
        return self._bridge.ingest_line(line)

    def on_event(self, event, payload):
        if event in ("Connected", "Disconnected"):
            self._bridge.reset()

    @staticmethod
    def _require_control():
        if not Permissions.CONTROL.can():
            flask.abort(403, description="The CONTROL permission is required")

    @staticmethod
    def _request(callback):
        try:
            return callback()
        except BridgeBusy as exc:
            flask.abort(409, description=str(exc))
        except BridgeTimeout as exc:
            flask.abort(504, description=str(exc))
        except BridgeError as exc:
            flask.abort(503, description=str(exc))

    def _serial_connection(self):
        printer = getattr(self, "_printer", None)
        connection = getattr(printer, "current_connection", None)
        if getattr(connection, "connector", None) == "serial":
            return connection
        return None
