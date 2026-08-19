"""Heuristic segmentation of decisions into Facts / Procedural History /
Reasons / Disposition spans.

The three Phase-1 forums (SST, CHRT, TCC) publish templated decisions whose
sections are announced by short heading lines. We classify heading lines by a
bilingual keyword map and emit auditable character-offset spans. Everything
before the "Decision Content" marker (site chrome + metadata) is the `header`
segment; text under an unrecognised heading is `other`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_HEADING_LEN = 70

# Order matters only for readability; matching is exact on the normalised line.
_KEYWORDS: dict[str, str] = {}


def _add(segment_type: str, *phrases: str) -> None:
    for p in phrases:
        _KEYWORDS[p] = segment_type


_add("facts",
     "overview", "background", "facts", "the facts", "factual background",
     "evidence", "the evidence", "agreed statement of facts",
     "summary of facts", "statement of facts", "introduction",
     "apercu", "contexte", "faits", "les faits", "expose des faits",
     "preuve", "la preuve", "resume des faits")
_add("procedural_history",
     "procedural history", "procedural background", "preliminary matters",
     "preliminary matter", "preliminary issue", "preliminary issues",
     "history of the proceedings", "history of proceedings", "proceedings",
     "historique", "historique des procedures", "questions preliminaires",
     "question preliminaire", "historique de l'instance")
_add("reasons",
     "analysis", "my analysis", "issue", "issues", "issues on appeal",
     "reasons", "reasons for decision", "reasons for judgment", "discussion",
     "submissions", "the law", "law", "legal framework", "applicable law",
     "positions of the parties", "parties' positions", "arguments",
     "the issues", "issue and analysis", "issues and analysis",
     "what the law says", "matters i have to consider first",
     "reasons for my decision", "standard of review", "norme de controle",
     "analyse", "mon analyse", "question en litige", "questions en litige",
     "motifs", "motifs de la decision", "motifs du jugement",
     "cadre juridique", "droit applicable", "observations",
     "position des parties", "pretentions des parties", "ce que dit la loi")
_add("disposition",
     "conclusion", "conclusions", "decision", "the decision", "disposition",
     "order", "orders", "judgment", "remedy", "remedies", "result",
     "decision and reasons", "formal order",
     "decision and reasons decision", "reasons and decision decision",
     "decision", "dispositif", "ordonnance", "conclusion", "conclusions",
     "jugement", "reparation", "reparations", "mesures de redressement")

_HEADER_END_MARKERS = ("decision content", "contenu de la decision")

_ACCENTS = str.maketrans("àâäçéèêëîïôöùûüÿœæ", "aaaceeeeiioouuuyoa")
_LEADING_NUM = re.compile(r"^(?:[ivxlc]+\.|[a-z]\)|\(?\d+(?:\.\d+)*\)?[.):]?)\s+")


@dataclass
class Segment:
    seq: int
    segment_type: str
    heading: str | None
    start_char: int
    end_char: int


def _normalise(line: str) -> str:
    s = line.strip().lower().translate(_ACCENTS)
    s = s.rstrip(":").rstrip()
    s = _LEADING_NUM.sub("", s)  # "1. Overview", "A) Facts", "II. Analysis"
    return s


_PARA_PREFIX = re.compile(r"^(.{3,60}?)\s*\[\d+\]")


def classify_heading(line: str) -> str | None:
    """Return a segment type if the line is a recognised heading, else None."""
    stripped = line.strip()
    if not stripped or len(stripped) > MAX_HEADING_LEN:
        return None
    if stripped.endswith((".", "?", ";", ",")):
        return None
    return _KEYWORDS.get(_normalise(stripped))


def classify_line(line: str) -> tuple[str, str] | None:
    """Classify a line as a section boundary.

    Handles both standalone heading lines and (common in SST scrapes) headings
    glued to the first numbered paragraph, e.g. "Analysis [12] The Appellant...".
    Returns (segment_type, heading_text) or None.
    """
    own = classify_heading(line)
    if own is not None:
        return own, line.strip()
    m = _PARA_PREFIX.match(line.strip())
    if m:
        seg_type = _KEYWORDS.get(_normalise(m.group(1)))
        if seg_type is not None:
            return seg_type, m.group(1).strip()
    return None


def segment_text(text: str) -> list[Segment]:
    """Split a decision into ordered, non-overlapping segments covering the
    full text. Consecutive spans of the same type are merged."""
    lines = text.split("\n")
    # Line start offsets.
    offsets: list[int] = []
    pos = 0
    for line in lines:
        offsets.append(pos)
        pos += len(line) + 1

    # Header: everything up to and including the "Decision Content" marker.
    header_end_line = 0
    for i, line in enumerate(lines[:400]):
        if _normalise(line) in _HEADER_END_MARKERS:
            header_end_line = i + 1
            break

    # (type, heading, first_line) boundaries after the header.
    boundaries: list[tuple[str, str | None, int]] = []
    for i in range(header_end_line, len(lines)):
        hit = classify_line(lines[i])
        if hit is not None:
            boundaries.append((hit[0], hit[1], i))

    segments: list[Segment] = []

    def add(seg_type: str, heading: str | None, start_line: int, end_line: int) -> None:
        if start_line >= end_line:
            return
        start = offsets[start_line]
        end = (offsets[end_line - 1] + len(lines[end_line - 1])
               if end_line - 1 < len(lines) else len(text))
        if segments and segments[-1].segment_type == seg_type:
            segments[-1].end_char = end  # merge consecutive same-type spans
            return
        segments.append(Segment(len(segments), seg_type, heading, start, end))

    if header_end_line > 0:
        add("header", None, 0, header_end_line)

    first_body = boundaries[0][2] if boundaries else len(lines)
    if header_end_line < first_body:
        add("header" if not boundaries and header_end_line == 0 else "other",
            None, header_end_line, first_body)

    for idx, (seg_type, heading, start_line) in enumerate(boundaries):
        end_line = boundaries[idx + 1][2] if idx + 1 < len(boundaries) else len(lines)
        add(seg_type, heading, start_line, end_line)

    for seq, seg in enumerate(segments):
        seg.seq = seq
    return segments
