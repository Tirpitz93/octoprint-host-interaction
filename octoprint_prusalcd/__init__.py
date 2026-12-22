__plugin_name__ = "Prusa LCD Control"
__plugin_pythoncompat__ = ">=3.9,<4"

try:
    from .plugin import PrusaLcdPlugin
except ModuleNotFoundError as exc:
    if exc.name not in ("flask", "octoprint"):
        raise
    __plugin_implementation__ = None
    __plugin_hooks__ = {}
else:
    __plugin_implementation__ = PrusaLcdPlugin()
    __plugin_hooks__ = {
        "octoprint.comm.protocol.gcode.received": __plugin_implementation__.received_hook,
    }
