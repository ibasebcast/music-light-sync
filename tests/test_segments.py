import base64
import json
import sys
from pathlib import Path
from functools import reduce
from operator import xor
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "music_light_sync"))
from segments import frame, packet, render, validate_segments

def test_frame():
    raw = base64.b64decode(frame((255, 0, 0), 1 << 17))
    assert len(raw) == 20
    assert raw[:7] == bytes([51,5,21,1,255,0,0])
    assert raw[12:15] == bytes([0,0,2])
    assert reduce(xor, raw) == 0

def test_grouping():
    data = json.loads(packet([(255,0,0)]*24))
    assert len(data["msg"]["data"]["command"]) == 1

def test_reverse():
    cfg = validate_segments({"ip":"10.0.0.2","count":20})
    args = ({"rms":.1}, [(255,0,0),(0,255,0)], 2, 100)
    assert render(dict(cfg, reverse=True), *args) == render(cfg,*args)[::-1]
