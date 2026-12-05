import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB = Path(__file__).resolve().parents[1] / "data" / "memorymesh.db"

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS entities(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, description TEXT DEFAULT '', created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS relationships(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES entities(id), relation TEXT NOT NULL, target_id INTEGER REFERENCES entities(id), valid_from TEXT DEFAULT '', valid_to TEXT DEFAULT '', source TEXT DEFAULT '', status TEXT DEFAULT 'active', recorded TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, entity_id INTEGER REFERENCES entities(id), attribute TEXT NOT NULL, value TEXT NOT NULL, context TEXT DEFAULT '', valid_from TEXT DEFAULT '', valid_to TEXT DEFAULT '', recorded TEXT NOT NULL, source TEXT DEFAULT '', status TEXT DEFAULT 'active', decision TEXT DEFAULT 'ADD');
        CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY, entity_id INTEGER REFERENCES entities(id), memory_id INTEGER REFERENCES memories(id), title TEXT NOT NULL, body TEXT NOT NULL, source TEXT DEFAULT '', source_date TEXT DEFAULT '', result TEXT DEFAULT 'NOT_REVIEWED', reason TEXT DEFAULT '', created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS clarifications(id INTEGER PRIMARY KEY, entity_id INTEGER REFERENCES entities(id), memory_id INTEGER REFERENCES memories(id), question TEXT NOT NULL, response TEXT DEFAULT '', status TEXT DEFAULT 'OPEN', created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, role TEXT NOT NULL, message TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, module TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL, created TEXT NOT NULL);
        """)

def log(module, action, details):
    with db() as c:
        c.execute("INSERT INTO audit(module,action,details,created) VALUES(?,?,?,?)", (module, action, details, now()))

def seed():
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM entities").fetchone()[0]:
            return
        t = now()
        person = c.execute("INSERT INTO entities(name,kind,description,created) VALUES(?,?,?,?)", ("Aarav Mehta","Person","Fictional demonstration entity",t)).lastrowid
        p1 = c.execute("INSERT INTO entities(name,kind,description,created) VALUES(?,?,?,?)", ("Property 17 Lake Road","Property","Fictional property",t)).lastrowid
        p2 = c.execute("INSERT INTO entities(name,kind,description,created) VALUES(?,?,?,?)", ("Property 8 Hill View","Property","Fictional property",t)).lastrowid
        c.execute("INSERT INTO relationships(source_id,relation,target_id,valid_from,source,recorded) VALUES(?,?,?,?,?,?)", (person,"RECORDED_OWNER_OF",p1,"2020-04-12","Synthetic deed A",t))
        c.execute("INSERT INTO relationships(source_id,relation,target_id,valid_from,source,recorded) VALUES(?,?,?,?,?,?)", (person,"RECORDED_OWNER_OF",p2,"2023-08-03","Synthetic gift deed B",t))
        c.execute("INSERT INTO evidence(entity_id,title,body,source,source_date,created) VALUES(?,?,?,?,?,?)", (person,"Synthetic ownership register","Fictional register lists Aarav Mehta as recorded owner of Property 17 Lake Road and Property 8 Hill View.","Synthetic demo register","2025-01-10",t))
    log("SYSTEM","SEED","Inserted fictional demo person, properties and evidence.")
