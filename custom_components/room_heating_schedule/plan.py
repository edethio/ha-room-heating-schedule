"""Pure helpers for the built-in schedule, learning and sleep detection.

Like ``logic.py`` nothing here touches Home Assistant. Times are handled as
minutes since local midnight (0..1440) so everything is easy to test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

Block = tuple[int, int]  # [start, end) in minutes since midnight
DAY_MINUTES = 24 * 60
SLOT_MINUTES = 15
SLOTS_PER_DAY = DAY_MINUTES // SLOT_MINUTES

# A single dash as a day override means "no comfort time on this day".
NO_COMFORT = "-"

_BLOCK_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})$")


# ------------------------------------------------------------- schedule text
def parse_blocks(text: str | None) -> list[Block]:
    """Parse "06:00-08:00, 18:30-21:00" into sorted, merged blocks.

    An end of 24:00 is allowed. A block whose end is before its start runs
    past midnight and is split into two blocks of the same day (the part after
    midnight is taken as early morning of the same weekday, which matches how
    people read a weekly plan). Raises ValueError on bad input.
    """
    if not text or not str(text).strip() or str(text).strip() == NO_COMFORT:
        return []
    blocks: list[Block] = []
    for part in re.split(r"[,;\n]+", str(text)):
        part = part.strip()
        if not part:
            continue
        m = _BLOCK_RE.match(part)
        if not m:
            raise ValueError(f"invalid block: {part!r}")
        h1, m1, h2, m2 = (int(g) for g in m.groups())
        if m1 > 59 or m2 > 59 or h1 > 24 or h2 > 24:
            raise ValueError(f"invalid time in {part!r}")
        start, end = h1 * 60 + m1, h2 * 60 + m2
        if start > DAY_MINUTES or end > DAY_MINUTES:
            raise ValueError(f"invalid time in {part!r}")
        if start == end:
            raise ValueError(f"empty block: {part!r}")
        if start < end:
            blocks.append((start, end))
        else:
            blocks.append((start, DAY_MINUTES))
            if end > 0:
                blocks.append((0, end))
    return merge_blocks(blocks)


def merge_blocks(blocks: list[Block], gap: int = 0) -> list[Block]:
    """Sort blocks and merge overlapping ones (or ones closer than ``gap``)."""
    out: list[Block] = []
    for start, end in sorted(blocks):
        if out and start <= out[-1][1] + gap:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def format_blocks(blocks: list[Block]) -> str:
    """Inverse of :func:`parse_blocks`."""
    return ", ".join(f"{_hhmm(s)}-{_hhmm(e)}" for s, e in blocks)


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def build_week(
    weekdays: str | None,
    weekend: str | None,
    overrides: dict[int, str | None] | None = None,
) -> list[list[Block]]:
    """Seven lists of blocks, Monday first. A non-empty override wins."""
    wd = parse_blocks(weekdays)
    we = parse_blocks(weekend)
    week = [list(wd) for _ in range(5)] + [list(we) for _ in range(2)]
    for day, text in (overrides or {}).items():
        if text is not None and str(text).strip():
            week[day] = parse_blocks(text)
    return week


# --------------------------------------------------------------- plan state
@dataclass(frozen=True, slots=True)
class PlanState:
    """What the schedule says right now."""

    comfort: bool  # inside a comfort block or its pre-heat phase
    preheating: bool  # in the pre-heat phase before a block starts
    start_boost: bool  # in the first minutes of a (pre-heated) block
    next_change: datetime | None  # next time the answer above changes


def _effective(blocks: list[Block], lead: int) -> list[Block]:
    """Blocks shifted to start ``lead`` minutes earlier (not before 0)."""
    return [(max(0, s - lead), e) for s, e in blocks]


def plan_state(
    week: list[list[Block]],
    now_local: datetime,
    lead: int = 0,
    start_boost: int = 0,
) -> PlanState:
    """Evaluate the weekly plan at ``now_local``.

    ``lead`` minutes of pre-heating are added before every block, including a
    block early tomorrow that needs heating before midnight.
    """
    minute = now_local.hour * 60 + now_local.minute
    day = now_local.weekday()
    today = week[day]
    tomorrow = week[(day + 1) % 7]

    comfort = False
    preheating = False
    boost = False
    for s, e in today:
        eff = max(0, s - lead)
        if eff <= minute < e:
            comfort = True
            preheating = minute < s
            boost = start_boost > 0 and minute < eff + start_boost
            break
    if not comfort and lead:
        # Pre-heat for a block that starts shortly after midnight.
        for s, _e in tomorrow:
            eff = s - lead + DAY_MINUTES
            if eff <= minute < DAY_MINUTES + s and eff < DAY_MINUTES:
                comfort = True
                preheating = True
                boost = start_boost > 0 and minute < eff + start_boost
                break

    return PlanState(comfort, preheating, boost, next_change(week, now_local, lead, start_boost))


def next_change(
    week: list[list[Block]], now_local: datetime, lead: int = 0, start_boost: int = 0
) -> datetime | None:
    """Next boundary of the effective plan after ``now_local`` (within 8 days)."""
    base = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    for offset in range(8):
        day = (now_local.weekday() + offset) % 7
        points: set[int] = set()
        for s, e in _effective(week[day], lead):
            points.update((s, e))
            if start_boost:
                points.add(min(e, s + start_boost))
        # Pre-heating for tomorrow can start before midnight.
        nxt = week[(day + 1) % 7]
        for s, _e in nxt:
            if s - lead < 0:
                points.add(DAY_MINUTES + s - lead)
        for p in sorted(points):
            if p >= DAY_MINUTES:
                continue
            when = base + timedelta(days=offset, minutes=p)
            if when > now_local:
                return when
    return None


# ----------------------------------------------------------------- learning
@dataclass
class OccupancyModel:
    """How likely a room is used, per weekday and quarter hour.

    Every finished quarter hour moves its slot towards the observed share of
    occupied minutes (exponential moving average), so recent weeks count more
    and the model follows changing habits.
    """

    probs: list[list[float]] = field(
        default_factory=lambda: [[0.0] * SLOTS_PER_DAY for _ in range(7)]
    )
    days_seen: list[int] = field(default_factory=lambda: [0] * 7)
    alpha: float = 0.25

    def update(self, day: int, slot: int, share: float) -> None:
        old = self.probs[day][slot]
        self.probs[day][slot] = round(old + self.alpha * (share - old), 4)

    def count_day(self, day: int) -> None:
        self.days_seen[day] += 1

    def trained(self, day: int, min_days: int = 2) -> bool:
        return self.days_seen[day] >= min_days

    def blocks(self, day: int, threshold: float = 0.35, merge_gap: int = 30) -> list[Block]:
        """Learned comfort blocks of a weekday."""
        raw = [
            (slot * SLOT_MINUTES, (slot + 1) * SLOT_MINUTES)
            for slot, p in enumerate(self.probs[day])
            if p >= threshold
        ]
        return merge_blocks(raw, gap=merge_gap)

    def as_dict(self) -> dict:
        return {"probs": self.probs, "days_seen": self.days_seen}

    @classmethod
    def from_dict(cls, data: dict | None) -> OccupancyModel:
        model = cls()
        if not data:
            return model
        probs = data.get("probs")
        if (
            isinstance(probs, list)
            and len(probs) == 7
            and all(isinstance(d, list) and len(d) == SLOTS_PER_DAY for d in probs)
        ):
            model.probs = [[float(v) for v in d] for d in probs]
        seen = data.get("days_seen")
        if isinstance(seen, list) and len(seen) == 7:
            model.days_seen = [int(v) for v in seen]
        return model


def ema(old: float | None, value: float, alpha: float) -> float:
    """Exponential moving average; the first value is taken as is."""
    if old is None:
        return value
    return old + alpha * (value - old)


def shift_night(minute: int) -> int:
    """Map evening/night minutes onto a line without a midnight jump.

    Bedtimes around midnight (23:30, 00:30) average badly on a 0..1440 scale.
    Shifting by 12 h puts midnight in the middle.
    """
    return (minute + 720) % DAY_MINUTES


def unshift_night(value: float) -> int:
    return round(value - 720) % DAY_MINUTES


# ------------------------------------------------------------ sleep detector
@dataclass
class SleepDetector:
    """Detect sleep from room presence and activity.

    Asleep when the room is occupied, nothing counts as activity (lights off,
    media idle, …) for ``delay`` minutes and the time lies within the
    plausible sleep window. Awake again on the first activity, when the room
    is empty, or outside the window.
    """

    asleep: bool = False
    candidate_since: datetime | None = None

    def update(
        self,
        now: datetime,
        occupied: bool,
        active: bool,
        in_window: bool,
        delay: timedelta,
    ) -> bool:
        if active or not occupied or not in_window:
            self.candidate_since = None
            self.asleep = False
            return False
        if self.asleep:
            return True
        if self.candidate_since is None:
            self.candidate_since = now
        if now - self.candidate_since >= delay:
            self.asleep = True
        return self.asleep


# ----------------------------------------------------------- window by drop
def temperature_drop(
    samples: list[tuple[float, float]], now_ts: float, window_s: float, kelvin: float
) -> bool:
    """True if the temperature fell by at least ``kelvin`` within the window."""
    recent = [(ts, v) for ts, v in samples if now_ts - ts <= window_s]
    if len(recent) < 2:
        return False
    peak = max(v for _ts, v in recent)
    return peak - recent[-1][1] >= kelvin
