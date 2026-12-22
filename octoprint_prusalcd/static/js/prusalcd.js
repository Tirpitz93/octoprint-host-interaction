$(function () {
    function placeControlPanel() {
        var panel = document.getElementById("prusalcd-control");
        if (!panel) {
            return;
        }

        var webcamContainer = document.getElementById("webcam_plugins_container");
        if (webcamContainer && webcamContainer.parentNode) {
            webcamContainer.parentNode.insertBefore(panel, webcamContainer.nextSibling);
            return;
        }

        var controlContainer = document.getElementById("control");
        if (controlContainer) {
            controlContainer.appendChild(panel);
        }
    }

    function PrusaLcdViewModel() {
        var self = this;

        self.busy = ko.observable(false);
        self.status = ko.observable("Waiting for printer connection");
        self.hasError = ko.observable(false);
        self.poller = null;

        self.refresh = function () {
            if (self.busy()) {
                return;
            }
            self.busy(true);
            self.hasError(false);
            OctoPrint.simpleApiGet("prusalcd")
                .done(function (screen) {
                    drawScreen(screen);
                    self.status("LCD connected");
                })
                .fail(function (xhr) {
                    self.hasError(true);
                    self.status(responseError(xhr));
                })
                .always(function () {
                    self.busy(false);
                });
        };

        self.sendInput = function (flag) {
            if (self.busy()) {
                return;
            }
            self.busy(true);
            self.hasError(false);
            OctoPrint.simpleApiCommand("prusalcd", "input", {flag: flag})
                .done(function () {
                    self.status("Input sent");
                    window.setTimeout(self.refresh, 250);
                })
                .fail(function (xhr) {
                    self.hasError(true);
                    self.status(responseError(xhr));
                })
                .always(function () {
                    self.busy(false);
                });
        };

        self.onAfterBinding = function () {
            placeControlPanel();
            self.refresh();
            self.poller = window.setInterval(self.refresh, 3500);
        };

        self.onBeforeBinding = function () {
            if (self.poller !== null) {
                window.clearInterval(self.poller);
            }
        };
    }

    function responseError(xhr) {
        if (xhr && xhr.responseJSON && xhr.responseJSON.error) {
            return xhr.responseJSON.error;
        }
        if (xhr && xhr.responseJSON && xhr.responseJSON.description) {
            return xhr.responseJSON.description;
        }
        if (xhr && xhr.status === 409) {
            return "Serial command queue is busy; try again shortly";
        }
        return "LCD unavailable; check the printer connection and plugin settings";
    }

    function drawScreen(screen) {
        var canvas = document.getElementById("prusalcd-screen");
        if (!canvas || !screen || !screen.rows || !screen.glyphs) {
            return;
        }

        var cellWidth = 28;
        var cellHeight = 40;
        canvas.width = screen.width * cellWidth;
        canvas.height = screen.height * cellHeight;
        var context = canvas.getContext("2d");
        context.fillStyle = "#101810";
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.fillStyle = "#9dff72";
        context.font = "27px monospace";
        context.textBaseline = "middle";

        for (var row = 0; row < screen.height; row++) {
            for (var column = 0; column < screen.width; column++) {
                var value = screen.rows[row][column];
                var x = column * cellWidth;
                var y = row * cellHeight;
                if (value >= 0 && value < 8) {
                    drawGlyph(context, screen.glyphs[value], x, y, cellWidth, cellHeight);
                } else if (value >= 32 && value <= 126) {
                    context.fillText(String.fromCharCode(value), x + 3, y + cellHeight / 2);
                } else if (value === 255) {
                    context.fillRect(x + 3, y + 4, 20, 32);
                } else if (value !== 0) {
                    context.fillText("?", x + 3, y + cellHeight / 2);
                }
            }
        }
    }

    function drawGlyph(context, rows, x, y, cellWidth, cellHeight) {
        var pixelSize = 4;
        var glyphWidth = 5 * pixelSize;
        var glyphHeight = 8 * pixelSize;
        var left = x + Math.floor((cellWidth - glyphWidth) / 2);
        var top = y + Math.floor((cellHeight - glyphHeight) / 2);
        context.fillStyle = "#9dff72";
        for (var row = 0; row < 8; row++) {
            for (var column = 0; column < 5; column++) {
                if (rows[row] & (1 << (4 - column))) {
                    context.fillRect(left + column * pixelSize, top + row * pixelSize, pixelSize, pixelSize);
                }
            }
        }
    }

    OCTOPRINT_VIEWMODELS.push({
        construct: PrusaLcdViewModel,
        dependencies: [],
        elements: ["#prusalcd-control"]
    });
});
