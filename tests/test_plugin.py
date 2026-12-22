import importlib
import sys
import types
import unittest


class ApiAbort(Exception):
    def __init__(self, status, description):
        super().__init__(description)
        self.status = status


class PluginApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._original_modules = {}
        for name in ("flask", "octoprint", "octoprint.plugin", "octoprint.access", "octoprint.access.permissions"):
            cls._original_modules[name] = sys.modules.get(name)

        flask = types.ModuleType("flask")
        flask.jsonify = lambda value: value
        flask.abort = lambda status, description="": (_ for _ in ()).throw(ApiAbort(status, description))

        octoprint = types.ModuleType("octoprint")
        octoprint.__path__ = []
        plugin_module = types.ModuleType("octoprint.plugin")
        for mixin_name in ("AssetPlugin", "EventHandlerPlugin", "SettingsPlugin", "SimpleApiPlugin", "TemplatePlugin"):
            setattr(plugin_module, mixin_name, type(mixin_name, (), {}))
        octoprint.plugin = plugin_module

        access = types.ModuleType("octoprint.access")
        access.__path__ = []
        permissions_module = types.ModuleType("octoprint.access.permissions")

        class ControlPermission:
            allowed = True

            @classmethod
            def can(cls):
                return cls.allowed

        permissions_module.Permissions = types.SimpleNamespace(CONTROL=ControlPermission)
        octoprint.access = access

        sys.modules["flask"] = flask
        sys.modules["octoprint"] = octoprint
        sys.modules["octoprint.plugin"] = plugin_module
        sys.modules["octoprint.access"] = access
        sys.modules["octoprint.access.permissions"] = permissions_module
        sys.modules.pop("octoprint_prusalcd.plugin", None)
        cls.plugin_module = importlib.import_module("octoprint_prusalcd.plugin")
        cls.control_permission = permissions_module.Permissions.CONTROL

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop("octoprint_prusalcd.plugin", None)
        for name, original in cls._original_modules.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original

    def setUp(self):
        self.plugin = self.plugin_module.PrusaLcdPlugin()
        self.bridge = FakeBridge()
        self.plugin._bridge = self.bridge
        self.control_permission.allowed = True

    def test_api_is_protected_and_requires_control(self):
        self.assertTrue(self.plugin.is_api_protected())
        self.assertFalse(self.plugin.is_api_adminonly())
        self.control_permission.allowed = False
        with self.assertRaises(ApiAbort) as error:
            self.plugin.on_api_command("input", {"flag": "B"})
        self.assertEqual(error.exception.status, 403)
        self.assertEqual(self.bridge.inputs, [])

    def test_api_accepts_only_single_supported_flag(self):
        for flag in ("", "WS", "w", "X", None):
            with self.subTest(flag=flag), self.assertRaises(ApiAbort) as error:
                self.plugin.on_api_command("input", {"flag": flag})
            self.assertEqual(error.exception.status, 400)
        self.assertEqual(self.bridge.inputs, [])

    def test_api_passes_valid_remote_input_and_gets_snapshot(self):
        self.assertEqual(self.plugin.on_api_command("input", {"flag": "L"}), {"status": "ok"})
        self.assertEqual(self.bridge.inputs, ["L"])
        self.assertEqual(self.plugin.on_api_get(None), {"width": 20})

    def test_control_panel_template_and_meatpack_setting(self):
        templates = self.plugin.get_template_configs()
        template_types = [template["type"] for template in templates]
        self.assertIn("generic", template_types)
        self.assertNotIn("webcam", template_types)
        generic_template = next(template for template in templates if template["type"] == "generic")
        self.assertEqual(generic_template["template"], "prusalcd_generic.jinja2")
        self.assertEqual(self.plugin.get_settings_defaults(), {"meatpack_active": False})

    def test_serial_connection_uses_octoprint_current_connection(self):
        serial_connection = types.SimpleNamespace(connector="serial")
        self.plugin._printer = types.SimpleNamespace(current_connection=serial_connection)

        self.assertIs(self.plugin._serial_connection(), serial_connection)


class FakeBridge:
    def __init__(self):
        self.inputs = []

    def input(self, flag):
        self.inputs.append(flag)
        return {"status": "ok"}

    def snapshot(self):
        return {"width": 20}


if __name__ == "__main__":
    unittest.main()
