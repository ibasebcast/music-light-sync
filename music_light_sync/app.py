"""Home Assistant ingress UI for the Music Light Sync prototype."""

import json
import logging
import os
import threading
import time

from flask import Flask, jsonify, render_template, request

from audio import FmAnalyzer
from govee import GoveeController, PALETTES
from radio import RtlTcp, validate_frequency

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger("music_light_sync")

OPTIONS_FILE = os.environ.get("OPTIONS_FILE", "/data/options.json")
with open(OPTIONS_FILE, encoding="utf-8") as handle:
    OPTIONS = json.load(handle)

# Validate configuration before the network worker starts.
DEFAULT_FREQUENCY = validate_frequency(OPTIONS["frequency_mhz"])
CONTROLLER = GoveeController(OPTIONS.get("lights", []))
LOCK = threading.Lock()
STATE = {
    "enabled": False,  # Never issue light commands automatically on startup.
    "frequency": DEFAULT_FREQUENCY,
    "sensitivity": 1.0,
    "palette": "christmas",
    "status": "connecting",
    "error": "",
    "bass": 0.0,
    "mid": 0.0,
    "treble": 0.0,
    "rms": 0.0,
    "beat": False,
    "beat_count": 0,
    "lights_count": len(CONTROLLER.addresses),
}
APP = Flask(__name__)


def snapshot():
    with LOCK:
        return STATE.copy()


def update(**changes):
    with LOCK:
        STATE.update(changes)


def receive_loop():
    """Own the SDR client and reconnect when a network or tuner error occurs."""
    last_reported_error = None
    while True:
        try:
            update(status="connecting", error="")
            with RtlTcp(OPTIONS["sdr_host"], OPTIONS["sdr_port"]) as receiver:
                analyzer = FmAnalyzer()
                tuned = None
                average_bass = 0.0
                last_beat = 0.0
                last_send = 0.0
                palette_index = 0
                update(status="streaming")
                LOGGER.info("RTL-TCP connected to %s:%s", OPTIONS["sdr_host"], OPTIONS["sdr_port"])
                last_reported_error = None
                while True:
                    settings = snapshot()
                    if tuned != settings["frequency"]:
                        receiver.tune(settings["frequency"])
                        tuned = settings["frequency"]
                        analyzer = FmAnalyzer()  # Reset DSP state on retuning.
                        average_bass = 0.0
                    features = analyzer.analyze(receiver.samples())
                    now = time.monotonic()

                    bass = features["bass"]
                    average_bass = 0.94 * average_bass + 0.06 * bass
                    # A short refractory period avoids multiple triggers per bass hit.
                    beat = (
                        features["rms"] > 0.002
                        and bass > max(0.00025, average_bass * 1.5 / settings["sensitivity"])
                        and now - last_beat > 0.23
                    )
                    if beat:
                        last_beat = now
                        palette_index += 1

                    update(**features, beat=beat)
                    if beat:
                        with LOCK:
                            STATE["beat_count"] += 1

                    # Lighting is disabled by default. Silence also disables output.
                    if (settings["enabled"] and CONTROLLER.addresses
                            and features["rms"] > 0.002 and now - last_send >= 0.2):
                        rgb = PALETTES[settings["palette"]][
                            palette_index % len(PALETTES[settings["palette"]])
                        ]
                        CONTROLLER.send_color(rgb)
                        last_send = now

        except Exception as exc:
            if str(exc) != last_reported_error:
                LOGGER.warning("SDR retrying: %s", exc)
                last_reported_error = str(exc)
            update(
                status="retrying", error=str(exc), beat=False,
                bass=0.0, mid=0.0, treble=0.0, rms=0.0
            )
            time.sleep(3)


@APP.get("/api/status")
def api_status():
    return jsonify(snapshot())


@APP.post("/api/settings")
def api_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Expected JSON object"), 400
    changes = {}
    try:
        if "frequency" in data:
            changes["frequency"] = validate_frequency(data["frequency"])
        if "sensitivity" in data:
            sensitivity = float(data["sensitivity"])
            if not 0.2 <= sensitivity <= 4.0:
                raise ValueError("Sensitivity must be 0.2 to 4.0")
            changes["sensitivity"] = sensitivity
        if "palette" in data:
            if data["palette"] not in PALETTES:
                raise ValueError("Unknown palette")
            changes["palette"] = data["palette"]
        if "enabled" in data:
            if not isinstance(data["enabled"], bool):
                raise ValueError("enabled must be true or false")
            if data["enabled"] and not CONTROLLER.addresses:
                raise ValueError("Configure LAN-capable light IP addresses first")
            changes["enabled"] = data["enabled"]
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(error=str(exc)), 400

    update(**changes)
    LOGGER.info("Dashboard settings updated: %s", list(changes))
    return jsonify(snapshot())


@APP.get("/")
def dashboard():
    return render_template(
        "index.html", frequency=snapshot()["frequency"],
        lights_count=len(CONTROLLER.addresses),
    )


if __name__ == "__main__":
    threading.Thread(target=receive_loop, daemon=True, name="rtl-tcp-worker").start()
    # No host_network or published host port: Home Assistant ingress is the UI entry.
    APP.run(host="0.0.0.0", port=8099, threaded=True, use_reloader=False)
