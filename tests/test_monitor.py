import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"music_light_sync"))
from monitor import Monitor
from segments import render, validate_segments

def test_monitor():
    m=Monitor()
    m.publish(b"aa")
    m.publish(b"bb")
    assert m.read(-1)==(2,b"bb")
    assert m.read(1)==(2,b"bb")

def test_effects():
    for effect in ["wave","candy","comet","pingpong","aurora","snow","sparkle","split","ripple","pulse","rainbow","fire"]:
        cfg=validate_segments(dict(ip="10.0.0.2",count=24,effect=effect,speed=2))
        colors=render(cfg,dict(rms=.1,beat_age=.1),[(255,0,0),(0,255,0)],3,80,elapsed=2)
        assert len(colors)==24
        assert all(0<=v<=255 for c in colors for v in c)
