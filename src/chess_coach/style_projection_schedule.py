"""Fingerprint bounded schedule and purpose edges, including absent requests."""

from .style_projection_purpose import requests_for


def _pending(source, key, table, statuses, label):
    marks = ",".join("?" for _ in statuses)
    source.query(
        label,
        f"""SELECT 1 FROM {table} s JOIN style_schedule_cycles c ON c.id=s.cycle_id
        WHERE c.learner_key=? AND s.status IN ({marks}) LIMIT 50001""",
        (key, *statuses),
    )


def _slots(source, cycles):
    if not cycles:
        return [], []
    marks = ",".join("?" for _ in cycles)
    slots = source.query(
        "schedule-slots",
        f"""SELECT s.id,s.cycle_id,s.kind,s.game_id,s.position_id,s.status,s.detail,s.request_id,
        c.sequence,c.coverage_json FROM style_schedule_slots s
        JOIN style_schedule_cycles c ON c.id=s.cycle_id
        WHERE s.cycle_id IN ({marks}) ORDER BY c.sequence DESC,s.id DESC LIMIT 50001""",
        tuple(cycles),
    )
    protection = source.query(
        "protection-slots",
        f"""SELECT p.id,p.cycle_id,p.game_id,p.position_id,p.evidence_id,p.binding_json,
        p.slot_id,p.request_id,p.status,p.detail,c.sequence
        FROM style_protection_allocations p JOIN style_schedule_cycles c ON c.id=p.cycle_id
        WHERE p.cycle_id IN ({marks}) ORDER BY c.sequence DESC,p.id DESC LIMIT 50001""",
        tuple(cycles),
    )
    return slots, protection


def schedule(source, key, games):
    rows = source.query(
        "schedule-cycles",
        """SELECT id,learner_key,sequence,coverage_json,created_at
        FROM style_schedule_cycles WHERE learner_key=? ORDER BY sequence DESC LIMIT 101""",
        (key,),
    )
    slots, protection = _slots(source, [row[0] for row in rows[:100]])
    _pending(
        source,
        key,
        "style_schedule_slots",
        ("ready", "pending", "running", "interrupted"),
        "schedule-pending",
    )
    _pending(
        source,
        key,
        "style_protection_allocations",
        ("ready", "pending", "running", "interrupted", "waiting_overlap"),
        "protection-pending",
    )
    requests = _values(slots, 7, None)
    requests.update(_values(protection, 7, None))
    positions = _values(slots, 4, (3, games))
    positions.update(_values(protection, 3, (2, games)))
    return positions, requests_for(source, key, requests)


def _values(rows, index, membership):
    result = set()
    for row in rows:
        if row[index] is None:
            continue
        if membership is None or row[membership[0]] in membership[1]:
            result.add(row[index])
    return result
