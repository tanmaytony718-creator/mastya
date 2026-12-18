import os, math, sqlite3, uuid
from flask import Flask, g, jsonify, request, render_template
import ml

app = Flask(__name__)
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "nereus.db")
UP = os.path.join(BASE, "static", "uploads")
GEOFENCE_M = 75      # photos must be taken within this distance of the segment
PASS_REMOVAL = 0.60  # minimum visible-waste reduction for "satisfactory"
WORKER_ID = 1        # demo: replace with real authentication

SCHEMA = """
CREATE TABLE IF NOT EXISTS workers(id INTEGER PRIMARY KEY, name TEXT, locality TEXT);
CREATE TABLE IF NOT EXISTS segments(id INTEGER PRIMARY KEY, name TEXT, locality TEXT,
  lat REAL, lng REAL, status TEXT DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, segment_id INTEGER, worker_id INTEGER,
  before_img TEXT, after_img TEXT, before_lat REAL, before_lng REAL, after_lat REAL, after_lng REAL,
  before_cov REAL, after_cov REAL, removal REAL, engine TEXT, verdict TEXT, flags TEXT, note TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""
SEED = [("Main drain, 12th Main Junction", 12.9784, 77.6408), ("Culvert near Metro pillar 94", 12.9791, 77.6433),
        ("CMH Road storm drain", 12.9762, 77.6385), ("Double Road inlet chamber", 12.9803, 77.6391),
        ("Defence Colony nala crossing", 12.9771, 77.6452), ("100 Feet Road side drain", 12.9815, 77.6419)]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d: d.close()

def init():
    os.makedirs(UP, exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript(SCHEMA)
    if not c.execute("SELECT 1 FROM workers").fetchone():
        c.execute("INSERT INTO workers(name, locality) VALUES('Ravi Kumar', 'Indiranagar, Bengaluru')")
        c.executemany("INSERT INTO segments(name, locality, lat, lng) VALUES(?, 'Indiranagar, Bengaluru', ?, ?)", SEED)
    c.commit(); c.close()

def metres(a, b, c, d):
    r = math.pi / 180
    return 6371000 * math.hypot((c - a) * r, (d - b) * r * math.cos(a * r))

@app.errorhandler(400)
def bad(e):
    return jsonify(error=e.description), 400

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/api/me")
def me():
    w = db().execute("SELECT * FROM workers WHERE id=?", (WORKER_ID,)).fetchone()
    return jsonify(dict(w))

@app.get("/api/segments")
def segments():
    rows = db().execute("""SELECT s.* FROM segments s JOIN workers w ON w.locality = s.locality
                           WHERE w.id=? ORDER BY s.id""", (WORKER_ID,)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.get("/api/history")
def history():
    rows = db().execute("""SELECT j.*, s.name AS segment FROM jobs j JOIN segments s ON s.id = j.segment_id
                           WHERE j.worker_id=? ORDER BY j.id DESC LIMIT 50""", (WORKER_ID,)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/api/segments/<int:sid>/submit")
def submit(sid):
    seg = db().execute("""SELECT s.* FROM segments s JOIN workers w ON w.locality = s.locality
                          WHERE s.id=? AND w.id=?""", (sid, WORKER_ID)).fetchone()
    if not seg:
        return jsonify(error="This segment is not assigned to you."), 404
    try:
        n = {k: float(request.form[k]) for k in ("before_lat", "before_lng", "after_lat", "after_lng")}
    except (KeyError, ValueError):
        return jsonify(error="Both photos need a location. Allow location access and retake them."), 400
    if "before" not in request.files or "after" not in request.files:
        return jsonify(error="Add both a before and an after photo."), 400
    os.makedirs(UP, exist_ok=True)
    paths = {}
    for k in ("before", "after"):
        name = f"{uuid.uuid4().hex}.jpg"
        request.files[k].save(os.path.join(UP, name))
        paths[k] = name
    try:
        b_cov, b_n, engine = ml.coverage(os.path.join(UP, paths["before"]))
        a_cov, a_n, _ = ml.coverage(os.path.join(UP, paths["after"]))
        same = ml.same_scene(os.path.join(UP, paths["before"]), os.path.join(UP, paths["after"]))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    removal = max(0.0, min(1.0, (b_cov - a_cov) / b_cov)) if b_cov > 0.01 else 0.0
    flags = []
    for k in ("before", "after"):
        if metres(seg["lat"], seg["lng"], n[f"{k}_lat"], n[f"{k}_lng"]) > GEOFENCE_M:
            flags.append(f"{k}_outside_segment")
    if not same: flags.append("scene_mismatch")
    if b_cov <= 0.01: flags.append("little_waste_before")
    verdict = "satisfactory" if removal >= PASS_REMOVAL and not flags else "needs_review"
    db().execute("""INSERT INTO jobs(segment_id, worker_id, before_img, after_img, before_lat, before_lng, after_lat,
        after_lng, before_cov, after_cov, removal, engine, verdict, flags, note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (sid, WORKER_ID, paths["before"], paths["after"], n["before_lat"], n["before_lng"], n["after_lat"],
         n["after_lng"], b_cov, a_cov, removal, engine, verdict, ",".join(flags), request.form.get("note", "")[:500]))
    db().execute("UPDATE segments SET status=? WHERE id=?", ("cleaned" if verdict == "satisfactory" else "review", sid))
    db().commit()
    return jsonify(verdict=verdict, removal=removal, before_cov=b_cov, after_cov=a_cov,
                   items_before=b_n, items_after=a_n, engine=engine, flags=flags)

if __name__ == "__main__":
    init()
    app.run(host="0.0.0.0", port=5000, debug=True)
