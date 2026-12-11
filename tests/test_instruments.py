import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"music_light_sync"))
from instruments import Detector, validate, render_routes

def test_classic_default():
    assert validate({})["mode"]=="classic"

def test_routes():
    cfg=validate({"mode":"instrument"})
    colors=render_routes(cfg,{"kick":1},24,100)
    assert colors[0]==[255,35,20]
    assert colors[4]==[0,0,0]
    assert render_routes(cfg,{"kick":1},24,100,True)==colors[::-1]

def test_detector():
    d=Detector()
    assert d.analyze({"spectrum":[0]*32,"rms":0})["kick"]==0
    assert d.analyze({"spectrum":[.01]*32,"rms":.1})["kick"]>0
