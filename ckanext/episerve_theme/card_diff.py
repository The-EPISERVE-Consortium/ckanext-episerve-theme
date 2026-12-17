"""The "Changes" page of a pathogen card: turn the API's diff of two versions into what the page shows.

Nothing here imports CKAN, so it can be tested on its own.
"""

import difflib
import json
import re

from .pathogen_card import _context, _dict, _dicts, _estimate, _group, _name, _source, _text

VERSION = re.compile(r"\d+\.\d+")
_LABELS = {"added": "Added", "removed": "Removed", "changed": "Changed", "excluded": "Excluded",
           "superseded": "Superseded", "included": "In use again"}
_FIELDS = {"summary.sd": "SD", "context.sample_size": "Sample size", "excluded_reason": "Reason",
           "superseded_by": "Replaced by", "source.doi": "DOI", "source.url": "URL", "review": "Review"}
_CONTEXT_LINES = 1      # unchanged sentences shown around a change in a text


def _label(path: str) -> str:
    if path in _FIELDS:
        return _FIELDS[path]
    parts = [p for p in path.split(".") if p not in ("summary", "context")]
    return _name(" ".join(parts)) if parts else path


def _value(value) -> str:
    if isinstance(value, str):
        return value
    return _text(value) or json.dumps(value, ensure_ascii=False)


def _sentences(text: str) -> list:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if s]


def text_diff(old: str, new: str) -> list:
    """Two texts compared by sentence: blocks of ``{"kind": same|del|add|skip, "lines": [...]}``."""
    a, b = _sentences(old), _sentences(new)
    blocks = []
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(ops):
        if op == "equal":
            lines = a[i1:i2]
            head = _CONTEXT_LINES if n > 0 else 0
            tail = _CONTEXT_LINES if n < len(ops) - 1 else 0
            if len(lines) > head + tail + 1:
                if head:
                    blocks.append({"kind": "same", "lines": lines[:head]})
                blocks.append({"kind": "skip", "lines": lines[head:len(lines) - tail]})
                if tail:
                    blocks.append({"kind": "same", "lines": lines[-tail:]})
            else:
                blocks.append({"kind": "same", "lines": lines})
            continue
        if i2 > i1:
            blocks.append({"kind": "del", "lines": a[i1:i2]})
        if j2 > j1:
            blocks.append({"kind": "add", "lines": b[j1:j2]})
    return blocks


def _field(change: dict) -> dict:
    path = _text(change.get("field"))
    old, new = change.get("old"), change.get("new")
    if isinstance(old, str) and isinstance(new, str) and max(len(old), len(new)) > 120:
        return {"label": _label(path), "text": text_diff(old, new)}
    return {"label": _label(path),
            "old": _value(old) if "old" in change else None, "new": _value(new) if "new" in change else None}


def _record(entry: dict) -> dict:
    change = _text(entry.get("change"))
    record = _dict(entry.get("record"))
    about = record or _dict(entry.get("about"))
    context = _dict(about.get("context"))
    group = _group(context)
    return {
        "id": _text(entry.get("id")), "kind": change if change in _LABELS else "changed",
        "label": _LABELS.get(change, "Changed"),
        "parameter": _name(_text(about.get("parameter"))) if _text(about.get("parameter")) else "Estimate",
        "context": [*([group] if group else []), *_context(context)],
        "estimate": _estimate(record) if record else [],
        "source": _source(_dict(record.get("source"))) if record else {},
        "fields": [_field(f) for f in _dicts(entry.get("fields"))],
    }


def _review_only(entry: dict) -> str:
    """The new review mark when that is all that changed in the record, else empty."""
    fields = _dicts(entry.get("fields"))
    if len(fields) == 1 and fields[0].get("field") == "review":
        return _text(fields[0].get("new"))
    return ""


def view(diff, releases) -> dict | None:
    """What the page shows for the API's answer ``diff``; ``releases`` are the card's versions, for the picker."""
    if not isinstance(diff, dict) or not isinstance(diff.get("records"), list):
        return None
    records, reviewed = [], {}
    for entry in _dicts(diff["records"]):
        mark = _review_only(entry)
        if mark:
            reviewed.setdefault(mark, []).append(_text(entry.get("id")))
        else:
            records.append(_record(entry))
    fields = [_field(f) for f in _dicts(diff.get("fields"))]
    counts = {}
    for r in records:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    summary = [f"{n} {'estimate' if n == 1 else 'estimates'} {_LABELS[k].lower()}" for k, n in counts.items()]
    marks = [f"{len(ids)} {'estimate' if len(ids) == 1 else 'estimates'} marked as {mark}" for mark, ids in reviewed.items()]
    summary += marks + [f"{f['label'].lower()} edited" for f in fields]
    versions = []
    for release in _dicts(releases):
        number = _text(release.get("version"))
        if VERSION.fullmatch(number):
            versions.append({"version": number, "date": _text(release.get("published_at"))[:10],
                             "withdrawn": bool(release.get("withdrawn"))})
    versions.sort(key=lambda r: tuple(int(n) for n in r["version"].split(".")), reverse=True)
    return {
        "from": _text(_dict(diff.get("from")).get("release")), "to": _text(_dict(diff.get("to")).get("release")),
        "summary": summary, "records": records, "fields": fields, "versions": versions,
        "reviewed": [{"text": text, "ids": ", ".join(ids)} for text, ids in zip(marks, reviewed.values())],
    }
