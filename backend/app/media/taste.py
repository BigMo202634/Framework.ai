"""Taste profile: the user's editing style, learned from the reference videos they pick.

One reference says "edit like this video". A taste profile says "edit like me": it combines
every reference the user adds into typical numbers (how often to cut, how long to pause, which
shape) and a few plain-English notes. It is used two ways:
- its suggested settings drive the auto edit (pacing, punch-ins, shape), and
- its notes go into the Claude director's prompt, so content decisions follow the same taste.

Stored as <storage_dir>/taste.json. There is one profile per install for now; per-user profiles
come with accounts.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, Field

from app.media.reference import Reference, SuggestedSettings

TASTE_FILE = "taste.json"


class TasteProfile(BaseModel):
    references: int
    pace: str
    cuts_per_minute: float
    median_shot_s: float
    median_pause_s: float | None
    aspect: str
    suggested: SuggestedSettings
    summary: str
    notes: list[str]  # plain sentences for the director prompt


class Taste(BaseModel):
    enabled: bool = True
    reference_ids: list[str] = Field(default_factory=list)
    profile: TasteProfile | None = None

    def fingerprint(self) -> str:
        """Changes whenever the taste would change an edit, so cached directions are redone."""
        if not (self.enabled and self.profile):
            return "none"
        return hashlib.sha1(self.profile.model_dump_json().encode()).hexdigest()[:10]

    def director_notes(self) -> str | None:
        if not (self.enabled and self.profile):
            return None
        return "\n".join(f"- {n}" for n in self.profile.notes)


def _median(values: list[float]) -> float:
    return round(statistics.median(values), 2)


def build_profile(refs: list[Reference]) -> TasteProfile | None:
    styles = [r.style for r in refs if r.style is not None]
    if not styles:
        return None
    shot = _median([s.median_shot_s for s in styles])
    cpm = _median([s.cuts_per_minute for s in styles])
    pauses = [s.median_pause_s for s in styles if s.median_pause_s is not None]
    pause = _median(pauses) if pauses else None
    aspect = Counter(s.suggested.aspect for s in styles).most_common(1)[0][0]
    pace = "fast" if shot < 2.5 else "medium" if shot < 6 else "slow"
    keep = 0.25 if pause is None else round(min(0.8, max(0.1, pause * 0.8)), 2)
    punch_votes = sum(s.suggested.punch_ins for s in styles)
    suggested = SuggestedSettings(aspect=aspect, punch_ins=punch_votes * 2 >= len(styles),
                                  keep_pauses_under_s=keep,
                                  padding_s={"fast": 0.08, "medium": 0.12, "slow": 0.18}[pace])

    shape = {"9:16": "vertical", "16:9": "horizontal", "1:1": "square"}.get(aspect, "original-size")
    n = len(styles)
    summary = (f"Learned from {n} video{'s' if n > 1 else ''}: {pace}-paced {shape} edits, "
               f"a new shot about every {shot:g}s")
    summary += f", pauses about {pause:g}s." if pause is not None else "."

    notes = [f"The creator likes {pace}-paced edits: a new shot roughly every {shot:g} seconds "
             f"({cpm:g} cuts a minute) in the videos they chose as references."]
    if pause is not None:
        if pause < 0.25:
            notes.append("They like tight delivery with almost no dead air between lines, so be "
                         "willing to cut hesitations and rambling.")
        elif pause > 0.6:
            notes.append("They like a relaxed delivery that breathes; keep natural pauses and "
                         "asides unless they clearly lose the message.")
        else:
            notes.append("They like natural delivery: trim dead air but keep the rhythm of speech.")
    if pace == "fast":
        notes.append("Favour momentum: keep the hook short and get to the point quickly.")
    elif pace == "slow":
        notes.append("Favour storytelling over speed: keep context and build-up that a fast edit would cut.")
    return TasteProfile(references=n, pace=pace, cuts_per_minute=cpm, median_shot_s=shot, median_pause_s=pause,
                        aspect=aspect, suggested=suggested, summary=summary, notes=notes)


def load(root: Path) -> Taste:
    path = Path(root) / TASTE_FILE
    if not path.is_file():
        return Taste()
    try:
        return Taste(**json.loads(path.read_text()))
    except (ValueError, TypeError):
        return Taste()


def save(root: Path, taste: Taste) -> None:
    path = Path(root) / TASTE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(taste.model_dump_json(indent=2))
    tmp.replace(path)
