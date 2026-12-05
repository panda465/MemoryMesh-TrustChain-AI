import re
from .database import db, now, log

def add_evidence(eid,title,body,source,source_date,memory_id=None):
    with db() as c:
        i=c.execute("INSERT INTO evidence(entity_id,title,body,source,source_date,memory_id,created) VALUES(?,?,?,?,?,?,?)",(eid,title,body,source,source_date,memory_id,now())).lastrowid
    log("TrustChain","ADD_EVIDENCE",f"Evidence #{i}: {title}")
    return i

def evidence(eid):
    with db() as c: return c.execute("SELECT * FROM evidence WHERE entity_id=? ORDER BY created DESC",(eid,)).fetchall()

def review(evid):
    with db() as c:
        ev=c.execute("SELECT * FROM evidence WHERE id=?",(evid,)).fetchone()
        if not ev: return "NOT_FOUND","Evidence not found."
        if not ev["body"].strip():
            result,reason="INSUFFICIENT","Evidence text is empty."
        elif ev["memory_id"]:
            mem=c.execute("SELECT value FROM memories WHERE id=?",(ev["memory_id"],)).fetchone()
            terms=[x for x in re.findall(r"[a-z0-9]+",mem["value"].lower()) if len(x)>2] if mem else []
            matched=[x for x in terms if x in ev["body"].lower()]
            if terms and len(matched)==len(terms):
                result,reason="POSSIBLY_SUPPORTS","All meaningful terms from the linked memory value appear in the supplied evidence text. This is only text matching; source authenticity and truth are not established."
            elif matched:
                result,reason="INSUFFICIENT","Only some terms from the linked memory value appear in the supplied evidence text. More context is needed."
            else:
                result,reason="INSUFFICIENT","The linked memory value was not found in the supplied evidence text."
        else:
            result,reason="REVIEW_REQUIRED","Evidence is stored but not linked to a specific memory claim. Human review is required."
        c.execute("UPDATE evidence SET result=?,reason=? WHERE id=?",(result,reason,evid))
    log("TrustChain","REVIEW_EVIDENCE",f"Evidence #{evid}: {result}")
    return result,reason

def audit_rows():
    with db() as c: return c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 200").fetchall()
