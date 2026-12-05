from .database import db, now, log

def questions(eid):
    with db() as c:
        return c.execute("SELECT * FROM clarifications WHERE entity_id=? AND status IN ('OPEN','ANSWERED') ORDER BY created DESC",(eid,)).fetchall()

def respond(qid,response):
    with db() as c:
        c.execute("UPDATE clarifications SET response=?,status='ANSWERED' WHERE id=?",(response,qid))
    log("ClarificationManager","USER_RESPONSE",f"Clarification #{qid}: {response}")

def resolve(memory_id, outcome, explanation):
    with db() as c:
        m=c.execute("SELECT * FROM memories WHERE id=?",(memory_id,)).fetchone()
        if not m: raise ValueError("Memory not found")
        if outcome=="accept_new":
            c.execute("UPDATE memories SET status='historical',decision='PRESERVE' WHERE entity_id=? AND lower(attribute)=lower(?) AND id<>? AND status='active'",(m["entity_id"],m["attribute"],memory_id))
            c.execute("UPDATE memories SET status='active',decision='UPDATE' WHERE id=?",(memory_id,))
        else:
            c.execute("UPDATE memories SET status='historical',decision='PRESERVE' WHERE id=?",(memory_id,))
        c.execute("UPDATE clarifications SET status='RESOLVED' WHERE memory_id=?",(memory_id,))
    log("ClarificationManager","RESOLVE",f"Memory #{memory_id}: {outcome}; {explanation}")
