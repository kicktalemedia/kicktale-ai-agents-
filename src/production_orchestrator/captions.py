"""Speech-aligned phrase caption generation and SRT serialization."""
from __future__ import annotations

import math
import re
from typing import Any


class CaptionAlignmentError(ValueError):
    """Raised when provider alignment cannot be mapped safely to narration text."""


def build_phrase_cues(text: str, alignment: dict[str, Any], *, offset: float = 0.0,
                      max_words: int = 6, max_chars: int = 34) -> list[tuple[float, float, str]]:
    """Group character timestamps into short, readable phrase cues."""
    if not isinstance(text, str) or not text.strip() or not isinstance(alignment, dict):
        raise CaptionAlignmentError("Narration text and character alignment are required.")
    chars = alignment.get("characters")
    starts = alignment.get("character_start_times_seconds")
    ends = alignment.get("character_end_times_seconds")
    if not all(isinstance(x, list) for x in (chars, starts, ends)):
        raise CaptionAlignmentError("Character alignment arrays are missing.")
    if not chars or len(chars) != len(starts) or len(chars) != len(ends):
        raise CaptionAlignmentError("Character alignment arrays must have equal non-zero lengths.")
    if "".join(chars) != text:
        raise CaptionAlignmentError("Character alignment does not match the exact narration text.")
    if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not math.isfinite(offset) or offset < 0:
        raise CaptionAlignmentError("Caption offset must be a finite non-negative number.")
    if isinstance(max_words, bool) or not isinstance(max_words, int) or max_words < 1:
        raise CaptionAlignmentError("max_words must be a positive integer.")
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise CaptionAlignmentError("max_chars must be a positive integer.")
    previous_start = previous_char_end = 0.0
    for start, end in zip(starts, ends):
        if (isinstance(start, bool) or isinstance(end, bool) or
            not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or
            not math.isfinite(start) or not math.isfinite(end) or start < previous_start or
            end < start or end < previous_char_end):
            raise CaptionAlignmentError("Character timestamps must be finite, non-negative, and monotonic.")
        previous_start, previous_char_end = float(start), float(end)

    words = []
    for match in re.finditer(r"\S+", text):
        first, last = match.start(), match.end() - 1
        word_start = min(float(x) for x in starts[first:last + 1])
        word_end = max(float(x) for x in ends[first:last + 1])
        if word_end <= word_start:
            raise CaptionAlignmentError("A word has no positive speech duration.")
        words.append((word_start, word_end, match.group(0)))
    cues = []
    group = []
    group_chars = 0
    for word in words:
        projected = group_chars + len(word[2]) + (1 if group else 0)
        if group and (len(group) >= max_words or projected > max_chars):
            cues.append((offset + group[0][0], offset + group[-1][1], " ".join(x[2] for x in group)))
            group, group_chars = [], 0
        group.append(word)
        group_chars += len(word[2]) + (1 if len(group) > 1 else 0)
    if group:
        cues.append((offset + group[0][0], offset + group[-1][1], " ".join(x[2] for x in group)))
    if not cues:
        raise CaptionAlignmentError("No words could be extracted from the alignment.")
    previous_end = offset
    for start, end, _ in cues:
        if start < previous_end or end <= start:
            raise CaptionAlignmentError("Generated caption cues overlap or have invalid timing.")
        previous_end = end
    return cues


def format_srt(timeline: list[tuple[float, float, str]], *, max_line_chars: int = 34) -> str:
    """Serialize caption cues to SRT with mobile-friendly line wrapping."""
    import textwrap

    def stamp(value: float) -> str:
        millis = round(value * 1000)
        hours, millis = divmod(millis, 3_600_000)
        minutes, millis = divmod(millis, 60_000)
        seconds, millis = divmod(millis, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

    blocks = []
    for index, (start, end, caption) in enumerate(timeline, start=1):
        if (isinstance(start, bool) or isinstance(end, bool) or
            not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or
            not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start):
            raise CaptionAlignmentError("SRT cue timestamps must be finite and increasing.")
        wrapped = textwrap.fill(" ".join(str(caption).split()), width=max_line_chars,
                                break_long_words=False, break_on_hyphens=False)
        blocks.append(f"{index}\n{stamp(start)} --> {stamp(end)}\n{wrapped}\n")
    return "\n".join(blocks) + ("\n" if blocks else "")
