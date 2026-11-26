import os
import sqlite3
from flask import Flask, request

DB = os.getenv("DB_PATH", "/data/users.db")
app = Flask(__name__)


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


with db() as c:
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL)""")

CAMPOS = "id, name, email"  # la password no se devuelve


@app.get("/health")
def health():
    return {"estado": "ok", "servicio": "users-api"}


@app.get("/users")
def list_users():
    with db() as c:
        return [dict(r) for r in c.execute(f"SELECT {CAMPOS} FROM users")]


@app.get("/users/<int:uid>")
def get_user(uid):
    with db() as c:
        r = c.execute(f"SELECT {CAMPOS} FROM users WHERE id=?", (uid,)).fetchone()
    return dict(r) if r else ({"error": "usuario no encontrado"}, 404)


@app.post("/users")
def create_user():
    d = request.get_json(silent=True) or {}
    if not (d.get("name") and d.get("email") and d.get("password")):
        return {"error": "se requieren name, email y password"}, 400
    try:
        with db() as c:
            cur = c.execute("INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                            (d["name"], d["email"], d["password"]))
        return get_user(cur.lastrowid), 201
    except sqlite3.IntegrityError:
        return {"error": "el email ya esta registrado"}, 409


@app.put("/users/<int:uid>")
def update_user(uid):
    d = request.get_json(silent=True) or {}
    with db() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not r:
            return {"error": "usuario no encontrado"}, 404
        u = {**dict(r), **d}
        c.execute("UPDATE users SET name=?, email=?, password=? WHERE id=?",
                  (u["name"], u["email"], u["password"], uid))
    return get_user(uid)


@app.delete("/users/<int:uid>")
def delete_user(uid):
    with db() as c:
        n = c.execute("DELETE FROM users WHERE id=?", (uid,)).rowcount
    return {"mensaje": "usuario eliminado"} if n else ({"error": "usuario no encontrado"}, 404)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
