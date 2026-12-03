import os
import secrets
import sqlite3
from contextlib import closing
from flask import Flask, request
from werkzeug.security import generate_password_hash

app = Flask(__name__)
DB = os.getenv("DB_PATH", "/data/users.db")
backend = os.getenv("DB_BACKEND", "sqlite")
fields = ("id", "name", "email")


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


table = None
if backend == "dynamodb":
    import boto3
    from botocore.exceptions import ClientError
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
elif backend == "sqlite":
    with closing(db()) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, password TEXT NOT NULL)""")
else:
    raise ValueError("DB_BACKEND")


def public(row):
    return {k: int(row[k]) if k == "id" else row[k] for k in fields}


def find(uid):
    if table:
        return table.get_item(Key={"id": str(uid)}, ConsistentRead=True).get("Item")
    with closing(db()) as c:
        return c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


@app.get("/health")
def health():
    return {"estado": "ok", "servicio": "users-api", "db": backend}


@app.get("/users")
def list_users():
    if table:
        result, args = [], {"ConsistentRead": True}
        while True:
            page = table.scan(**args)
            result.extend(public(x) for x in page["Items"] if "name" in x)
            if "LastEvaluatedKey" not in page:
                return result
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    with closing(db()) as c:
        return [public(r) for r in c.execute("SELECT id,name,email FROM users")]


@app.route("/users", methods=["POST"])
@app.route("/users/<int:uid>", methods=["GET", "PUT", "DELETE"])
def user(uid=None):
    old = find(uid) if uid is not None else None
    if uid is not None and not old:
        return {"error": "usuario no encontrado"}, 404
    if request.method == "GET":
        return public(old)
    delete = request.method == "DELETE"
    data = request.get_json(silent=True)
    row = dict(old or {})
    if not delete:
        if not isinstance(data, dict):
            return {"error": "JSON inválido"}, 400
        row.update({k: data[k] for k in ("name", "email", "password") if k in data})
        if not all(isinstance(row.get(k), str) and row[k].strip()
                   for k in ("name", "email", "password")):
            return {"error": "se requieren name, email y password"}, 400
        row["email"] = row["email"].strip().lower()
        if "password" in data:
            row["password"] = generate_password_hash(data["password"])
    if table:
        row["id"] = str(uid if old else secrets.randbelow(2**52) + 1)
        # La reserva de correo y el usuario cambian en una única transacción.
        def op(action, **kw):
            return {action: dict(TableName=table.name, **kw)}
        ops = []
        if old and (delete or old["email"] != row["email"]):
            ops.append(op("Delete", Key={"id": "email#" + old["email"]}))
        if not delete and (not old or old["email"] != row["email"]):
            ops.append(op("Put", Item={"id": "email#" + row["email"]},
                          ConditionExpression="attribute_not_exists(id)"))
        condition = {"ConditionExpression": "attribute_not_exists(id)"}
        if old:
            condition = {"ConditionExpression": "email = :prev",
                         "ExpressionAttributeValues": {":prev": old["email"]}}
        ops.append(op("Delete", Key={"id": str(uid)}, **condition) if delete
                   else op("Put", Item=row, **condition))
        try:
            table.meta.client.transact_write_items(TransactItems=ops)
        except ClientError as e:
            if e.response["Error"]["Code"] == "TransactionCanceledException":
                return {"error": "correo duplicado o cambio simultáneo"}, 409
            raise
    else:
        try:
            with closing(db()) as c, c:
                if delete:
                    c.execute("DELETE FROM users WHERE id=?", (uid,))
                elif old:
                    c.execute("UPDATE users SET name=:name,email=:email,password=:password WHERE id=:id", row)
                else:
                    row["id"] = c.execute("INSERT INTO users(name,email,password) VALUES(:name,:email,:password)", row).lastrowid
        except sqlite3.IntegrityError:
            return {"error": "correo duplicado"}, 409
    if delete:
        return {"eliminado": uid}
    return public(row), 200 if old else 201


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
