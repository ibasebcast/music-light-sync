"""Experimental local Govee segment frames and audio effects.

Protocol reference: https://github.com/alexluckett/govee2mqtt-segment-control/blob/main/docs/SEGMENT_CONTROL.md
Extended masks: https://github.com/JinjAdmin/govee-lan-bridge
H705A firmware compatibility requires a visual test.
"""
import base64
import json
import math
from functools import reduce
from operator import xor
from govee import normalize_ips

def validate_segments(value):
    if not isinstance(value, dict):
        raise ValueError("Expected segment configuration")
    ip = value.get("ip", "")
    if not ip:
        return {"ip": "", "count": 16, "reverse": False, "effect": "chase"}
    ip = normalize_ips([ip])[0]
    count = int(value.get("count", 16))
    effect = value.get("effect", "chase")
    reverse = value.get("reverse", False)
    if not 1 <= count <= 24 or effect not in ("chase", "spectrum", "christmas", "vu", "burst") or not isinstance(reverse, bool):
        raise ValueError("Invalid segment settings (1-24 segments)")
    return dict(ip=ip, count=count, reverse=reverse, effect=effect)

def frame(rgb, mask):
    if not 0 < mask < 1 << 24 or len(rgb) != 3:
        raise ValueError("Invalid segment frame")
    data = bytearray(20)
    data[:7] = bytes((0x33, 5, 0x15, 1, *rgb))
    data[12:15] = mask.to_bytes(3, "little")
    data[19] = reduce(xor, data[:19], 0)
    return base64.b64encode(data).decode("ascii")

def packet(colors):
    # Combine equal colors into a single masked frame.
    masks = {}
    for i, rgb in enumerate(colors):
        rgb = tuple(rgb)
        masks[rgb] = masks.get(rgb, 0) | (1 << i)
    return json.dumps({"msg": {"cmd": "ptReal", "data": {"command":
        [frame(rgb, mask) for rgb, mask in masks.items()]}}}).encode()

def render(config, features, palette, phase, brightness):
    n = config["count"]
    colors = []
    for i in range(n):
        x = i / max(1, n - 1)
        effect = config["effect"]
        level = 1.0
        color = palette[(i + phase) % len(palette)]
        if effect == "chase":
            level = 1 if (i - phase) % n < 3 else .08
        elif effect == "burst":
            level = 1 if abs(abs(x - .5) * 2 - (phase % n) / n) < .18 else .08
        elif effect == "vu":
            level = 1 if x < min(1, features["rms"] * 5) else .03
        elif effect == "spectrum":
            bins = features.get("spectrum", [])
            energy = bins[min(len(bins)-1, int(x*len(bins)))] if len(bins) else 0
            level = max(.03, min(1, (20*math.log10(max(1e-7, energy))+100)/100))
        colors.append(tuple(int(v * level * brightness / 100) for v in color))
    return colors[::-1] if config["reverse"] else colors
