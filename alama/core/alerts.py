"""Alert rules: the 24 signs, their level, what the car says, and when a sign counts as confirmed."""
import re
from collections import deque

CLASSES = ["give way", "no entry", "no parking", "no stopping", "no trucks", "no vehicles carrying dangerous goods",
           "no vehicles carrying explosives", "no vehicles carrying water pollutants", "parking zone", "pay parking zone",
           "pedestrian crossing ahead", "road works", "roundabout", "speed limit 30", "speed limit 50", "turn right",
           # the 8 signs added by the v2 model (models/best_v2.pt); new signs go at the end, so the numbers above never change
           "STOP", "speed limit 20", "speed limit 40", "speed limit 60", "speed limit 70", "speed limit 80", "speed limit 90",
           "speed limit 100"]
LEVELS = {k: {"label": k.title()} for k in ("critical", "warning", "info")}    # most severe first
LEVEL_RANK = {k: i for i, k in enumerate(LEVELS)}
CRITICAL = {"no entry", "STOP", "over speed"}                                 # every sign not listed is "info"
WARNING = {*(f"speed limit {n}" for n in (20, 30, 40, 50, 60, 70, 80, 90, 100)), "give way", "pedestrian crossing ahead",
           "road works", "roundabout", "turn right", "no stopping"}
VOICE = {"give way": "Give way ahead", "no vehicles carrying dangerous goods": "No dangerous goods vehicles",
         "pay parking zone": "Paid parking zone", "road works": "Road works ahead", "roundabout": "Roundabout ahead",
         "STOP": "Stop sign ahead"}


def level_of(label):
    return "critical" if label in CRITICAL else "warning" if label in WARNING else "info"


def nice(label):
    return label[:1].upper() + label[1:] if label else ""


def speed_of(label):
    """'speed limit 50' -> 50, other labels -> None."""
    m = re.search(r"\d+", label or "")
    return int(m.group()) if m and "speed" in label else None


def phrase(label, limit=None):
    """The sentence the car speaks."""
    if label == "over speed":
        return f"Slow down. Speed limit {limit}." if limit else "Slow down."
    return f"Speed limit {speed_of(label)}" if speed_of(label) else VOICE.get(label, nice(label))


class AlertEngine:
    """A sign is confirmed when seen in `need` of the last `window` pictures, at most once per `cooldown` seconds."""

    def __init__(self, window=5, need=3, cooldown=10.0):
        self.need, self.cooldown, self.history, self.last = need, cooldown, deque(maxlen=window), {}

    def update(self, labels, t):
        """Labels seen at time t -> the newly confirmed ones, most severe first."""
        self.history.append(set(labels))
        new = [s for s in set(labels)
               if sum(s in seen for seen in self.history) >= self.need and t - self.last.get(s, -1e9) >= self.cooldown]
        self.last.update(dict.fromkeys(new, t))
        return sorted(new, key=lambda s: LEVEL_RANK[level_of(s)])
