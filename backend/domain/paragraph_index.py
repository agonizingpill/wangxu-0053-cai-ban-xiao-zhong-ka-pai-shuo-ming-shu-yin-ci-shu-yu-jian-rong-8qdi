"""Apply an authored glossary to numbered rule passages."""
from pydantic import BaseModel,Field
from core.errors import DomainError
from domain import booklet_registry as book


class ParagraphInput(BaseModel):
    ref:book.Code
    printed_page:int=Field(ge=1,le=200,strict=True)
    words:list[book.Code]=Field(min_length=1,max_length=18)


def add(conn,edition,data):
    book.edition(conn,edition)
    keys=sorted(set(data.words))
    available=conn.execute("SELECT word FROM edition_terms WHERE edition=%s AND word=ANY(%s)",
                           (edition,keys)).fetchall()
    if {r["word"] for r in available}!=set(keys):
        raise DomainError(409,"Every passage token must be defined in its own edition glossary")
    row=conn.execute(
        "INSERT INTO rule_paragraphs(edition,ref,printed_page) VALUES (%s,%s,%s) RETURNING *",
        (edition,data.ref,data.printed_page),
    ).fetchone()
    for word in keys:
        conn.execute("INSERT INTO paragraph_words(edition,paragraph,word) VALUES (%s,%s,%s)",(edition,data.ref,word))
    # Supplementing a (possibly corrected) passage changes the old-draft sample,
    # so every open case referencing this edition must invalidate and recompute.
    from domain import recompute
    recompute.on_paragraphs_changed(conn,edition)
    return row


def remove(conn,edition,ref):
    """Withdraw a recorded passage; its word links are removed with it."""
    book.edition(conn,edition)
    row=conn.execute(
        "SELECT edition,ref,printed_page FROM rule_paragraphs WHERE edition=%s AND ref=%s FOR UPDATE",
        (edition,ref),
    ).fetchone()
    if row is None:
        raise DomainError(404,"Passage is not indexed in this edition")
    conn.execute("DELETE FROM paragraph_words WHERE edition=%s AND paragraph=%s",(edition,ref))
    conn.execute("DELETE FROM rule_paragraphs WHERE edition=%s AND ref=%s",(edition,ref))
    # The trigger fires for every withdrawal, including passages that never
    # contain the obsolete term: basket counts and support thresholds move and
    # co-occurrence selection must be judged again.
    from domain import recompute
    recalculations=recompute.on_paragraphs_changed(conn,edition)
    return {"edition":edition,"ref":ref,"printed_page":row["printed_page"],
            "recalculations":recalculations}


def transactions(conn,edition):
    return conn.execute(
        "SELECT p.ref,p.printed_page,array_agg(w.word ORDER BY w.word) AS words "
        "FROM rule_paragraphs p JOIN paragraph_words w ON (p.edition,p.ref)=(w.edition,w.paragraph) "
        "WHERE p.edition=%s GROUP BY p.ref,p.printed_page ORDER BY p.ref",(edition,),
    ).fetchall()
