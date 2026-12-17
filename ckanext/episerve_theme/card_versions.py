"""The published versions of a pathogen or scenario card, as the card's page shows them.

Nothing here imports CKAN, so it can be tested on its own.
"""

import re


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def versions_view(answer: dict) -> dict:
    """From the API's answer for a card: its versions (newest first) and what to say about the one shown."""
    stored = answer.get("releases")
    shown = _text(answer.get("version"))
    versions = []
    for release in stored if isinstance(stored, list) else []:
        if not isinstance(release, dict):
            continue
        version, commit = _text(release.get("version")), _text(release.get("commit"))
        if not re.fullmatch(r"\d+\.\d+", version) or not re.fullmatch(r"[0-9a-f]{64}", commit):
            continue
        withdrawn = release.get("withdrawn")
        versions.append({
            "version": version, "commit": commit, "short": commit[:8],
            "date": _text(release.get("published_at"))[:10],
            "withdrawn": (_text(withdrawn.get("reason")) or "withdrawn") if isinstance(withdrawn, dict) else "",
            "shown": commit == shown,
        })
    versions.sort(key=lambda r: tuple(int(n) for n in r["version"].split(".")), reverse=True)
    older_usable = False        # the API compares a version with the one before it that is not withdrawn
    for r in reversed(versions):
        r["has_previous"] = older_usable
        older_usable = older_usable or not r["withdrawn"]
    current = next((r for r in versions if r["shown"]), None)
    return {"versions": versions, "unpublished_changes": answer.get("unpublished_changes") is True,
            "withdrawn": current["withdrawn"] if current else ""}


def status_of(answer: dict) -> str:
    status = answer.get("status")
    return status if status in ("published", "withdrawn") else "draft"
