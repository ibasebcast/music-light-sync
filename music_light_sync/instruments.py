"""Low-latency instrument activity estimates, not isolated audio stems."""
import math

NAMES = ("kick", "snare", "bass", "guitar", "vocals", "bells")
COLORS = ((255,35,20),(255,160,30),(20,255,65),(30,100,255),(180,45,255),(255,245,210))

def validate(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid instrument settings")
    mode = value.get("mode", "classic")
    if mode not in ("classic", "instrument"):
        raise ValueError("Unknown music mode")
    routes = value.get("routes", {})
    result = {}
    for i, name in enumerate(NAMES):
        row = routes.get(name, {})
        start = int(row.get("start", i*4+1))
        end = int(row.get("end", i*4+4))
        sensitivity = float(row.get("sensitivity", 1))
        color = row.get("color", COLORS[i])
        if not 1 <= start <= end <= 24 or not .1 <= sensitivity <= 4 or len(color)!=3 or any(not isinstance(v,int) or not 0<=v<=255 for v in color):
            raise ValueError("Invalid instrument route: "+name)
        result[name] = dict(start=start,end=end,sensitivity=sensitivity,color=list(color),enabled=bool(row.get("enabled",True)))
    return dict(mode=mode,routes=result)

class Detector:
    def __init__(self):
        self.previous = [0.0]*32
        self.floor = {name: .0001 for name in NAMES}
        self.levels = dict.fromkeys(NAMES,0.0)

    def analyze(self, features):
        bins = features.get("spectrum", [])
        if len(bins)!=32:
            return self.levels.copy()
        flux = [max(0,v-p) for v,p in zip(bins,self.previous)]
        self.previous = list(bins)
        def avg(a,b,values=bins):
            return sum(values[a:b])/(b-a)
        raw = dict(kick=avg(0,8,flux),snare=avg(9,25,flux),bass=avg(2,12),
                   guitar=avg(13,25),vocals=avg(10,23),bells=avg(24,32,flux))
        for name,v in raw.items():
            floor = self.floor[name]
            target = min(1,max(0,(v/(floor+1e-6)-.6)/2))
            self.floor[name] = .98*floor+.02*v
            self.levels[name] = max(target,self.levels[name]*.78) if features.get("rms",0)>.002 else 0
        return self.levels.copy()

def render_routes(config, levels, count, brightness, reverse=False):
    colors = [[0,0,0] for _ in range(count)]
    for name,row in config["routes"].items():
        if not row["enabled"]:
            continue
        level = min(1,max(0,levels.get(name,0)*row["sensitivity"]))
        for i in range(row["start"]-1,min(count,row["end"])):
            for channel,v in enumerate(row["color"]):
                colors[i][channel] = max(colors[i][channel],int(v*level*brightness/100))
    return colors[::-1] if reverse else colors
