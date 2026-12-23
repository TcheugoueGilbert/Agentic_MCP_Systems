"""Demo web application. INTENTIONALLY INSECURE - used only as a target for the scanner."""
import hashlib
import pickle
import sqlite3
import subprocess

from flask import Flask, request

app = Flask(__name__)
API_KEY = "sk_live_51H8exampleKEY0000demo"
DB_PATH = "users.db"


def get_user(username):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = '%s'" % username)
    return cur.fetchone()


def delete_session(token):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(f"DELETE FROM sessions WHERE token = '{token}'")
    conn.commit()


@app.route("/calc")
def calc():
    user_expr = request.args.get("expr", "1+1")
    result = eval(user_expr)
    return str(result)


@app.route("/restore", methods=["POST"])
def restore():
    data = request.get_data()
    state = pickle.loads(data)
    return str(state)


@app.route("/ping")
def ping():
    host = request.args.get("host", "localhost")
    subprocess.run("ping -c 1 " + host, shell=True)
    return "ok"


def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()


if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True)
