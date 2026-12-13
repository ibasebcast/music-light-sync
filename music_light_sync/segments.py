"""Experimental local Govee segment frames and audio effects.

Protocol reference: https://github.com/alexluckett/govee2mqtt-segment-control/blob/main/docs/SEGMENT_CONTROL.md
Extended masks: https://github.com/JinjAdmin/govee-lan-bridge
H705A firmware compatibility requires a visual test.
"""
import base64
import json
import math
import colorsys
from functools import reduce
from operator import xor
from govee import normalize_ips

def validate_segments(value):
    if not isinstance(value, dict):
        raise ValueError("Expected segment configuration")
    ip = value.get("ip", "")
    if not ip:
        return {"ip": "", "count": 16, "reverse": False, "effect": "chase", "speed": 1}
    ip = normalize_ips([ip])[0]
    count = int(value.get("count", 16))
    effect = value.get("effect", "chase")
    reverse = value.get("reverse", False)
    if not 1 <= count <= 24 or effect not in ("chase", "spectrum", "christmas", "vu", "burst", "wave", "candy", "comet", "pingpong", "aurora", "snow", "sparkle", "split", "split_alternating", "ripple", "pulse", "rainbow", "fire") or not isinstance(reverse, bool):
        raise ValueError("Invalid segment settings (1-24 segments)")
    speed = float(value.get("speed", 1))
    if not .25 <= speed <= 4:
        raise ValueError("Speed must be 0.25–4")
    return dict(ip=ip, count=count, reverse=reverse, effect=effect, speed=speed)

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

def render(config, features, palette, phase, brightness, elapsed=0):
    n = config["count"]
    colors = []
    t = elapsed * config.get("speed", 1)
    energy = min(1, max(0, features.get("rms", 0) * 5))
    accent = max(0, 1 - features.get("beat_age", 1) * 4)
    def mix(a, b, w):
        return tuple(int(u + (v-u)*w) for u,v in zip(a,b))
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
        elif effect == "wave":
            w = (1 + math.sin(2*math.pi*(x*2-t*.6)))/2
            color = mix(palette[0], palette[1], w)
            level = .3 + .7*w*energy
        elif effect == "candy":
            color = (255, 20, 20) if (i//2 + int(t*2))%2 else (255, 220, 180)
            level = .45 + .55*accent
        elif effect == "comet":
            distance = (t*5-i)%n
            level = .06 + .94*math.exp(-distance/2)
            color = palette[phase%len(palette)]
        elif effect == "pingpong":
            head = (1-abs((t*.65)%2-1))*(n-1)
            level = .08+.92*math.exp(-abs(i-head))
        elif effect == "aurora":
            w = (1+math.sin(x*8-t))/2
            color = mix((0,180,100),(90,30,255),w)
            level = .25+.75*energy
        elif effect in ("snow", "sparkle"):
            # Deterministic pseudo-random twinkles with smooth envelopes.
            seed = (i*73 % 101)/101
            w = max(0, math.sin(t*(1+seed)*2+seed*25))**8
            color = mix((10,35,110) if effect=="snow" else palette[i%len(palette)], (255,255,255), w)
            level = .3+.7*max(w,accent*.5)
        elif effect == "split":
            color = palette[0] if x<.5 else palette[1]
            level = .2+.8*(accent if x<.5 else energy)
        elif effect == "split_alternating":
            # Interleave the original beat and energy groups across the strip.
            beat_group = i % 2 == 0
            color = palette[0] if beat_group else palette[1]
            level = .2+.8*(accent if beat_group else energy)
        elif effect == "ripple":
            w = (1+math.cos(2*math.pi*(abs(x-.5)*3-t)))/2
            level = .12+.88*w**3
        elif effect == "pulse":
            color = palette[i%len(palette)]
            level = .2+.8*max(accent,energy*.7)
        elif effect == "rainbow":
            color = tuple(int(v*255) for v in colorsys.hsv_to_rgb((x-t*.15)%1, .9, 1))
            level = .4+.6*energy
        elif effect == "fire":
            w = (1+math.sin(i*7.1+t*8)*math.sin(i*2.3-t*3))/2
            color = mix((160,0,0),(255,180,15),w)
            level = .25+.75*max(w*energy,accent)
        colors.append(tuple(int(v * level * brightness / 100) for v in color))
    return colors[::-1] if config["reverse"] else colors
