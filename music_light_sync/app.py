"""Home Assistant ingress UI for the Music Light Sync prototype."""

import json
import logging
import os
import threading
import urllib.request
import re
from concurrent.futures import ThreadPoolExecutor
import time

from flask import Flask, jsonify, render_template, request, Response

from audio import FmAnalyzer, AUDIO_RATE
from monitor import Monitor
from instruments import Detector, validate as validate_music, render_routes
from govee import GoveeController, PALETTES, discover, normalize_ips
from segments import validate_segments, packet, render
from radio import RtlTcp, validate_frequency

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger("music_light_sync")

OPTIONS_FILE = os.environ.get("OPTIONS_FILE", "/data/options.json")
with open(OPTIONS_FILE, encoding="utf-8") as handle:
    OPTIONS = json.load(handle)

# Validate configuration before the network worker starts.
DEFAULT_FREQUENCY = validate_frequency(OPTIONS["frequency_mhz"])
CONTROLLER = GoveeController(OPTIONS.get("lights", []))
LOCK = threading.RLock()
SETTINGS_PATH = "/data/music-settings.json"
STATE = {
    "segments": validate_segments({}),
    "music": validate_music({}),
    "instrument_levels": {},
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
    "entities": [], "effect": "beat", "refresh_rate": 5, "brightness": 100, "bpm": 0, "devices": CONTROLLER.addresses,
}
APP = Flask(__name__)
MONITOR = Monitor()
logging.getLogger('werkzeug').setLevel(logging.WARNING)

def validate_entities(values):
    if not isinstance(values, list) or any(not isinstance(v, str) or not re.fullmatch(r"light\.[a-z0-9_]+", v) for v in values):
        raise ValueError("Expected light entity IDs")
    return list(dict.fromkeys(values))

def ha_request(path, payload=None):
    token = os.environ["SUPERVISOR_TOKEN"]
    req = urllib.request.Request("http://supervisor/core/api/" + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=4) as response:
        return json.load(response)

def ha_lights():
    return [{"entity_id": s["entity_id"], "name": s["attributes"].get("friendly_name", s["entity_id"]),
             "state": s["state"]} for s in ha_request("states")
            if s["entity_id"].startswith("light.") and set(s["attributes"].get("supported_color_modes", [])) & {"rgb","rgbw","rgbww","hs","xy"}]

HA_POOL = ThreadPoolExecutor(max_workers=1)
HA_PENDING = None

def send_ha(entities, rgb):
    try:
        ha_request("services/light/turn_on", {"entity_id": entities, "rgb_color": list(rgb)})
        update(light_error="")
    except Exception as exc:
        update(light_error=str(exc))


try:
    with open(SETTINGS_PATH, encoding="utf-8") as handle:
        saved = json.load(handle)
    for key in ("frequency", "sensitivity", "palette", "effect", "refresh_rate", "brightness"):
        if key in saved:
            STATE[key] = saved[key]
    STATE["segments"] = validate_segments(saved.get("segments", {}))
    STATE["music"] = validate_music(saved.get("music", {}))
    CONTROLLER.addresses = normalize_ips(saved.get("devices", CONTROLLER.addresses))
    STATE.update(devices=CONTROLLER.addresses, entities=validate_entities(saved.get("entities", [])), lights_count=len(CONTROLLER.addresses)+len(saved.get("entities", [])))
except (OSError, ValueError, TypeError):
    pass

@APP.before_request
def ingress_only():
    # Supervisor ingress proxy is the only permitted HTTP peer.
    if request.remote_addr != "172.30.32.2":
        return "", 403

def persist():
    with LOCK:
        data = {key: STATE[key] for key in ("frequency", "sensitivity", "palette", "effect", "refresh_rate", "brightness", "devices", "entities", "segments", "music")}
        with open(SETTINGS_PATH + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(SETTINGS_PATH + ".tmp", SETTINGS_PATH)

@APP.get("/api/discover")
def api_discover():
    try:
        return jsonify(devices=[], entities=ha_lights())
    except Exception as exc:
        return jsonify(error=str(exc)), 503



def snapshot():
    with LOCK:
        return STATE.copy()


def update(**changes):
    with LOCK:
        STATE.update(changes)


def receive_loop():
    """Own the SDR client and reconnect when a network or tuner error occurs."""
    global HA_PENDING
    last_reported_error = None
    while True:
        try:
            update(status="connecting", error="")
            with RtlTcp(OPTIONS["sdr_host"], OPTIONS["sdr_port"]) as receiver:
                detector = Detector()
                analyzer = FmAnalyzer()
                tuned = None
                average_bass = 0.0
                last_beat = 0.0
                last_send = 0.0
                palette_index = 0
                intervals = []
                update(status="streaming")
                LOGGER.info("RTL-TCP connected to %s:%s", OPTIONS["sdr_host"], OPTIONS["sdr_port"])
                last_reported_error = None
                while True:
                    settings = snapshot()
                    if tuned != settings["frequency"]:
                        receiver.tune(settings["frequency"])
                        tuned = settings["frequency"]
                        analyzer = FmAnalyzer()  # Reset DSP state on retuning.
                        detector = Detector()
                        average_bass = 0.0
                    features = analyzer.analyze(receiver.samples())
                    MONITOR.publish(analyzer.monitor_pcm)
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
                        if last_beat and 0.3 < now - last_beat < 1.5:
                            intervals.append(now - last_beat)
                            intervals = intervals[-8:]
                            update(bpm=round(60 / (sum(intervals) / len(intervals))))
                        last_beat = now
                        palette_index += 1

                    features["beat_age"] = now - last_beat if last_beat else 1
                    levels = detector.analyze(features)
                    update(**features, beat=beat, instrument_levels=levels)
                    if beat:
                        with LOCK:
                            STATE["beat_count"] += 1

                    # Lighting is disabled by default. Silence also disables output.
                    if (settings["enabled"] and (CONTROLLER.addresses or settings["entities"] or settings["segments"]["ip"])
                            and features["rms"] > 0.002 and now - last_send >= 1 / settings["refresh_rate"]):
                        rgb = PALETTES[settings["palette"]][
                            palette_index % len(PALETTES[settings["palette"]])
                        ]
                        if settings["effect"] == "frequency":
                            rgb = PALETTES[settings["palette"]][max(range(3), key=lambda i: features[("bass","mid","treble")[i]])]
                        elif settings["effect"] == "smooth":
                            colors = PALETTES[settings["palette"]]
                            phase = now / 2
                            first = int(phase) % len(colors)
                            rgb = tuple(int(a + (b-a)*(phase%1)) for a,b in zip(colors[first], colors[(first+1)%len(colors)]))
                        rgb = tuple(int(v * settings["brightness"] / 100) for v in rgb)
                        with LOCK:
                            if STATE["enabled"]:
                                CONTROLLER.send_color(rgb, exclude=settings["segments"]["ip"])
                                if settings["segments"]["ip"]:
                                    colors = render(settings["segments"], features, PALETTES[settings["palette"]], palette_index, settings["brightness"], elapsed=now)
                                    if settings["music"]["mode"] == "instrument":
                                        colors = render_routes(settings["music"], levels, settings["segments"]["count"], settings["brightness"], settings["segments"]["reverse"])
                                    CONTROLLER.udp.sendto(packet(colors), (settings["segments"]["ip"], 4003))
                                if settings["entities"] and (HA_PENDING is None or HA_PENDING.done()):
                                    HA_PENDING = HA_POOL.submit(send_ha, settings["entities"], rgb)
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


@APP.post("/api/segment-test")
def segment_test():
    try:
        with LOCK:
            if STATE["enabled"]:
                raise ValueError("Stop synchronization before testing")
            config = STATE["segments"]
            if not config["ip"]:
                raise ValueError("Save a segment IP first")
            index = int(request.get_json()["index"])
            if not 1 <= index <= config["count"]:
                raise ValueError("Segment out of range")
            colors = [(0, 0, 0)] * config["count"]
            colors[index - 1] = (255, 0, 0)
            if config["reverse"]:
                colors.reverse()
            CONTROLLER.udp.sendto(packet(colors), (config["ip"], 4003))
        return jsonify(message="Test sent; visually confirm the selected section is red.")
    except (ValueError, TypeError, KeyError, OSError) as exc:
        return jsonify(error=str(exc)), 400

@APP.get("/api/listen")
def listen():
    try:
        after = int(request.args.get("after", "-1"))
    except ValueError:
        return "", 400
    seq, pcm = MONITOR.read(after)
    return Response(pcm, mimetype="application/octet-stream", headers={
        "X-Audio-Sequence": str(seq), "X-Audio-Rate": str(AUDIO_RATE),
        "Cache-Control": "no-store"})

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
        if "music" in data:
            changes["music"] = validate_music(data["music"])
        if "segments" in data:
            changes["segments"] = validate_segments(data["segments"])
        if "entities" in data:
            changes["entities"] = validate_entities(data["entities"])
        if "devices" in data:
            changes["devices"] = normalize_ips(data["devices"])
            changes["lights_count"] = len(changes["devices"])
        if "effect" in data:
            if data["effect"] not in ("beat", "frequency", "smooth"):
                raise ValueError("Unknown effect")
            changes["effect"] = data["effect"]
        for key, low, high in (("refresh_rate", 1, 10), ("brightness", 1, 100)):
            if key in data:
                value = int(data[key])
                if not low <= value <= high:
                    raise ValueError("Setting out of range: " + key)
                changes[key] = value
        if "enabled" in data:
            if not isinstance(data["enabled"], bool):
                raise ValueError("enabled must be true or false")
            if data["enabled"] and not (changes.get("devices", CONTROLLER.addresses) or changes.get("entities", STATE["entities"]) or changes.get("segments", STATE["segments"])["ip"]):
                raise ValueError("Configure LAN-capable light IP addresses first")
            changes["enabled"] = data["enabled"]
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(error=str(exc)), 400

    with LOCK:
        if "devices" in changes:
            CONTROLLER.addresses = changes["devices"]
        update(**changes)
        STATE["lights_count"] = len(set(CONTROLLER.addresses) | ({STATE["segments"]["ip"]} if STATE["segments"]["ip"] else set())) + len(STATE["entities"])
        persist()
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
