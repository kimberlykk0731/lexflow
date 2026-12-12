"""Compare two stored turns so the UI can show what a correction changed.

The agent's selling point is that a corrected fact triggers a recalculation
instead of reusing the old conclusion.  The chat only shows the newest memo, so
without this diff the 150,000 -> 120,000 change is invisible after the fact.
"""
from __future__ import annotations


def conclusion_amount(payload: dict) -> float | None:
    """The headline amount of a stored turn, if it computed one.

    Dismissal compensation lives in ``metadata.compensation``; the other labour
    claims put a calculator result under ``metadata.per_claim[*].calculation``.
    """
    analysis = payload.get("analysis") or {}
    metadata = analysis.get("metadata") or {}
    compensation = metadata.get("compensation") or {}
    if isinstance(compensation, dict) and compensation.get("ok"):
        return float(compensation.get("amount") or 0.0)
    total = 0.0
    found = False
    for item in (metadata.get("per_claim") or {}).values():
        calculation = (item or {}).get("calculation") or {}
        if isinstance(calculation, dict) and calculation.get("ok"):
            found = True
            total += float(calculation.get("amount") or 0.0)
    return total if found else None


def coverage_rate(payload: dict) -> float | None:
    rate = (payload.get("coverage") or {}).get("rate")
    return float(rate) if isinstance(rate, (int, float)) else None


def change_impact(previous: dict | None, current: dict | None) -> dict | None:
    """Return a small diff when ``current`` follows a fact revision.

    ``None`` means there is nothing worth showing: no analysis, no revision
    change, or no change in amount/coverage.  Both arguments are stored
    ``TurnResult`` payloads (newest last).
    """
    if not previous or not current:
        return None
    previous_revision = int(previous.get("revision") or 0)
    revision = int(current.get("revision") or 0)
    if revision <= previous_revision:
        return None
    previous_amount = conclusion_amount(previous)
    amount = conclusion_amount(current)
    previous_rate = coverage_rate(previous)
    rate = coverage_rate(current)
    if previous_amount == amount and previous_rate == rate:
        return None
    return {
        "previous_revision": previous_revision,
        "revision": revision,
        "previous_amount": previous_amount,
        "amount": amount,
        "previous_rate": previous_rate,
        "rate": rate,
        "changed": list(current.get("changed") or []),
    }
