"""The numbers of the Pilot panel: timings of this session and the CPU and memory of this app.

Everything stays in memory and holds no prompt content: times, counts and process figures.
"""

import threading

import psutil


def percentile(values: list[float], share: float) -> float:
    """Linear interpolation between the closest ranks, as numpy's default."""
    ordered = sorted(values)
    index = (len(ordered) - 1) * share
    low = int(index)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


class Session:
    """The masking time of each message and the LLM round trips since the app started."""

    def __init__(self):
        self._lock = threading.Lock()
        self.masking_ms: list[float] = []
        self.round_trips_s: list[float] = []
        self.phase = "idle"

    def add_masking(self, milliseconds: float) -> dict:
        with self._lock:
            self.masking_ms.append(milliseconds)
            return self.masking()

    def add_round_trip(self, seconds: float) -> None:
        with self._lock:
            self.round_trips_s.append(seconds)

    def masking(self) -> dict:
        values = self.masking_ms
        if not values:
            return {"count": 0, "last": [], "median_ms": None, "p95_ms": None, "slowest_ms": None}
        return {
            "count": len(values),
            "last": [round(value, 1) for value in values[-12:]],
            "median_ms": round(percentile(values, 0.5), 1),
            "p95_ms": round(percentile(values, 0.95), 1),
            "slowest_ms": round(max(values), 1),
        }


class Process:
    """CPU and memory of this app's process, for the sparklines."""

    def __init__(self):
        self._process = psutil.Process()
        self._cpus = psutil.cpu_count() or 1
        self._process.cpu_percent(None)  # The first call only starts the measure.
        self.total_bytes = psutil.virtual_memory().total

    def sample(self) -> dict:
        return {
            # cpu_percent counts each core as 100 %, so a busy 8-core laptop would read 800 %.
            "cpu_percent": round(min(100.0, self._process.cpu_percent(None) / self._cpus), 1),
            "rss_bytes": self._process.memory_info().rss,
            "total_bytes": self.total_bytes,
        }
