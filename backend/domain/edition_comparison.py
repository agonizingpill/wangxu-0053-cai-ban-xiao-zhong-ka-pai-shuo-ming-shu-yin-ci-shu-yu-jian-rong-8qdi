"""Separate association clues from actual printed passages and same-word semantic changes."""
from hashlib import sha256
import json
from psycopg.types.json import Jsonb

from domain import apriori_words,booklet_registry as book,erratum_cases,paragraph_index
from domain.recompute import MIN_SAMPLE_PARAGRAPHS, INSUFFICIENT_SAMPLE, UPDATED


def build(conn,code,generation=None):
    """Compute one generation of clues for a case.

    The case row is locked for the whole calculation.  A job whose payload
    generation is no longer current (a stale task from an earlier draft edit)
    returns without writing anything, so a late finish can never reattach
    expired clues.  Derived proof/verification rows are reconciled with upserts
    that keep existing folio vouchers and sense wording.
    """
    case=erratum_cases.fetch(conn,code,lock=True)
    job_generation=int(case["clue_generation"]) if generation is None else int(generation)
    if case["state"]=="issued" or job_generation!=int(case["clue_generation"]):
        return {"code":code,"superseded":True,
                "job_generation":job_generation,"current_generation":int(case["clue_generation"])}

    output=book.run(conn,case["run"])["edition"]
    input_sections=paragraph_index.transactions(conn,case["evidence_edition"])
    if len(input_sections)<MIN_SAMPLE_PARAGRAPHS:
        conn.execute("DELETE FROM mined_rules WHERE case_code=%s",(code,))
        conn.execute(
            "UPDATE insert_cases SET clue_state=%s, clue_error=NULL, clue_updated_at=now() "
            "WHERE code=%s",(INSUFFICIENT_SAMPLE,code),
        )
        return {"code":code,"insufficient_sample":True,
                "reference_paragraphs":len(input_sections)}

    clues=apriori_words.rules(input_sections,case["old_word"])
    digest=sha256(json.dumps(input_sections,separators=(",",":"),sort_keys=True).encode()).hexdigest()
    conn.execute(
        "INSERT INTO mined_rules(case_code,scanned_sections,associations,input_digest) "
        "VALUES (%s,%s,%s,%s) "
        "ON CONFLICT (case_code) DO UPDATE SET "
        "scanned_sections=EXCLUDED.scanned_sections, associations=EXCLUDED.associations, "
        "input_digest=EXCLUDED.input_digest",
        (code,len(input_sections),Jsonb(clues),digest),
    )

    touched=set()
    for section in paragraph_index.transactions(conn,output):
        if case["old_word"] in section["words"]:
            # Existing proof_ticket/checked_page/checked_by are deliberately
            # not overwritten: folio verification and its vouchers survive recomputation.
            conn.execute(
                "INSERT INTO affected_passages(case_code,edition,paragraph,expected_page) "
                "VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (case_code,paragraph) DO UPDATE SET expected_page=EXCLUDED.expected_page",
                (code,output,section["ref"],section["printed_page"]),
            )
            touched.update(section["words"])
    touched.add(case["replacement"])
    changes=conn.execute(
        "SELECT p.word,p.meaning_code AS printed,h.meaning_code AS historic FROM edition_terms p "
        "JOIN edition_terms h USING(word) WHERE p.edition=%s AND h.edition=%s AND p.word=ANY(%s) "
        "AND p.meaning_code<>h.meaning_code ORDER BY p.word",(output,case["evidence_edition"],sorted(touched)),
    ).fetchall()
    for row in changes:
        # Preserve explicit_wording/verified_by from an already completed sense review.
        conn.execute(
            "INSERT INTO sense_conflicts(case_code,word,earlier_meaning,printed_meaning) "
            "VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (case_code,word) DO UPDATE SET "
            "earlier_meaning=EXCLUDED.earlier_meaning, printed_meaning=EXCLUDED.printed_meaning",
            (code,row["word"],row["historic"],row["printed"]),
        )
    # First successful run advances mining -> review; later recomputes keep review
    # so pages already under verification stay actionable.
    conn.execute(
        "UPDATE insert_cases SET state=CASE WHEN state='mining' THEN 'review' ELSE state END, "
        "clue_state=%s, clue_error=NULL, clue_updated_at=now() WHERE code=%s",
        (UPDATED,code),
    )
    return findings(conn,code)


def findings(conn,code):
    mining=conn.execute("SELECT * FROM mined_rules WHERE case_code=%s",(code,)).fetchone()
    sections=conn.execute("SELECT * FROM affected_passages WHERE case_code=%s ORDER BY expected_page,paragraph",
                          (code,)).fetchall()
    conflicts=conn.execute("SELECT * FROM sense_conflicts WHERE case_code=%s ORDER BY word",(code,)).fetchall()
    return {"mining":mining,"proof_pages":sections,"meaning_changes":conflicts}
