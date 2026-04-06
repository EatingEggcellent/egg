import sqlite3
 
DB = "database.db"
conn = sqlite3.connect(DB)
conn.execute("PRAGMA journal_mode=WAL")
 
conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        username      TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        calorie_goal  INTEGER DEFAULT 2000,
        bio           TEXT DEFAULT '',
        avatar        TEXT DEFAULT ''
    );
 
    CREATE TABLE IF NOT EXISTS meals (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id   INTEGER NOT NULL REFERENCES users(id),
        name      TEXT NOT NULL,
        calories  INTEGER DEFAULT 0,
        protein   REAL DEFAULT 0,
        carbs     REAL DEFAULT 0,
        fat       REAL DEFAULT 0,
        timestamp DATETIME DEFAULT (datetime('now'))
    );
 
    CREATE TABLE IF NOT EXISTS groups (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL,
        description TEXT DEFAULT '',
        created_by  INTEGER NOT NULL REFERENCES users(id),
        created_at  DATETIME DEFAULT (datetime('now'))
    );
 
    CREATE TABLE IF NOT EXISTS group_members (
        group_id INTEGER NOT NULL REFERENCES groups(id),
        user_id  INTEGER NOT NULL REFERENCES users(id),
        joined_at DATETIME DEFAULT (datetime('now')),
        PRIMARY KEY (group_id, user_id)
    );
""")
 
# Add new columns to existing databases safely
for col, defval in [("bio", "''"), ("avatar", "''")]:
    try:
        conn.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT DEFAULT {defval}")
        print(f"Added column: {col}")
    except Exception:
        pass  # already exists
 
conn.commit()
conn.close()
print("Database ready.")
 
# Add friends table
conn2 = sqlite3.connect(DB)
conn2.execute("PRAGMA journal_mode=WAL")
conn2.executescript("""
    CREATE TABLE IF NOT EXISTS friends (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INTEGER NOT NULL REFERENCES users(id),
        friend_id  INTEGER NOT NULL REFERENCES users(id),
        status     TEXT DEFAULT 'pending',
        created_at DATETIME DEFAULT (datetime('now')),
        UNIQUE(user_id, friend_id)
    );
""")
conn2.commit()
conn2.close()
print("Friends table ready.")
 
# Reviews table
conn3 = sqlite3.connect(DB)
conn3.execute("PRAGMA journal_mode=WAL")
conn3.executescript("""
    CREATE TABLE IF NOT EXISTS reviews (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INTEGER NOT NULL REFERENCES users(id),
        stars      INTEGER NOT NULL,
        text       TEXT NOT NULL,
        created_at DATETIME DEFAULT (datetime('now')),
        UNIQUE(user_id)
    );
""")
conn3.commit()
conn3.close()
print("Reviews table ready.")

# Macro goal columns
conn4 = sqlite3.connect(DB)
conn4.execute("PRAGMA journal_mode=WAL")
for col, defval in [("protein_goal", "REAL DEFAULT 0"),
                    ("carbs_goal",   "REAL DEFAULT 0"),
                    ("fat_goal",     "REAL DEFAULT 0")]:
    try:
        conn4.execute(f"ALTER TABLE users ADD COLUMN {col} {defval}")
        print(f"Added column: {col}")
    except Exception:
        pass
conn4.commit()
conn4.close()
print("Macro goal columns ready.")

# Challenges table
conn5 = sqlite3.connect(DB)
conn5.execute("PRAGMA journal_mode=WAL")
conn5.executescript("""
    CREATE TABLE IF NOT EXISTS challenges (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        from_user   INTEGER NOT NULL REFERENCES users(id),
        to_user     INTEGER NOT NULL REFERENCES users(id),
        type        TEXT NOT NULL,
        target      INTEGER NOT NULL,
        status      TEXT DEFAULT 'pending',
        winner      INTEGER REFERENCES users(id),
        created_at  DATETIME DEFAULT (datetime('now')),
        ends_at     DATETIME
    );
""")
conn5.commit()
conn5.close()
print("Challenges table ready.")

# Review whitelist table
conn6 = sqlite3.connect(DB)
conn6.execute("PRAGMA journal_mode=WAL")
conn6.executescript("""
    CREATE TABLE IF NOT EXISTS review_whitelist (
        user_id  INTEGER PRIMARY KEY REFERENCES users(id),
        added_at DATETIME DEFAULT (datetime('now'))
    );
""")
# Seed: DAMP (id=1) and eddy slater (id=2)
for uid in [1, 2]:
    try:
        conn6.execute("INSERT OR IGNORE INTO review_whitelist (user_id) VALUES (?)", (uid,))
    except Exception:
        pass
conn6.commit()
conn6.close()
print("Review whitelist ready.")
# Group messages table
conn7 = sqlite3.connect(DB)
conn7.execute("PRAGMA journal_mode=WAL")
conn7.executescript("""
    CREATE TABLE IF NOT EXISTS group_messages (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id   INTEGER NOT NULL REFERENCES groups(id),
        user_id    INTEGER NOT NULL REFERENCES users(id),
        message    TEXT NOT NULL,
        created_at DATETIME DEFAULT (datetime('now'))
    );
""")
conn7.commit()
conn7.close()
print("Group messages table ready.")

# Add new user profile columns
conn_profile = sqlite3.connect(DB)
conn_profile.execute("PRAGMA journal_mode=WAL")
for col, defval in [
    ("email",        "TEXT DEFAULT NULL"),
    ("dob",          "TEXT DEFAULT NULL"),
    ("gender",       "TEXT DEFAULT NULL"),
    ("height_cm",    "REAL DEFAULT NULL"),
    ("weight_kg",    "REAL DEFAULT NULL"),
    ("country",      "TEXT DEFAULT NULL"),
    ("fitness_goal", "TEXT DEFAULT 'maintain'"),
]:
    try:
        conn_profile.execute(f"ALTER TABLE users ADD COLUMN {col} {defval}")
        print(f"Added column: {col}")
    except Exception:
        pass
conn_profile.commit()
conn_profile.close()
print("Profile columns ready.")