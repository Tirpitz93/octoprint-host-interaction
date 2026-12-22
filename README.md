# OctoPrint Prusa LCD Control

This plugin mirrors the firmware's current LCD in OctoPrint's **Control** panel and adds remote clockwise, counterclockwise, click and long-press controls. It uses the existing versioned `M940`/`M941` protocol and does not open a second connection to the printer.

## Compatibility and installation

- OctoPrint 2.0 or newer with its bundled **serial connector** is required. The plugin uses capability-checked private serial-connector internals because OctoPrint does not currently expose an API for unnumbered out-of-band serial writes; it fails closed if those internals or sender synchronization are unavailable.
- The firmware must include the Prusa serial LCD host-interaction commands. Other connectors, including Moonraker, are not supported.
- From this repository's root, install with `pip install ./octoprint_prusalcd`, then restart OctoPrint and confirm **Prusa LCD Control** is enabled.
- The LCD appears below the webcam in the **Control** tab; it does not replace the camera view. If webcam display is disabled, the LCD is placed in the Control panel instead. The plugin uses one request at a time and polls the screen every 3.5 seconds.

## Controls and serial limits

The four input buttons send exactly one remote event: `W` clockwise, `S` counterclockwise, `B` click and `L` long press. The raw unnumbered request is serialized against OctoPrint's actual serial send queue; normal `ok` lines and other non-LCD printer output remain available to OctoPrint. Already-sent or queued ordinary G-code keeps its ordering and cannot be bypassed by a remote event.

LCD requests are disabled during SD streaming/printing, when MeatPack is enabled, or when OctoPrint's sender queue cannot be checked safely. If this connection uses MeatPack, enable **MeatPack is active on this connection** under the plugin settings. A response timeout makes request correlation uncertain, so the plugin stops issuing requests until the printer disconnects and reconnects.

## App API

The Simple API is protected by OctoPrint authentication and additionally requires the user's `CONTROL` permission. Send an OctoPrint user API key in the `X-Api-Key` header, or use an authenticated session and its normal CSRF protections.

Get a screen snapshot:

```http
GET /api/plugin/prusalcd
X-Api-Key: <octoprint-user-api-key>
```

The JSON response contains `version`, `width`, `height`, `rows` (one array of byte values per row), and `glyphs` (eight arrays of eight 5-bit row values).

Send one input event:

```http
POST /api/plugin/prusalcd
Content-Type: application/json
X-Api-Key: <octoprint-user-api-key>

{"command":"input","flag":"B"}
```

Only a single uppercase `W`, `S`, `B` or `L` flag is accepted. `409` means OctoPrint's sender is busy; `503` means the connector or safety checks are unavailable; `504` means the response timed out and reconnection is required before retrying. Apps such as Printoid can call this API only if they support custom OctoPrint plugin API requests; installing this plugin does not add native Printoid controls automatically.

## Tests

Run the plugin's standard-library tests from the repository root:

```sh
PYTHONPATH=octoprint_prusalcd python3 -m unittest discover -s octoprint_prusalcd/tests -v
```

Run the Control-tab placement checks with Node.js:

```sh
node --test octoprint_prusalcd/tests/test_prusalcd_layout.js
```
