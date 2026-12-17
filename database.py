# -*- coding: utf-8 -*-
# פונקציות בקובץ (לפי הסדר):
# get_cursor - פותחת חיבור ל-Neon, שומרת שינויים וסוגרת
# init_db - יוצרת את הטבלאות ואת משתמש המנהל
# add_match - שומרת משחק
# get_users_statistics - מחזירה משתמשים עם סטטיסטיקות
# register_user - רושמת משתמש חדש
# login_user - בודקת התחברות
# is_user_admin - בודקת אם המשתמש מנהל
# get_leaderboard - מחזירה טבלת מובילים
# admin_get_all_data - מחזירה את כל הנתונים למנהל
# admin_approve_user - מאשרת משתמש
import os  # מאפשר לקרוא משתני סביבה
from contextlib import contextmanager  # מאפשר ליצור פונקציה שעובדת עם with
import psycopg2  # הספרייה שמדברת עם Neon (PostgreSQL)

DATABASE_URL = os.environ["DATABASE_URL"]  # כתובת הדאטאבייס שהוגדרה ב-Render


@contextmanager  # הופך את הפונקציה לכזו שאפשר להשתמש בה עם with
def get_cursor():  # פותחת חיבור ומחזירה סמן (cursor) להרצת פקודות
    conn = psycopg2.connect(DATABASE_URL)  # מתחבר ל-Neon
    try:  # מוודא שהחיבור ייסגר גם אם תהיה שגיאה
        with conn:  # שומר (commit) בהצלחה, ומבטל (rollback) בשגיאה
            with conn.cursor() as cursor:  # יוצר סמן וסוגר אותו בסוף
                yield cursor  # מעביר את הסמן לקוד שבתוך ה-with
    finally:  # רץ תמיד בסוף
        conn.close()  # סוגר את החיבור


def init_db():  # יוצרת את הטבלאות אם הן לא קיימות
    with get_cursor() as cursor:  # פותח חיבור וסמן
        # SERIAL ממספר את ה-id אוטומטית (במקום AUTOINCREMENT)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                status TEXT DEFAULT 'approved',
                is_admin INTEGER DEFAULT 0
            )
        ''')  # טבלת המשתמשים
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS matches (
                id SERIAL PRIMARY KEY,
                player1 TEXT,
                player2 TEXT,
                winner TEXT,
                board_state TEXT,
                played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')  # טבלת המשחקים
        cursor.execute("ALTER TABLE matches ADD COLUMN IF NOT EXISTS board_state TEXT")  # מוסיף את העמודה רק אם היא חסרה
        cursor.execute("SELECT * FROM users WHERE username = 'admin'")  # מחפש את משתמש המנהל
        if not cursor.fetchone():  # אם הוא לא קיים
            cursor.execute("INSERT INTO users (username, password, status, is_admin) VALUES (%s, %s, 'approved', 1)",
                           ('admin', 'admin77'))  # יוצר אותו (%s במקום ?)


def add_match(p1, p2, winner, board_state):  # שומרת משחק; board_state הוא מחרוזת JSON
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute("INSERT INTO matches (player1, player2, winner, board_state) VALUES (%s, %s, %s, %s)",
                       (p1, p2, winner, board_state))  # מכניס שורת משחק חדשה


def get_users_statistics():  # מחזירה את כל המשתמשים עם כמות משחקים וניצחונות
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute('''
            SELECT u.id, u.username, u.password, u.status, u.is_admin,
                   (SELECT COUNT(*) FROM matches WHERE matches.player1 = u.username OR matches.player2 = u.username) as total_games,
                   (SELECT COUNT(*) FROM matches WHERE matches.winner = u.username) as total_wins
            FROM users u
        ''')  # שולף משתמשים וסופר לכל אחד
        rows = cursor.fetchall()  # לוקח את כל השורות
        users_list = []  # רשימה ריקה לתוצאה
        for r in rows:  # עובר על כל משתמש
            users_list.append({  # מוסיף אותו כמילון
                "id": r[0],  # מזהה
                "username": r[1],  # שם משתמש
                "password": r[2],  # סיסמה
                "status": r[3],  # סטטוס
                "is_admin": r[4],  # האם מנהל
                "total_games": r[5],  # מספר משחקים
                "total_wins": r[6]  # מספר ניצחונות
            })  # סוף המילון
        return users_list  # מחזיר את הרשימה


def register_user(username, password):  # רושמת משתמש חדש
    try:  # ההכנסה נכשלת אם שם המשתמש כבר קיים
        with get_cursor() as cursor:  # פותח חיבור וסמן
            cursor.execute("INSERT INTO users (username, password, status) VALUES (%s, %s, 'pending')",
                           (username, password))  # המשתמש ממתין לאישור מנהל
        return {"status": "success", "message": "registered_pending"}  # מחזיר הצלחה אחרי שהשינוי נשמר
    except psycopg2.IntegrityError:  # שם המשתמש תפוס
        return {"status": "error", "message": "Username already exists"}  # מחזיר שגיאה


def login_user(username, password):  # בודקת שם משתמש וסיסמה
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute("SELECT status, is_admin FROM users WHERE username = %s AND password = %s",
                       (username, password))  # מחפש משתמש תואם
        user = cursor.fetchone()  # השורה שנמצאה, או None
        if not user:  # לא נמצא
            return {"status": "error", "message": "Invalid username or password"}  # פרטים שגויים
        if user[0] != 'approved':  # עדיין לא אושר
            return {"status": "error", "message": "Account is pending admin approval. Meanwhile you can enter as a guest"}  # חוסם כניסה
        return {"status": "success", "user_status": user[0], "is_admin": user[1]}  # התחברות הצליחה


def is_user_admin(username):  # בודקת אם המשתמש מנהל
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute("SELECT is_admin FROM users WHERE username = %s", (username,))  # שולף את is_admin
        row = cursor.fetchone()  # השורה שנמצאה, או None
        return bool(row and row[0] == 1)  # True רק אם קיים ומנהל


def get_leaderboard():  # מחזירה את 10 המנצחים המובילים
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute('''
            SELECT winner, COUNT(*) as wins
            FROM matches
            WHERE winner IS NOT NULL AND winner != 'Draw' AND winner != 'Computer'
            GROUP BY winner ORDER BY wins DESC LIMIT 10
        ''')  # סופר ניצחונות וממיין מהגבוה לנמוך
        return cursor.fetchall()  # מחזיר את התוצאות


def admin_get_all_data():  # מחזירה את כל המשתמשים והמשחקים
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute("SELECT id, username, password, status, is_admin FROM users ORDER BY id")  # משתמשים לפי סדר
        users = cursor.fetchall()  # כל המשתמשים
        # to_char מחזיר את התאריך כטקסט, כמו ב-SQLite, כדי שאפשר יהיה לשלוח אותו ב-JSON
        cursor.execute("""SELECT id, player1, player2, winner, board_state,
                          to_char(played_at, 'YYYY-MM-DD HH24:MI:SS')
                          FROM matches ORDER BY id DESC""")  # המשחקים החדשים למעלה
        matches = cursor.fetchall()  # כל המשחקים
        return {"users": users, "matches": matches}  # מחזיר את שניהם


def admin_approve_user(username):  # מאשרת משתמש
    with get_cursor() as cursor:  # פותח חיבור וסמן
        cursor.execute("UPDATE users SET status = 'approved' WHERE username = %s", (username,))  # משנה את הסטטוס
