import json
import re
import streamlit as st
from backend.database import init, seed, db, now, log
from backend.memory_mesh import entities, create_entity, add_relationship, relationships, add_memory, memories, answer
from backend.trust_chain import add_evidence, evidence, review, audit_rows
from backend.clarification_manager import questions, respond, resolve
from ollama_client import available, generate

st.set_page_config(page_title="MemoryMesh + TrustChain", page_icon="🧠", layout="wide")
init()
seed()
st.title("🧠 MemoryMesh + TrustChain")
st.caption("Conversational memory and evidence-review prototype · fictional demo data")

# --- Conversational ingestion helpers ---
def _extract_json_object(raw):
    """Parse a JSON object even if the model wraps it in Markdown fences."""
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            raise ValueError("The local model did not return a JSON object.")
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("Unexpected extraction format.")
    return data


def _value_is_supported(value, source_text, attribute=""):
    """Reject model-generated values that cannot be grounded in the source text."""
    value = str(value or "").strip()
    source = str(source_text or "")
    if not value or not source:
        return False
    if value.casefold() in source.casefold():
        return True
    if attribute.lower() in {"joining_date", "date", "start_date", "valid_from"}:
        from datetime import datetime
        try:
            parsed = datetime.strptime(value, "%Y-%m-%d")
            variants = [parsed.strftime("%d %B %Y"), parsed.strftime("%d %b %Y"),
                        parsed.strftime("%B %d, %Y"), parsed.strftime("%b %d, %Y")]
            return any(v.casefold() in source.casefold() for v in variants)
        except ValueError:
            return False
    return False


def extract_with_local_ai(text, entity_name, model):
    """Extract only explicit facts, asking Ollama for JSON output."""
    prompt = f"""
You are an information-extraction component for a memory database.
Read the complete source text and extract every explicitly stated fact about the selected entity.
Do not summarize. Do not invent. Do not treat document notes or disclaimers as facts about the person.

Return exactly this JSON object:
{{
  "facts": [
    {{
      "entity": "{entity_name}",
      "attribute": "occupation | employer | joining_date | location | email | phone | other concise attribute",
      "value": "the exact fact value",
      "valid_from": "YYYY-MM-DD if explicitly stated, otherwise empty string",
      "context": "short supporting sentence copied or closely paraphrased from the source"
    }}
  ]
}}

Rules:
- The selected entity is {entity_name}. Attach personal facts to this entity.
- "Aarav Mehta is a Data Scientist" means attribute "occupation", value "Data Scientist".
- "Aarav Mehta works at Northstar Analytics" means attribute "employer", value "Northstar Analytics".
- "Aarav Mehta joined Northstar Analytics on 15 March 2025" means attribute "joining_date", value "2025-03-15".
- Convert an explicitly stated date to YYYY-MM-DD.
- Include all supported facts, not just the first one.
- Every extracted value MUST be explicitly present in the source text. Do not infer email, phone, location, employer, dates, or any other detail.
- For each fact, context must quote the exact supporting sentence from the source.
- Do not extract example values, placeholders, or information about another person.
- If no facts about the selected entity are stated, return {{"facts":[]}}.
- Return JSON only, with no prose or Markdown.

SOURCE TEXT:
{text}
"""
    raw = generate(prompt, model, format_json=True)
    data = _extract_json_object(raw)
    facts = data.get("facts", [])
    if not isinstance(facts, list):
        raise ValueError("The model's 'facts' field was not a list.")
    cleaned = []
    for item in facts:
        if not isinstance(item, dict):
            continue
        attr = str(item.get("attribute", item.get("field", ""))).strip().lower()
        value = str(item.get("value", item.get("fact", ""))).strip()
        if not attr or not value:
            continue
        fact_entity = str(item.get("entity", entity_name)).strip()
        # A model may omit the entity or repeat the selected person's name.
        if fact_entity and fact_entity.casefold() not in {entity_name.casefold(), "unknown", "person"}:
            # Do not discard an explicitly person-scoped fact merely because the model
            # used a slightly different entity label; the source must mention the selected person.
            if entity_name.casefold() not in text.casefold():
                continue
        if not _value_is_supported(value, text, attr):
            continue
        cleaned.append({
            "entity": entity_name,
            "attribute": attr,
            "value": value,
            "valid_from": str(item.get("valid_from", "")).strip(),
            "context": str(item.get("context", text)).strip()
        })
    return {"facts": cleaned}


def extract_fallback(text, entity_name):
    """Conservative parser for the known demonstration patterns; supports multi-line Markdown."""
    s = text.strip()
    facts = []
    low = s.casefold()
    if entity_name.casefold() not in low:
        return {"facts": []}

    def add(attribute, value, context, valid_from=""):
        value = value.strip().strip(" .!?;")
        if value:
            facts.append({
                "entity": entity_name, "attribute": attribute, "value": value,
                "valid_from": valid_from, "context": context.strip()
            })

    # Occupation: "Aarav Mehta is a Data Scientist."
    m = re.search(rf"\b{re.escape(entity_name)}\s+is\s+(?:an?\s+)?([^.\n]+)", s, re.I)
    if m:
        add("occupation", m.group(1), m.group(0))

    # Employer: "Aarav Mehta works at Northstar Analytics."
    m = re.search(rf"\b{re.escape(entity_name)}\s+works\s+at\s+([^.\n]+)", s, re.I)
    if m:
        add("employer", m.group(1), m.group(0))

    # Joining date: "Aarav Mehta joined Northstar Analytics on 15 March 2025."
    m = re.search(rf"\b{re.escape(entity_name)}\s+joined\s+(.+?)\s+on\s+(\d{{1,2}}\s+[A-Za-z]+\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})", s, re.I)
    if m:
        date_text = m.group(2)
        try:
            from datetime import datetime
            parsed = datetime.strptime(date_text, "%d %B %Y")
            date_iso = parsed.strftime("%Y-%m-%d")
        except ValueError:
            try:
                from datetime import datetime
                date_iso = datetime.strptime(date_text, "%d %b %Y").strftime("%Y-%m-%d")
            except ValueError:
                date_iso = date_text
        add("joining_date", date_iso, m.group(0), date_iso)

    # Explicit field-value forms remain supported.
    for pattern, attr in [
        (r"\boccupation\s*(?:is|:|=)\s*([^\n.]+)", "occupation"),
        (r"\bemployer\s*(?:is|:|=)\s*([^\n.]+)", "employer"),
        (r"\bjoining date\s*(?:is|:|=)\s*([^\n.]+)", "joining_date"),
        (r"\b(?:lives in|resides in)\s+([^\n.]+)", "location"),
        (r"\bemail\s*(?:is|:|=)\s*([^\n.]+)", "email"),
        (r"\bphone\s*(?:is|:|=)\s*([^\n.]+)", "phone"),
    ]:
        m = re.search(pattern, s, re.I)
        if m and not any(x["attribute"] == attr for x in facts):
            add(attr, m.group(1), m.group(0))

    return {"facts": facts}


def process_statement(text, entity_id, entity_name, model, use_ai):
    data = {"facts": []}
    ai_error = None
    if use_ai:
        try:
            data = extract_with_local_ai(text, entity_name, model)
        except Exception as exc:
            ai_error = str(exc)
    if not data.get("facts"):
        fallback = extract_fallback(text, entity_name)
        if fallback.get("facts"):
            data = fallback
    facts = data.get("facts", [])
    saved, flagged, duplicates = [], [], []
    for fact in facts:
        attr = str(fact.get("attribute", "")).strip()
        value = str(fact.get("value", "")).strip()
        if not attr or not value or not _value_is_supported(value, text, attr):
            continue
        valid = str(fact.get("valid_from", "")).strip() or now()[:10]
        context = str(fact.get("context", text)).strip()
        source_label = "Uploaded document" if "\\n" in text else "Conversational user input"
        mid, decision, conflict = add_memory(entity_id, attr, value, context, valid, source_label)
        if decision == "DUPLICATE":
            duplicates.append((mid, attr, value))
        elif conflict:
            flagged.append((mid, attr, value))
        else:
            saved.append((mid, attr, value))
    data["duplicates"] = duplicates
    data["ai_error"] = ai_error
    return saved, flagged, data

with st.sidebar:
    st.subheader("Runtime")
    st.write("SQLite: connected")
    ollama_ok = available()
    st.write("Local AI: " + ("Ollama connected" if ollama_ok else "Ollama not connected · basic parser mode"))
    model = st.text_input("Local model", "qwen2.5:3b")
    es = entities()
    if es:
        labels = {f"{e['name']} · {e['kind']} (#{e['id']})": e["id"] for e in es}
        selected = st.selectbox("Selected entity", list(labels))
        eid = labels[selected]
        entity_name = next(e["name"] for e in es if e["id"] == eid)
    else:
        eid, entity_name = None, ""
        st.info("Create an entity first.")
    st.caption("Local AI is optional. Without Ollama, only the supported basic statement patterns are extracted.")

t1,t2,t3,t4,t5 = st.tabs(["Conversation","MemoryMesh","TrustChain","Clarifications","Audit"])

with t1:
    st.subheader("Talk to your memory")
    st.write("Ask questions or state new information in ordinary language. The system saves clear facts and flags conflicting ones.")
    if eid:
        if "chat_messages" not in st.session_state:
            st.session_state.chat_messages = []
        for msg in st.session_state.chat_messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
        prompt = st.chat_input(f"Ask about {entity_name}, or tell me something new...")
        if prompt:
            st.session_state.chat_messages.append({"role":"user", "content":prompt})
            q = prompt.strip().lower()
            question_like = q.endswith("?") or q.startswith(("who ","what ","when ","where ","how ","show ","list ","tell me ","which "))
            if question_like:
                response = answer(eid, prompt)
                if ollama_ok:
                    try:
                        response = generate("Answer the question only from these database records. Do not invent facts. State uncertainty.\n\n"+response+"\n\nQuestion: "+prompt, model)
                    except Exception:
                        pass
                log("Conversation","QUERY",prompt)
            else:
                saved, flagged, extracted = process_statement(prompt, eid, entity_name, model, ollama_ok)
                parts=[]
                if saved:
                    parts.append("Saved: " + "; ".join(f"{a} = {v} (Memory #{i})" for i,a,v in saved) + ".")
                if flagged:
                    parts.append("Potential conflict detected: " + "; ".join(f"{a} = {v} (Memory #{i})" for i,a,v in flagged) + ". I preserved the existing active information and sent this for clarification.")
                if not saved and not flagged:
                    parts.append("I couldn't confidently extract a supported fact from that message. Try a clear statement such as ‘Aarav Mehta is a Data Scientist’ or connect Ollama for broader language understanding. No memory was changed.")
                response=" ".join(parts)
                log("Conversation","INGEST",prompt)
            st.session_state.chat_messages.append({"role":"assistant", "content":response})
            st.rerun()
        st.divider()
        st.markdown("**Add information from a text document**")
        uploaded = st.file_uploader("Upload a .txt or .md file", type=["txt","md"], key="conversation_doc")
        if uploaded is not None and st.button("Extract and review document facts"):
            doc_text = uploaded.getvalue().decode("utf-8", errors="replace")
            saved, flagged, extracted = process_statement(doc_text, eid, entity_name, model, ollama_ok)
            # Link the source document to each extracted/flagged claim for TrustChain review.
            linked_claims = saved + flagged
            if linked_claims:
                for memory_id, attribute, value in linked_claims:
                    add_evidence(eid, f"{uploaded.name} — {attribute}: {value}", doc_text,
                                 uploaded.name, now()[:10], memory_id)
            else:
                add_evidence(eid, uploaded.name, doc_text, uploaded.name, now()[:10], None)
            st.write(f"Document processed. Saved {len(saved)} fact(s); flagged {len(flagged)} possible conflict(s); ignored {len(extracted.get('duplicates', []))} duplicate(s).")
            if extracted.get("ai_error"):
                st.warning(f"Qwen extraction could not be completed; the built-in safe parser was used instead. Details: {extracted['ai_error']}")
            if saved:
                st.success("Extracted facts saved: " + "; ".join(f"{a} = {v}" for _, a, v in saved))
            if flagged:
                st.warning("Potential conflicts sent to Clarifications: " + "; ".join(f"{a} = {v}" for _, a, v in flagged))
            if extracted.get("duplicates"):
                st.info("Already stored; duplicate facts were not added again: " + "; ".join(f"{a} = {v}" for _, a, v in extracted["duplicates"]))
            if not saved and not flagged and not extracted.get("duplicates"):
                st.info("No supported facts were extracted. No memory was changed.")
    else:
        st.info("Create an entity in MemoryMesh first.")

with t2:
    st.subheader("MemoryMesh — entity graph and temporal records")
    with st.expander("Create entity",expanded=False):
        with st.form("create_entity"):
            name=st.text_input("Name")
            kind=st.selectbox("Type",["Person","Property","Company","Student","Employee","Organisation","Product","Other"])
            desc=st.text_area("Description")
            submit=st.form_submit_button("Create")
        if submit:
            if name.strip():
                create_entity(name,kind,desc)
                st.success("Created. Refresh the page to select it.")
                st.rerun()
            else: st.error("Name is required.")
    if eid:
        other={f"{e['name']} (#{e['id']})":e["id"] for e in entities() if e["id"]!=eid}
        if other:
            with st.expander("Create relationship (manual/advanced)"):
                with st.form("relationship"):
                    target=st.selectbox("Related entity",list(other))
                    rel=st.text_input("Relationship", "RELATED_TO")
                    vfrom=st.text_input("Valid from", "2026-01-01")
                    rsource=st.text_input("Source", "User supplied")
                    submit=st.form_submit_button("Save relationship")
                if submit:
                    add_relationship(eid,rel,other[target],vfrom,rsource)
                    st.success("Relationship saved.")
        st.markdown("**Relationships**")
        rr=relationships(eid)
        if rr: st.dataframe([dict(x) for x in rr],use_container_width=True)
        else: st.info("No relationships yet.")
        st.markdown("**Memory records**")
        mm=memories(eid)
        if mm: st.dataframe([dict(x) for x in mm],use_container_width=True)
        else: st.info("No memories yet.")

with t3:
    st.subheader("TrustChain — evidence records")
    if eid:
        with st.form("evidence"):
            title=st.text_input("Evidence title")
            body=st.text_area("Evidence text / relevant passage",height=120)
            source=st.text_input("Source or document identifier")
            sdate=st.text_input("Document date (optional)")
            mem_options=memories(eid)
            mem_labels={"Not linked to a specific memory": None}
            mem_labels.update({f"Memory #{m['id']}: {m['attribute']} = {m['value']}":m["id"] for m in mem_options})
            linked_label=st.selectbox("Link evidence to a memory claim (optional)",list(mem_labels))
            submit=st.form_submit_button("Save evidence")
        if submit:
            if title.strip() and body.strip():
                add_evidence(eid,title,body,source,sdate,mem_labels[linked_label])
                st.success("Evidence saved. Source has not been authenticated.")
            else: st.error("Title and evidence text are required.")
        for ev in evidence(eid):
            with st.expander(f"Evidence #{ev['id']}: {ev['title']} · {ev['result']}"):
                st.write(ev["body"])
                st.caption(f"Source: {ev['source'] or 'Not supplied'} · Date: {ev['source_date'] or 'Not supplied'}")
                if st.button("Review record",key=f"review{ev['id']}"):
                    result,reason=review(ev["id"])
                    st.info(f"{result}: {reason}")
                    st.rerun()
                if ev["reason"]: st.write(ev["reason"])
        st.warning("Evidence review is advisory. This prototype does not authenticate documents or establish legal truth.")

with t4:
    st.subheader("Clarification Manager")
    if eid:
        qs=questions(eid)
        if not qs: st.success("No open clarification requests.")
        for item in qs:
            with st.expander(f"Clarification #{item['id']} · Memory #{item['memory_id']}"):
                st.write(item["question"])
                response=st.text_area("User response",key=f"response{item['id']}")
                if st.button("Record response",key=f"record{item['id']}"):
                    if response.strip():
                        respond(item["id"],response)
                        st.success("Response recorded. Choose a resolution action below.")
                        st.rerun()
                    else: st.error("Please enter a response.")
                if item["response"]: st.write("Recorded:",item["response"])
                c1,c2=st.columns(2)
                if c1.button("Accept new as current",key=f"accept{item['id']}"):
                    resolve(item["memory_id"],"accept_new",item["response"] or "User approved")
                    st.success("New record active; previous record preserved as historical.")
                    st.rerun()
                if c2.button("Preserve new as historical",key=f"preserve{item['id']}"):
                    resolve(item["memory_id"],"preserve_historical",item["response"] or "User says historical")
                    st.success("New record preserved as historical.")
                    st.rerun()
        st.caption("A user/reviewer chooses the resolution. A conflict alone is not proof that either statement is false.")

with t5:
    st.subheader("Audit trail")
    rows=audit_rows()
    if rows: st.dataframe([dict(x) for x in rows],use_container_width=True)
    else: st.info("No audit events yet.")

st.divider()
st.caption("MVP: conversational fact capture, structured temporal memory, evidence records and clarification workflow. Seeded records are fictional. Without Ollama, extraction is limited to basic supported sentence patterns.")
