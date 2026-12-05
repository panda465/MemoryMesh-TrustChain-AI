from .database import db, now, log

def entities():
    with db() as c: return c.execute("SELECT * FROM entities ORDER BY name").fetchall()

def create_entity(name, kind, description):
    with db() as c:
        i=c.execute("INSERT INTO entities(name,kind,description,created) VALUES(?,?,?,?)",(name,kind,description,now())).lastrowid
    log("MemoryMesh","CREATE_ENTITY",f"{kind}: {name}")
    return i

def relationships(eid):
    with db() as c:
        return c.execute("""SELECT r.*,s.name source_name,t.name target_name FROM relationships r JOIN entities s ON s.id=r.source_id JOIN entities t ON t.id=r.target_id WHERE r.source_id=? OR r.target_id=? ORDER BY r.valid_from""",(eid,eid)).fetchall()

def add_relationship(source_id, relation, target_id, valid_from, source):
    with db() as c:
        i=c.execute("INSERT INTO relationships(source_id,relation,target_id,valid_from,source,recorded) VALUES(?,?,?,?,?,?)",(source_id,relation,target_id,valid_from,source,now())).lastrowid
    log("MemoryMesh","ADD_RELATIONSHIP",f"{source_id} -{relation}-> {target_id}")
    return i

def add_memory(eid, attribute, value, context, valid_from, source):
    with db() as c:
        duplicate=c.execute(
            """SELECT * FROM memories WHERE entity_id=? AND lower(attribute)=lower(?)
               AND lower(trim(value))=lower(trim(?))
               AND status IN ('active','pending_clarification')
               ORDER BY recorded DESC LIMIT 1""",
            (eid,attribute,value)
        ).fetchone()
        if duplicate:
            mid=duplicate["id"]
            decision="DUPLICATE"
            conflict=False
        else:
            old=c.execute(
                "SELECT * FROM memories WHERE entity_id=? AND lower(attribute)=lower(?) AND status='active'",
                (eid,attribute)
            ).fetchall()
            conflict=any(x["value"].strip().casefold()!=value.strip().casefold() for x in old)
            status="pending_clarification" if conflict else "active"
            decision="FLAG" if conflict else "ADD"
            mid=c.execute(
                "INSERT INTO memories(entity_id,attribute,value,context,valid_from,recorded,source,status,decision) VALUES(?,?,?,?,?,?,?,?,?)",
                (eid,attribute,value,context,valid_from,now(),source,status,decision)
            ).lastrowid
            if conflict:
                q=f"New information says '{value}', while an active record says '{old[0]['value']}' for '{attribute}'. Is this a different time period, an exception, or a correction?"
                c.execute("INSERT INTO clarifications(entity_id,memory_id,question,created) VALUES(?,?,?,?)",(eid,mid,q,now()))
    log("MemoryMesh",decision,f"Memory #{mid}: {attribute}={value}; {'duplicate ignored' if decision == 'DUPLICATE' else status}")
    return mid, decision, conflict

def memories(eid):
    with db() as c: return c.execute("SELECT * FROM memories WHERE entity_id=? ORDER BY valid_from,recorded",(eid,)).fetchall()

def answer(eid, question):
    """Answer supported questions from this entity's stored records only."""
    q = question.casefold()
    with db() as c:
        e = c.execute("SELECT * FROM entities WHERE id=?", (eid,)).fetchone()
        rel = c.execute(
            """SELECT r.*, t.name target FROM relationships r
               JOIN entities t ON t.id=r.target_id
               WHERE r.source_id=? AND r.status='active'
               ORDER BY r.valid_from""", (eid,)
        ).fetchall()
        mem = c.execute(
            """SELECT * FROM memories WHERE entity_id=?
               ORDER BY COALESCE(valid_from,''), recorded, id""", (eid,)
        ).fetchall()

    if not e:
        return "The selected entity was not found."

    # Domain-specific temporal retrieval: do not let the language model guess
    # which occupation is current or confuse the order of stored records.
    if any(w in q for w in ("occupation", "job", "profession", "career")):
        occ = [m for m in mem if m["attribute"].casefold() == "occupation"]
        if not occ:
            return f"No occupation records are stored for {e['name']}."

        # Collapse repeated identical values while preserving their first-seen order.
        unique = []
        seen = set()
        for m in occ:
            key = m["value"].strip().casefold()
            if key not in seen:
                unique.append(m)
                seen.add(key)

        active = [m for m in occ if m["status"] == "active"]
        pending = [m for m in occ if m["status"] == "pending_clarification"]
        current_values = []
        for m in active:
            if m["value"].strip().casefold() not in [v.casefold() for v in current_values]:
                current_values.append(m["value"].strip())

        if any(w in q for w in ("history", "previous", "past", "earlier", "chronological", "list", "complete")):
            lines = []
            for m in unique:
                label = "current" if m["status"] == "active" else (
                    "awaiting clarification" if m["status"] == "pending_clarification" else "historical"
                )
                lines.append(f"- {m['value']} ({label})")
            current_text = ", ".join(current_values) if current_values else "not established"
            result = f"Occupation history for {e['name']} (ordered by recorded history; exact career dates are not available):\\n"
            result += "\\n".join(lines)
            result += f"\\nCurrent occupation in the database: {current_text}."
            if pending:
                result += " A pending occupation conflict remains unresolved."
            return result

        if current_values:
            result = f"Current occupation recorded for {e['name']}: {', '.join(current_values)}."
        else:
            result = f"No confirmed current occupation is recorded for {e['name']}."
        if pending:
            result += " There is also a pending occupation claim awaiting clarification."
        return result

    if any(w in q for w in ["property", "properties", "own", "ownership"]):
        if not rel:
            return "No active ownership relationships are recorded."
        return f"Database records show {len(rel)} active recorded ownership relationship(s) for {e['name']}:\\n" + "\\n".join(f"- {r['target']} since {r['valid_from'] or 'unknown date'}" for r in rel) + "\\nThis is a record count, not independent legal confirmation."

    if any(w in q for w in ["history", "previous", "past", "earlier", "chronological", "list", "show"]):
        return "Stored history (ordered by recorded date):\\n" + ("\\n".join(f"- {m['attribute']}: {m['value']} ({m['status']}; valid from {m['valid_from'] or 'unknown date'})" for m in mem) if mem else "No memory records yet.")

    active = [m for m in reversed(mem) if m["status"] == "active"]
    if not active:
        active = list(reversed(mem))
    return "Latest stored facts (active records first):\\n" + ("\\n".join(f"- {m['attribute']}: {m['value']} [{m['status']}]" for m in active[:10]) if active else "No facts stored yet.")
