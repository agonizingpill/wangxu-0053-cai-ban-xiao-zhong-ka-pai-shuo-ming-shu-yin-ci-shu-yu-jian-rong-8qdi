"""Invalidate and reschedule association clues when an old draft changes.

A wrong passage in the evidence edition is corrected by withdrawing
(``DELETE``) or supplementing (``POST``) a paragraph.  Every open case that
references the edited edition then has its previous co-occurrence clues
invalidated immediately and a new calculation scheduled.

Consecutive edits are fenced with a monotonic ``clue_generation``: each job
carries the generation it was scheduled for, and the worker only writes clues
when that generation is still current.  A stale job that finishes late therefore
returns a no-op instead of attaching expired clues back to the case.

The sample floor is four indexed passages in the evidence edition; below it the
case is marked ``insufficient_sample`` and no job is enqueued until enough
passages are supplemented.
"""
from core.errors import DomainError
from core.jobs import enqueue
from domain import erratum_cases, paragraph_index

MIN_SAMPLE_PARAGRAPHS = 4
JOB_KIND = "mine_word_associations"

# Four calculation states exposed by GET /errata/{code}.
PENDING = "pending"                      # 待算
FAILED = "failed"                        # 失败
INSUFFICIENT_SAMPLE = "insufficient_sample"  # 样本不足
UPDATED = "updated"                      # 已更新


def reference_paragraph_count(conn, case):
    """Number of indexed passages in the case's predecessor (evidence) edition."""
    return len(paragraph_index.transactions(conn, case["evidence_edition"]))


def _referenced_case_codes(conn, edition_code):
    """Open cases referencing the edition as evidence draft or printed run output."""
    rows = conn.execute(
        "SELECT c.code FROM insert_cases c "
        "JOIN press_runs r ON r.code = c.run "
        "WHERE c.state <> 'issued' "
        "  AND (c.evidence_edition = %s OR r.edition = %s) "
        "ORDER BY c.code",
        (edition_code, edition_code),
    ).fetchall()
    return [row["code"] for row in rows]


def schedule(conn, case, *, reason="paragraph_change"):
    """Invalidate the case's old clues and schedule its next calculation.

    The caller passes a case row; the row is locked again here so the generation
    bump serializes against a build currently finishing in the worker.
    """
    locked = erratum_cases.fetch(conn, case["code"], lock=True)
    code = locked["code"]
    generation = int(locked["clue_generation"]) + 1
    sample = reference_paragraph_count(conn, locked)

    # Old association clues expire immediately, even before the new run lands.
    conn.execute("DELETE FROM mined_rules WHERE case_code = %s", (code,))

    if sample < MIN_SAMPLE_PARAGRAPHS:
        conn.execute(
            "UPDATE insert_cases SET clue_state=%s, clue_generation=%s, clue_error=NULL, "
            "current_job_id=NULL, clue_updated_at=now() WHERE code=%s",
            (INSUFFICIENT_SAMPLE, generation, code),
        )
        return {
            "code": code,
            "clue_status": INSUFFICIENT_SAMPLE,
            "generation": generation,
            "reference_paragraphs": sample,
            "required_paragraphs": MIN_SAMPLE_PARAGRAPHS,
            "job": None,
        }

    job = enqueue(
        conn,
        JOB_KIND,
        {"code": code, "generation": generation, "reason": reason},
    )
    conn.execute(
        "UPDATE insert_cases SET clue_state=%s, clue_generation=%s, clue_error=NULL, "
        "current_job_id=%s, clue_updated_at=now() WHERE code=%s",
        (PENDING, generation, job["id"], code),
    )
    return {
        "code": code,
        "clue_status": PENDING,
        "generation": generation,
        "reference_paragraphs": sample,
        "required_paragraphs": MIN_SAMPLE_PARAGRAPHS,
        "job": dict(job),
    }


def on_paragraphs_changed(conn, edition_code):
    """Re-judge co-occurrence clues for every open case referencing an edition."""
    outcomes = []
    for code in _referenced_case_codes(conn, edition_code):
        case = erratum_cases.fetch(conn, code)
        outcomes.append(schedule(conn, case))
    return outcomes


def request_recalculation(conn, code):
    """Retry a failed calculation (or force a fresh pass) from the case API."""
    case = erratum_cases.fetch(conn, code, lock=True)
    if case["state"] == "issued":
        raise DomainError(409, "The approved insert is frozen; its clues cannot be recalculated")
    return schedule(conn, case, reason="manual_retry")


def note_job_failure(conn, payload, error):
    """Record 失败 on the case only when the failed job is the current generation."""
    if not isinstance(payload, dict) or "code" not in payload:
        return
    conn.execute(
        "UPDATE insert_cases SET clue_state=%s, clue_error=%s, clue_updated_at=now() "
        "WHERE code=%s AND clue_generation=%s AND clue_state=%s",
        (FAILED, str(error)[:1000], payload["code"], payload.get("generation"), PENDING),
    )


def computation(conn, case):
    """Read model for the four-way calculation status shown by the case API."""
    job = None
    if case.get("current_job_id") is not None:
        job = conn.execute(
            "SELECT id, kind, status, error, created_at, completed_at "
            "FROM jobs WHERE id=%s",
            (case["current_job_id"],),
        ).fetchone()
    return {
        "status": case["clue_state"],
        "generation": int(case["clue_generation"]),
        "error": case["clue_error"],
        "job_id": case["current_job_id"],
        "job": dict(job) if job is not None else None,
        "reference_paragraphs": reference_paragraph_count(conn, case),
        "required_paragraphs": MIN_SAMPLE_PARAGRAPHS,
        "updated_at": case["clue_updated_at"],
    }
