from flask import Flask, request, jsonify, session, send_from_directory
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import sqlite3
import os

load_dotenv()
import datetime
import random
import urllib.request
import urllib.error
import json as _json

GROQ_KEYS = [k.strip() for k in os.getenv('GROQ_KEYS', '').split(',') if k.strip()]

def validate_review_with_ai(text, stars):
    """Returns (ok: bool, reason: str)"""
    prompt = f"""You are a review moderator for a nutrition tracking app called Eating Eggcellent.

Review text: "{text}"
Star rating: {stars}/5

Decide if this is a genuine, useful review. Reject if it is:
- Random characters or gibberish (e.g. "hjdagfbyejg")
- Only emojis with no real words
- Completely unrelated to a nutrition/food app
- Clearly spam or trolling

Reply with ONLY a JSON object, no markdown:
{{"ok": true/false, "reason": "short reason if rejected, empty string if ok"}}"""

    try:
        key = random.choice(GROQ_KEYS)
        payload = _json.dumps({
            "model": "llama-3.3-70b-versatile",
            "max_tokens": 60,
            "messages": [{"role": "user", "content": prompt}]
        }).encode()
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=payload,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            result = _json.loads(resp.read())
            content = result["choices"][0]["message"]["content"].strip()
            # Strip markdown fences if present
            content = content.replace("```json","").replace("```","").strip()
            parsed = _json.loads(content)
            return parsed.get("ok", True), parsed.get("reason", "")
    except Exception:
        return True, ""  # Fail open — don't block reviews if AI is down

app = Flask(__name__, static_folder=".", static_url_path="")
app.secret_key = "eggcellent-secret-change-in-prod"
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024  # 32MB for vision requests
CORS(app, supports_credentials=True)

DB = "database.db"

# Content moderation
import base64 as _b64
_f = _b64.b64decode(b'bmlnZ2VyLG5pZ2dhLGZhZ2dvdCxyZXRhcmQsY2hpbmssc3BpYyxraWtlLGN1bnQsdHJhbm55LHdldGJhY2ssZ29vayxjcmFja2VyLHdob3JlLHNsdXQsdHdhdCxwYWtpLGR5a2UsYml0Y2gsYmFzdGFyZCx3YW5rZXIsc2hpdGhlYWQsZnVja2hlYWQsZGlja2hlYWQsbW90aGVyZnVja2VyLGNvY2tzdWNrZXI=').decode().split(',')

def contains_slur(text):
    clean = text.lower().replace("-","").replace("_","").replace(" ","")
    return any(w in clean for w in _f)


# ── helpers ───────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def logged_in():
    return "user_id" in session


def calc_streak(user_id, conn):
    rows = conn.execute("""
        SELECT DISTINCT date(timestamp) as day FROM meals
        WHERE user_id=? ORDER BY day DESC
    """, (user_id,)).fetchall()
    days = [r["day"] for r in rows]
    if not days:
        return 0
    streak = 0
    check = datetime.date.today()
    for day in days:
        d = datetime.date.fromisoformat(day)
        if d == check:
            streak += 1
            check -= datetime.timedelta(days=1)
        else:
            break
    return streak


# ── serve frontend ────────────────────────────────────────────────────────────

@app.get("/")
def index():
    return send_from_directory(".", "index.html")

@app.get("/<path:path>")
def static_files(path):
    if os.path.exists(path):
        return send_from_directory(".", path)
    return "Not found", 404


# ── auth ──────────────────────────────────────────────────────────────────────

@app.post("/api/register")
def register():
    data = request.get_json(force=True) or {}
    username = data.get("username", "").strip().lower()
    password = data.get("password", "")
    email    = data.get("email", "").strip().lower()
    dob      = data.get("dob", "")
    gender   = data.get("gender", "")
    height   = data.get("height", 0)
    weight   = data.get("weight", 0)
    country  = data.get("country", "")
    goal     = data.get("goal", "maintain")
    calorie_goal = int(data.get("calorie_goal", 2000))

    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400
    if len(username) > 30:
        return jsonify({"error": "Username too long"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    if contains_slur(username):
        return jsonify({"error": "Username contains inappropriate language"}), 400
    if email and "@" not in email:
        return jsonify({"error": "Invalid email address"}), 400

    conn = get_db()
    if conn.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone():
        return jsonify({"error": "Username already taken"}), 400
    if email and conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        return jsonify({"error": "Email already registered"}), 400

    calorie_goal = max(500, min(99999, calorie_goal))
    conn.execute(
        """INSERT INTO users (username, password_hash, calorie_goal, email, dob, gender, height_cm, weight_kg, country, fitness_goal)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (username, generate_password_hash(password), calorie_goal,
         email or None, dob or None, gender or None,
         float(height) if height else None,
         float(weight) if weight else None,
         country or None, goal)
    )
    conn.commit()
    return jsonify({"message": "Registered successfully"}), 201


@app.post("/api/login")
def login():
    data = request.get_json(force=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "")
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password"}), 401
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return jsonify({"message": "Logged in", "user_id": user["id"], "username": user["username"]})


@app.get("/api/logout")
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


@app.get("/api/me")
def me():
    if not logged_in():
        return jsonify({"user": None})
    conn = get_db()
    row = conn.execute(
        "SELECT id, username, calorie_goal, bio, avatar, protein_goal, carbs_goal, fat_goal FROM users WHERE id=?",
        (session["user_id"],)
    ).fetchone()
    if not row:
        return jsonify({"user": None})
    u = dict(row)
    u["streak"] = calc_streak(session["user_id"], conn)
    return jsonify({"user": u})


# ── profile ───────────────────────────────────────────────────────────────────

@app.get("/api/profile/<username>")
def get_profile(username):
    conn = get_db()
    user = conn.execute(
        "SELECT id, username, calorie_goal, bio, avatar FROM users WHERE LOWER(username)=LOWER(?)",
        (username,)
    ).fetchone()
    if not user:
        return jsonify({"error": "User not found"}), 404
    u = dict(user)
    u["streak"] = calc_streak(u["id"], conn)
    stats = conn.execute("""
        SELECT COUNT(*) as meal_count, COALESCE(SUM(calories),0) as total_cal
        FROM meals WHERE user_id=?
    """, (u["id"],)).fetchone()
    u["meal_count"] = stats["meal_count"]
    u["total_cal"] = stats["total_cal"]
    recent = conn.execute("""
        SELECT name, calories, timestamp FROM meals
        WHERE user_id=? ORDER BY timestamp DESC LIMIT 5
    """, (u["id"],)).fetchall()
    u["recent_meals"] = [dict(r) for r in recent]
    u.pop("id", None)
    return jsonify(u)


@app.post("/api/profile")
def update_profile():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    bio = data.get("bio", "").strip()[:200]
    if contains_slur(bio):
        return jsonify({"error": "Bio contains inappropriate language"}), 400
    conn = get_db()
    if "avatar" in data:
        avatar = data.get("avatar", "")
        conn.execute(
            "UPDATE users SET bio=?, avatar=? WHERE id=?",
            (bio, avatar, session["user_id"])
        )
    else:
        conn.execute(
            "UPDATE users SET bio=? WHERE id=?",
            (bio, session["user_id"])
        )
    conn.commit()
    return jsonify({"message": "Profile updated"})


# ── calorie goal ──────────────────────────────────────────────────────────────

@app.post("/api/goal")
def set_goal():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    goal = max(500, min(99999, int(data.get("calorie_goal", 2000))))
    conn = get_db()
    conn.execute("UPDATE users SET calorie_goal=? WHERE id=?", (goal, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Goal updated", "calorie_goal": goal})


# ── meals ─────────────────────────────────────────────────────────────────────

@app.get("/api/meals")
def get_meals():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    days = request.args.get("days", 7, type=int)
    conn = get_db()
    rows = conn.execute("""
        SELECT id, name, calories, protein, carbs, fat, timestamp
        FROM meals
        WHERE user_id=? AND timestamp >= datetime('now', ? || ' days')
        ORDER BY timestamp DESC
    """, (session["user_id"], f"-{days}")).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/meals")
def add_meal():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Meal name required"}), 400
    conn = get_db()
    conn.execute(
        "INSERT INTO meals (user_id, name, calories, protein, carbs, fat) VALUES (?,?,?,?,?,?)",
        (
            session["user_id"], name,
            max(0, min(99999, int(data.get("calories", 0)))),
            max(0, min(9999, float(data.get("protein", 0)))),
            max(0, min(9999, float(data.get("carbs", 0)))),
            max(0, min(9999, float(data.get("fat", 0)))),
        )
    )
    conn.commit()
    return jsonify({"message": "Meal added"}), 201


@app.delete("/api/meals/<int:meal_id>")
def delete_meal(meal_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("DELETE FROM meals WHERE id=? AND user_id=?", (meal_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Deleted"})


# ── stats ─────────────────────────────────────────────────────────────────────

@app.get("/api/stats")
def get_stats():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    daily = conn.execute("""
        SELECT date(timestamp) as day,
               COALESCE(SUM(calories),0) as calories,
               COALESCE(SUM(protein),0)  as protein,
               COALESCE(SUM(carbs),0)    as carbs,
               COALESCE(SUM(fat),0)      as fat
        FROM meals
        WHERE user_id=? AND timestamp >= datetime('now', '-7 days')
        GROUP BY date(timestamp)
        ORDER BY day ASC
    """, (session["user_id"],)).fetchall()

    today = conn.execute("""
        SELECT COALESCE(SUM(calories),0) as calories,
               COALESCE(SUM(protein),0)  as protein,
               COALESCE(SUM(carbs),0)    as carbs,
               COALESCE(SUM(fat),0)      as fat
        FROM meals
        WHERE user_id=? AND date(timestamp)=date('now')
    """, (session["user_id"],)).fetchone()

    return jsonify({"daily": [dict(r) for r in daily], "today": dict(today)})


# ── meal summary (for AI) ─────────────────────────────────────────────────────

@app.get("/api/meals/summary")
def meal_summary():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    meals = conn.execute("""
        SELECT name, calories, protein, carbs, fat, timestamp
        FROM meals WHERE user_id=? AND date(timestamp)=date('now')
        ORDER BY timestamp ASC
    """, (session["user_id"],)).fetchall()
    user = conn.execute(
        "SELECT calorie_goal FROM users WHERE id=?", (session["user_id"],)
    ).fetchone()
    return jsonify({
        "meals": [dict(m) for m in meals],
        "calorie_goal": user["calorie_goal"] if user else 2000
    })


# ── leaderboard ───────────────────────────────────────────────────────────────

@app.get("/api/leaderboard")
def leaderboard():
    conn = get_db()
    rows = conn.execute("""
        SELECT u.id, u.username, u.avatar,
               COUNT(DISTINCT date(m.timestamp)) as days_logged,
               COUNT(m.id) as meal_count,
               COALESCE(SUM(CASE WHEN date(m.timestamp) >= date('now','-7 days') THEN 1 ELSE 0 END),0) as meals_this_week
        FROM users u
        LEFT JOIN meals m ON m.user_id = u.id
        GROUP BY u.id
        ORDER BY days_logged DESC, meal_count DESC
        LIMIT 20
    """).fetchall()
    result = []
    for r in rows:
        u = dict(r)
        u["streak"] = calc_streak(u["id"], conn)
        uid = u.pop("id")
        result.append(u)
    result.sort(key=lambda x: (-x["streak"], -x["days_logged"]))
    return jsonify(result)


# ── groups ────────────────────────────────────────────────────────────────────

@app.get("/api/groups")
def list_groups():
    conn = get_db()
    rows = conn.execute("""
        SELECT g.id, g.name, g.description, g.created_by, u.username as creator,
               COUNT(gm.user_id) as member_count
        FROM groups g
        JOIN users u ON u.id = g.created_by
        LEFT JOIN group_members gm ON gm.group_id = g.id
        GROUP BY g.id
        ORDER BY member_count DESC
    """).fetchall()
    result = [dict(r) for r in rows]
    if logged_in():
        joined = set(r["group_id"] for r in conn.execute(
            "SELECT group_id FROM group_members WHERE user_id=?", (session["user_id"],)
        ).fetchall())
        for r in result:
            r["joined"] = r["id"] in joined
    return jsonify(result)


@app.post("/api/groups")
def create_group():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    name = data.get("name", "").strip()[:50]
    desc = data.get("description", "").strip()[:200]
    if not name:
        return jsonify({"error": "Group name required"}), 400
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO groups (name, description, created_by) VALUES (?,?,?)",
        (name, desc, session["user_id"])
    )
    group_id = cur.lastrowid
    conn.execute("INSERT OR IGNORE INTO group_members (group_id, user_id) VALUES (?,?)",
                 (group_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Group created", "group_id": group_id}), 201


@app.post("/api/groups/<int:group_id>/join")
def join_group(group_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    if not conn.execute("SELECT id FROM groups WHERE id=?", (group_id,)).fetchone():
        return jsonify({"error": "Group not found"}), 404
    conn.execute("INSERT OR IGNORE INTO group_members (group_id, user_id) VALUES (?,?)",
                 (group_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Joined"})


@app.post("/api/groups/<int:group_id>/leave")
def leave_group(group_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("DELETE FROM group_members WHERE group_id=? AND user_id=?",
                 (group_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Left group"})


@app.get("/api/groups/<int:group_id>/leaderboard")
def group_leaderboard(group_id):
    conn = get_db()
    rows = conn.execute("""
        SELECT u.id, u.username, u.avatar,
               COUNT(DISTINCT date(m.timestamp)) as days_logged,
               COALESCE(SUM(CASE WHEN date(m.timestamp) >= date('now','-7 days') THEN 1 ELSE 0 END),0) as meals_this_week
        FROM group_members gm
        JOIN users u ON u.id = gm.user_id
        LEFT JOIN meals m ON m.user_id = u.id
        WHERE gm.group_id=?
        GROUP BY u.id
        ORDER BY days_logged DESC
    """, (group_id,)).fetchall()
    result = []
    for r in rows:
        u = dict(r)
        u["streak"] = calc_streak(u["id"], conn)
        u.pop("id")
        result.append(u)
    result.sort(key=lambda x: (-x["streak"], -x["days_logged"]))
    return jsonify(result)


# ── friends ───────────────────────────────────────────────────────────────────

@app.get("/api/friends")
def get_friends():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    uid = session["user_id"]
    # Accepted friends
    friends = conn.execute("""
        SELECT u.id, u.username, u.avatar, u.bio
        FROM friends f
        JOIN users u ON u.id = CASE WHEN f.user_id=? THEN f.friend_id ELSE f.user_id END
        WHERE (f.user_id=? OR f.friend_id=?) AND f.status='accepted'
    """, (uid, uid, uid)).fetchall()
    # Incoming pending requests
    incoming = conn.execute("""
        SELECT u.id, u.username, u.avatar, f.id as req_id
        FROM friends f JOIN users u ON u.id = f.user_id
        WHERE f.friend_id=? AND f.status='pending'
    """, (uid,)).fetchall()
    # Outgoing pending requests
    outgoing = conn.execute("""
        SELECT u.id, u.username, f.id as req_id
        FROM friends f JOIN users u ON u.id = f.friend_id
        WHERE f.user_id=? AND f.status='pending'
    """, (uid,)).fetchall()
    return jsonify({
        "friends": [dict(r) for r in friends],
        "incoming": [dict(r) for r in incoming],
        "outgoing": [dict(r) for r in outgoing],
    })


@app.post("/api/friends/request/<username>")
def send_friend_request(username):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    target = conn.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone()
    if not target:
        return jsonify({"error": "User not found"}), 404
    uid = session["user_id"]
    if target["id"] == uid:
        return jsonify({"error": "Cannot friend yourself"}), 400
    # Check not already friends/requested
    existing = conn.execute("""
        SELECT id, status FROM friends
        WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)
    """, (uid, target["id"], target["id"], uid)).fetchone()
    if existing:
        return jsonify({"error": "Request already exists", "status": existing["status"]}), 400
    conn.execute("INSERT INTO friends (user_id, friend_id, status) VALUES (?,?,'pending')",
                 (uid, target["id"]))
    conn.commit()
    return jsonify({"message": "Friend request sent"})


@app.post("/api/friends/accept/<int:req_id>")
def accept_friend(req_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("""
        UPDATE friends SET status='accepted'
        WHERE id=? AND friend_id=? AND status='pending'
    """, (req_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Friend accepted"})


@app.post("/api/friends/decline/<int:req_id>")
def decline_friend(req_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("DELETE FROM friends WHERE id=? AND friend_id=?",
                 (req_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Request declined"})


@app.post("/api/friends/remove/<username>")
def remove_friend(username):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    uid = session["user_id"]
    target = conn.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone()
    if not target:
        return jsonify({"error": "User not found"}), 404
    conn.execute("""
        DELETE FROM friends
        WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)
    """, (uid, target["id"], target["id"], uid))
    conn.commit()
    return jsonify({"message": "Friend removed"})


@app.get("/api/friends/status/<username>")
def friend_status(username):
    if not logged_in():
        return jsonify({"status": "none"})
    conn = get_db()
    uid = session["user_id"]
    target = conn.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone()
    if not target:
        return jsonify({"status": "none"})
    row = conn.execute("""
        SELECT id, status, user_id FROM friends
        WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)
    """, (uid, target["id"], target["id"], uid)).fetchone()
    if not row:
        return jsonify({"status": "none"})
    return jsonify({
        "status": row["status"],
        "req_id": row["id"],
        "i_sent": row["user_id"] == uid
    })


# ── macro goals ───────────────────────────────────────────────────────────────

@app.post("/api/macro-goals")
def set_macro_goals():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    protein_goal = float(data.get("protein_goal", 0))
    carbs_goal   = float(data.get("carbs_goal", 0))
    fat_goal     = float(data.get("fat_goal", 0))
    conn = get_db()
    conn.execute(
        "UPDATE users SET protein_goal=?, carbs_goal=?, fat_goal=? WHERE id=?",
        (protein_goal, carbs_goal, fat_goal, session["user_id"])
    )
    conn.commit()
    return jsonify({"message": "Macro goals updated"})


# ── friend activity feed ──────────────────────────────────────────────────────

@app.get("/api/friends/feed")
def friends_feed():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    uid = session["user_id"]
    rows = conn.execute("""
        SELECT m.id, m.name, m.calories, m.protein, m.carbs, m.fat, m.timestamp,
               u.username, u.avatar
        FROM meals m
        JOIN users u ON u.id = m.user_id
        WHERE m.user_id IN (
            SELECT CASE WHEN f.user_id=? THEN f.friend_id ELSE f.user_id END
            FROM friends f
            WHERE (f.user_id=? OR f.friend_id=?) AND f.status='accepted'
        )
        ORDER BY m.timestamp DESC
        LIMIT 50
    """, (uid, uid, uid)).fetchall()
    return jsonify([dict(r) for r in rows])


# ── challenges ────────────────────────────────────────────────────────────────

@app.get("/api/challenges")
def get_challenges():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    uid = session["user_id"]
    rows = conn.execute("""
        SELECT c.*,
               u1.username as from_username, u1.avatar as from_avatar,
               u2.username as to_username,   u2.avatar as to_avatar
        FROM challenges c
        JOIN users u1 ON u1.id = c.from_user
        JOIN users u2 ON u2.id = c.to_user
        WHERE c.from_user=? OR c.to_user=?
        ORDER BY c.created_at DESC
    """, (uid, uid)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/challenges/send")
def send_challenge():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    username = data.get("username", "").strip()
    ctype    = data.get("type", "streak")
    target   = int(data.get("target", 7))
    days     = int(data.get("days", 7))
    if ctype not in ("streak", "meals_week", "calorie_goal"):
        return jsonify({"error": "Invalid challenge type"}), 400
    conn = get_db()
    uid = session["user_id"]
    other = conn.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone()
    if not other:
        return jsonify({"error": "User not found"}), 404
    if other["id"] == uid:
        return jsonify({"error": "Can't challenge yourself"}), 400
    ends_at = (datetime.datetime.utcnow() + datetime.timedelta(days=days)).isoformat()
    try:
        conn.execute(
            "INSERT INTO challenges (from_user, to_user, type, target, ends_at) VALUES (?,?,?,?,?)",
            (uid, other["id"], ctype, target, ends_at)
        )
        conn.commit()
    except Exception:
        return jsonify({"error": "Challenge already exists or pending"}), 400
    return jsonify({"message": "Challenge sent!"}), 201


@app.post("/api/challenges/<int:challenge_id>/accept")
def accept_challenge(challenge_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("""
        UPDATE challenges SET status='accepted'
        WHERE id=? AND to_user=? AND status='pending'
    """, (challenge_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Challenge accepted!"})


@app.post("/api/challenges/<int:challenge_id>/decline")
def decline_challenge(challenge_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("""
        UPDATE challenges SET status='declined'
        WHERE id=? AND to_user=? AND status='pending'
    """, (challenge_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Challenge declined"})


@app.get("/api/challenges/<int:challenge_id>/progress")
def challenge_progress(challenge_id):
    conn = get_db()
    c = conn.execute("SELECT * FROM challenges WHERE id=?", (challenge_id,)).fetchone()
    if not c:
        return jsonify({"error": "Not found"}), 404
    c = dict(c)

    def get_progress(user_id, ctype, created_at):
        if ctype == "streak":
            return calc_streak(user_id, conn)
        elif ctype == "meals_week":
            row = conn.execute("""
                SELECT COUNT(*) as n FROM meals
                WHERE user_id=? AND timestamp >= ?
            """, (user_id, created_at)).fetchone()
            return row["n"]
        elif ctype == "calorie_goal":
            row = conn.execute("""
                SELECT COUNT(DISTINCT date(m.timestamp)) as n FROM meals m
                JOIN users u ON u.id = m.user_id
                WHERE m.user_id=? AND m.timestamp >= ?
                AND (SELECT COALESCE(SUM(calories),0) FROM meals
                     WHERE user_id=? AND date(timestamp)=date(m.timestamp)) >= u.calorie_goal
            """, (user_id, created_at, user_id)).fetchone()
            return row["n"] if row else 0
        return 0

    c["from_progress"] = get_progress(c["from_user"], c["type"], c["created_at"])
    c["to_progress"]   = get_progress(c["to_user"],   c["type"], c["created_at"])
    return jsonify(c)


# ── review whitelist ──────────────────────────────────────────────────────────

@app.post("/api/reviews/whitelist")
def add_to_whitelist():
    """Only user id=1 (DAMP) can whitelist people."""
    if not logged_in() or session["user_id"] != 1:
        return jsonify({"error": "Not authorised"}), 403
    data = request.get_json(force=True) or {}
    username = data.get("username", "").strip()
    conn = get_db()
    user = conn.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone()
    if not user:
        return jsonify({"error": "User not found"}), 404
    conn.execute("INSERT OR IGNORE INTO review_whitelist (user_id) VALUES (?)", (user["id"],))
    conn.commit()
    return jsonify({"message": f"{username} added to review whitelist"})


# ── AI proxy (routes Groq calls through server to avoid school blocks) ─────────

import random as _random

def _groq_request(payload):
    import urllib.request as _req
    key = _random.choice(GROQ_KEYS)
    data = _json.dumps(payload).encode()
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=data,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return _json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='ignore')
        print(f"Groq HTTP {e.code}: {body}")
        raise Exception(f"Groq {e.code}: {body[:200]}")

@app.post("/api/ai/chat")
def ai_chat():
    data = request.get_json(force=True) or {}
    messages = data.get("messages", [])
    model = data.get("model", "llama-3.3-70b-versatile")
    max_tokens = data.get("max_tokens", 1000)
    try:
        result = _groq_request({"model": model, "max_tokens": max_tokens, "messages": messages})
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": {"message": str(e)}}), 500

@app.post("/api/ai/vision")
def ai_vision():
    data = request.get_json(force=True) or {}
    messages = data.get("messages", [])
    max_tokens = data.get("max_tokens", 1000)
    try:
        result = _groq_request({"model": "meta-llama/llama-4-scout-17b-16e-instruct", "max_tokens": max_tokens, "messages": messages})
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": {"message": str(e)}}), 500


# ── group chat ────────────────────────────────────────────────────────────────

@app.get("/api/groups/<int:group_id>/messages")
def get_group_messages(group_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    # Check user is a member
    if not conn.execute("SELECT 1 FROM group_members WHERE group_id=? AND user_id=?",
                        (group_id, session["user_id"])).fetchone():
        return jsonify({"error": "Not a member"}), 403
    rows = conn.execute("""
        SELECT m.id, m.message, m.created_at, u.username, u.avatar
        FROM group_messages m
        JOIN users u ON u.id = m.user_id
        WHERE m.group_id=?
        ORDER BY m.created_at DESC
        LIMIT 50
    """, (group_id,)).fetchall()
    return jsonify([dict(r) for r in reversed(rows)])


@app.post("/api/groups/<int:group_id>/messages")
def send_group_message(group_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    message = data.get("message", "").strip()[:500]
    if not message:
        return jsonify({"error": "Message required"}), 400
    conn = get_db()
    if not conn.execute("SELECT 1 FROM group_members WHERE group_id=? AND user_id=?",
                        (group_id, session["user_id"])).fetchone():
        return jsonify({"error": "Not a member"}), 403
    conn.execute(
        "INSERT INTO group_messages (group_id, user_id, message) VALUES (?,?,?)",
        (group_id, session["user_id"], message)
    )
    conn.commit()
    return jsonify({"message": "Sent"}), 201


# ── polling endpoints ─────────────────────────────────────────────────────────

@app.get("/api/poll")
def poll():
    """Returns pending notifications for the current user."""
    if not logged_in():
        return jsonify({"challenges": [], "friend_requests": 0})
    conn = get_db()
    uid = session["user_id"]
    pending_challenges = conn.execute("""
        SELECT COUNT(*) as n FROM challenges
        WHERE to_user=? AND status='pending'
    """, (uid,)).fetchone()["n"]
    pending_friends = conn.execute("""
        SELECT COUNT(*) as n FROM friends
        WHERE friend_id=? AND status='pending'
    """, (uid,)).fetchone()["n"]
    return jsonify({
        "pending_challenges": pending_challenges,
        "pending_friends": pending_friends
    })


# ── animated avatar upload ────────────────────────────────────────────────────

AVATAR_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatars")
os.makedirs(AVATAR_FOLDER, exist_ok=True)

ALLOWED_AVATAR_TYPES = {
    'image/gif': '.gif',
    'image/png': '.png',
    'image/jpeg': '.jpg',
    'image/webp': '.webp',
    'video/mp4': '.mp4',
    'video/webm': '.webm',
    'video/x-matroska': '.mkv',
    'video/quicktime': '.mov',
}

@app.get("/avatars/<path:filename>")
def serve_avatar(filename):
    return send_from_directory(AVATAR_FOLDER, filename)

@app.post("/api/avatar")
def upload_avatar():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    if "file" not in request.files:
        return jsonify({"error": "No file"}), 400
    file = request.files["file"]
    mime = file.mimetype
    if mime not in ALLOWED_AVATAR_TYPES:
        return jsonify({"error": "Unsupported file type"}), 400
    # 20MB limit
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    if size > 20 * 1024 * 1024:
        return jsonify({"error": "File too large (max 20MB)"}), 400

    # Read file bytes for moderation
    file_bytes = file.read()
    file.seek(0)

    # AI content moderation — check image content
    # For videos/gifs we skip moderation (can't easily check frames server-side)
    # For images we check via vision model
    if mime.startswith('image/') and mime != 'image/gif':
        try:
            import base64 as _b64mod
            b64 = _b64mod.b64encode(file_bytes).decode()
            mod_prompt = 'Does this image contain nudity, sexual content, graphic violence, or any other inappropriate content that should not be allowed as a profile picture on a school-friendly app? Reply with ONLY "safe" or "unsafe".'
            key = _random.choice(GROQ_KEYS)
            mod_payload = _json.dumps({
                "model": "meta-llama/llama-4-scout-17b-16e-instruct",
                "max_tokens": 10,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": mod_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                ]}]
            }).encode()
            mod_req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=mod_payload,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                }
            )
            with urllib.request.urlopen(mod_req, timeout=15) as resp:
                mod_result = _json.loads(resp.read())
                verdict = mod_result["choices"][0]["message"]["content"].strip().lower()
                if "unsafe" in verdict:
                    return jsonify({"error": "Image rejected: inappropriate content detected"}), 400
        except Exception as e:
            print(f"Moderation check failed: {e}")
            # Fail open for static images if AI is down — still save it

    ext = ALLOWED_AVATAR_TYPES[mime]
    uid = session["user_id"]
    # Delete old avatar file if it exists
    for old_ext in ALLOWED_AVATAR_TYPES.values():
        old_path = os.path.join(AVATAR_FOLDER, f"user_{uid}{old_ext}")
        if os.path.exists(old_path):
            os.remove(old_path)
    filename = f"user_{uid}{ext}"
    with open(os.path.join(AVATAR_FOLDER, filename), 'wb') as f:
        f.write(file_bytes)
    avatar_url = f"/avatars/{filename}"
    conn = get_db()
    conn.execute("UPDATE users SET avatar=? WHERE id=?", (avatar_url, uid))
    conn.commit()
    return jsonify({"url": avatar_url})


# ── run ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True, port=5000, threaded=True)



# ── reviews ───────────────────────────────────────────────────────────────────

@app.get("/api/reviews")
def get_reviews():
    conn = get_db()
    rows = conn.execute("""
        SELECT r.id, u.username, u.avatar, r.stars, r.text, r.created_at
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        ORDER BY r.created_at DESC
        LIMIT 50
    """).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/reviews")
def post_review():
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json(force=True) or {}
    stars = int(data.get("stars", 0))
    text = data.get("text", "").strip()
    if not 1 <= stars <= 5:
        return jsonify({"error": "Stars must be 1-5"}), 400
    if not text or len(text) < 10:
        return jsonify({"error": "Review too short"}), 400
    if len(text) > 300:
        return jsonify({"error": "Review too long (300 chars max)"}), 400
    if contains_slur(text):
        return jsonify({"error": "Review contains inappropriate language"}), 400
    conn = get_db()
    uid = session["user_id"]
    # Check whitelist first (table may not exist yet)
    try:
        whitelisted = conn.execute("SELECT 1 FROM review_whitelist WHERE user_id=?", (uid,)).fetchone()
    except Exception:
        # Table doesn't exist yet — whitelist id 1 and 2 by default
        whitelisted = uid in (1, 2) or None
    if not whitelisted:
        meal_count = conn.execute("SELECT COUNT(*) as n FROM meals WHERE user_id=?", (uid,)).fetchone()["n"]
        streak = calc_streak(uid, conn)
        if meal_count < 50 or streak < 5:
            return jsonify({"error": f"You need 50+ meals logged and a 5+ day streak to leave a review. You have {meal_count} meals and a {streak} day streak."}), 403
    # AI quality check
    ok, reason = validate_review_with_ai(text, stars)
    if not ok:
        return jsonify({"error": f"Review rejected: {reason}"}), 400
    # One review per user
    existing = conn.execute("SELECT id FROM reviews WHERE user_id=?", (uid,)).fetchone()
    if existing:
        conn.execute("UPDATE reviews SET stars=?, text=? WHERE user_id=?", (stars, text, uid))
    else:
        conn.execute("INSERT INTO reviews (user_id, stars, text) VALUES (?,?,?)", (uid, stars, text))
    conn.commit()
    return jsonify({"message": "Review saved"})


@app.delete("/api/reviews/<int:review_id>")
def delete_review(review_id):
    if not logged_in():
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("DELETE FROM reviews WHERE id=? AND user_id=?", (review_id, session["user_id"]))
    conn.commit()
    return jsonify({"message": "Deleted"})