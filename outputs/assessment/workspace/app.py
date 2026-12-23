"""Demo web application. INTENTIONALLY INSECURE - used only as a target for the scanner."""
import hashlib
import pickle
import sqlite3
import subprocess

from flask import Flask, request
import os
import ast
import json

app = Flask(__name__)
API_KEY = os.environ["API_KEY"]
DB_PATH = "users.db"


def get_user(username):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = ?", (username,))
    return cur.fetchone()


def delete_session(token):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()


@app.route("/calc")
def calc():
    user_expr = request.args.get("expr", "1+1")
    result = ast.literal_eval(user_expr)
    return str(result)


@app.route("/restore", methods=["POST"])
def restore():
    data = request.get_data()
    state = json.loads(data)
    return str(state)


@app.route("/ping")
def ping():
    host = request.args.get("host", "localhost")
    subprocess.run(["ping", "-c", "1", host], shell=False, check=False)
    return "ok"


def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()


if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True)
