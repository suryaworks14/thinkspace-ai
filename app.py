import json
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import timedelta

import requests
from flask import Flask, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_wtf.csrf import CSRFProtect, generate_csrf
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    elif DATABASE_URL.startswith("postgresql+psycopg://"):
        DATABASE_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
elif os.environ.get("RENDER"):
    raise RuntimeError("Set DATABASE_URL to a persistent PostgreSQL database before deploying.")
else:
    DATABASE_URL = os.path.join(BASE_DIR, "thinkspaceai.db")
USE_POSTGRES = DATABASE_URL.startswith("postgresql://")
if USE_POSTGRES:
    import psycopg

    DATABASE_ERRORS = (sqlite3.Error, psycopg.Error)
    UNIQUE_ERRORS = (sqlite3.IntegrityError, psycopg.errors.UniqueViolation)
else:
    DATABASE_ERRORS = (sqlite3.Error,)
    UNIQUE_ERRORS = (sqlite3.IntegrityError,)

app = Flask(__name__, template_folder=BASE_DIR)
secret_key = os.environ.get("SECRET_KEY")
if os.environ.get("RENDER") and not secret_key:
    raise RuntimeError("Set SECRET_KEY before deploying.")
app.config.update(
    SECRET_KEY=secret_key or secrets.token_urlsafe(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
    SESSION_PROTECTION="strong",
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    MAX_CONTENT_LENGTH=4 * 1024 * 1024,
)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
AI_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-20b"
AI_TIMEOUT = (5, 45)


class AIConfigurationError(Exception):
    pass


class User(UserMixin):
    def __init__(self, user_id, email, password_hash):
        self.id = user_id
        self.email = email
        self.password_hash = password_hash


def open_database():
    if USE_POSTGRES:
        return psycopg.connect(DATABASE_URL)
    connection = sqlite3.connect(DATABASE_URL)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def database():
    connection = open_database()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def execute(connection, statement, parameters=()):
    if USE_POSTGRES:
        statement = statement.replace("?", "%s")
    return connection.execute(statement, parameters)


def initialize_database():
    id_type = "BIGSERIAL" if USE_POSTGRES else "INTEGER"
    user_id_type = "BIGINT" if USE_POSTGRES else "INTEGER"
    with database() as connection:
        execute(connection, f"""
            CREATE TABLE IF NOT EXISTS users (
                id {id_type} PRIMARY KEY,
                email VARCHAR(254) NOT NULL UNIQUE,
                password_hash VARCHAR(256) NOT NULL
            )
        """)
        execute(connection, f"""
            CREATE TABLE IF NOT EXISTS user_data (
                user_id {user_id_type} PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                payload TEXT NOT NULL
            )
        """)


@login_manager.user_loader
def load_user(user_id):
    try:
        with database() as connection:
            row = execute(
                connection,
                "SELECT id, email, password_hash FROM users WHERE id = ?",
                (int(user_id),),
            ).fetchone()
        return User(row[0], row[1], row[2]) if row else None
    except (TypeError, ValueError):
        return None


@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify({"error": "Please sign in to continue."}), 401
    return redirect(url_for("home"))


@app.after_request
def prevent_private_page_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


initialize_database()


@app.get("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("app_home"))
    return render_template("login.html", mode="signup" if request.args.get("mode") == "signup" else "login")


@app.get("/app")
@login_required
def app_home():
    return render_template("index.html", csrf_token_value=generate_csrf(), user_email=current_user.email)


@app.get("/login")
def login_page():
    return redirect(url_for("home"))


@app.post("/login")
def login():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    with database() as connection:
        row = execute(
            connection,
            "SELECT id, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    if not row or not check_password_hash(row[2], password):
        flash("Email or password is incorrect.", "error")
        return redirect(url_for("home"))
    session.clear()
    login_user(User(row[0], row[1], row[2]))
    return redirect(url_for("app_home"))


@app.get("/signup")
def signup_page():
    return redirect(url_for("home", mode="signup"))


@app.post("/signup")
def signup():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirmation = request.form.get("confirm_password", "")
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        flash("Enter a valid email address.", "error")
        return redirect(url_for("home", mode="signup"))
    if len(password) < 10 or len(password) > 128:
        flash("Use a password between 10 and 128 characters.", "error")
        return redirect(url_for("home", mode="signup"))
    if password != confirmation:
        flash("The passwords do not match.", "error")
        return redirect(url_for("home", mode="signup"))
    try:
        with database() as connection:
            row = execute(
                connection,
                "INSERT INTO users (email, password_hash) VALUES (?, ?) RETURNING id",
                (email, generate_password_hash(password)),
            ).fetchone()
    except UNIQUE_ERRORS:
        flash("An account with that email already exists. Sign in instead.", "error")
        return redirect(url_for("home"))
    session.clear()
    login_user(User(row[0], email, ""))
    return redirect(url_for("app_home"))


@app.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))


@app.get("/api/data")
@login_required
def get_user_data():
    with database() as connection:
        row = execute(
            connection,
            "SELECT payload FROM user_data WHERE user_id = ?",
            (current_user.id,),
        ).fetchone()
    return jsonify({"data": json.loads(row[0]) if row else None})


@app.put("/api/data")
@login_required
def save_user_data():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid study data."}), 400
    library = payload.get("library")
    quiz_history = payload.get("quizHistory")
    activity = payload.get("activity")
    if not isinstance(library, list) or not isinstance(quiz_history, list) or not isinstance(activity, list):
        return jsonify({"error": "Invalid study data."}), 400
    for study in library:
        if not isinstance(study, dict) or not all(
            isinstance(study.get(field), str) for field in ("id", "title", "notes", "summary")
        ) or len(study["notes"]) > 12000:
            return jsonify({"error": "Invalid study set in saved data."}), 400
    if len(current_app.json.dumps(payload).encode("utf-8")) > 2 * 1024 * 1024:
        return jsonify({"error": "Your saved study data is too large."}), 413
    try:
        with database() as connection:
            execute(
                connection,
                """INSERT INTO user_data (user_id, payload) VALUES (?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET payload = excluded.payload""",
                (current_user.id, json.dumps(payload, allow_nan=False)),
            )
    except DATABASE_ERRORS:
        current_app.logger.exception("Could not save study data for user %s.", current_user.id)
        return jsonify({"error": "Could not save your study data. Please try again."}), 500
    return jsonify({"saved": True})


@app.get("/api/status")
def status():
    return jsonify({
        "configured": bool(os.environ.get("GROQ_API_KEY", "").strip()),
        "model": MODEL,
        "api_key_required": True,
    })


@app.post("/api/generate")
@login_required
def generate():
    data = request.get_json(silent=True) or {}
    notes = data.get("notes", "")
    if not isinstance(notes, str) or not notes.strip():
        return jsonify({"error": "Please paste or upload your lecture notes."}), 400
    if len(notes) > 12000:
        return jsonify({"error": "Please keep notes under 12,000 characters."}), 400

    messages = [
        {
            "role": "system",
            "content": (
                "You are ThinkSpaceAI, a careful study assistant. Return only valid JSON with "
                "summary (under 150 words), key_terms (5 objects with term and definition), "
                "flashcards (exactly 10 objects with question and answer), and "
                "prompt_comparison (short strings for zero_shot, few_shot, chain_of_thought). "
                "Do not include markdown or extra text. Base the study materials only on the notes."
            ),
        },
        {"role": "user", "content": f"Create the requested study materials from these notes:\n\n{notes.strip()}"},
    ]
    try:
        content = _complete(messages, max_tokens=1400, json_mode=True)
        output = json.loads(content)
        summary = output.get("summary")
        key_terms = output.get("key_terms")
        flashcards = output.get("flashcards")
        if not isinstance(summary, str) or len(summary.split()) > 150:
            raise ValueError("The AI returned an invalid summary.")
        if not isinstance(key_terms, list) or not isinstance(flashcards, list) or len(flashcards) != 10:
            raise ValueError("The AI did not return the expected study materials.")
        if not all(isinstance(item, dict) and isinstance(item.get("term"), str) and isinstance(item.get("definition"), str) for item in key_terms):
            raise ValueError("The AI returned invalid key terms.")
        if not all(isinstance(item, dict) and isinstance(item.get("question"), str) and isinstance(item.get("answer"), str) for item in flashcards):
            raise ValueError("The AI returned invalid flashcards.")
        if not isinstance(output.get("prompt_comparison"), dict):
            raise ValueError("The AI did not return the prompt comparison.")
        return jsonify(output)
    except AIConfigurationError as error:
        return jsonify({"error": str(error)}), 503
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "Cannot reach Groq. Please try again."}), 503
    except requests.exceptions.Timeout:
        return jsonify({"error": "The Groq request took too long. Please try again."}), 504
    except (requests.RequestException, ValueError, TypeError, KeyError) as error:
        return jsonify({"error": f"Could not generate study materials: {error}"}), 502


@app.post("/api/quiz")
@login_required
def generate_quiz():
    data = request.get_json(silent=True) or {}
    notes = data.get("notes", "")
    if not isinstance(notes, str) or not notes.strip():
        return jsonify({"error": "Add or upload your notes before generating a quiz."}), 400
    if len(notes) > 12000:
        return jsonify({"error": "Please keep notes under 12,000 characters."}), 400

    messages = [
        {
            "role": "system",
            "content": (
                "You are ThinkSpaceAI, a careful quiz writer. Return only valid JSON with one key, "
                "questions. It must contain exactly 10 multiple-choice questions. Each question "
                "must have question (string), options (exactly four distinct strings), answer "
                "(zero-based integer index from 0 to 3), and explanation (short string). "
                "Use only facts from the supplied notes. Make incorrect options plausible."
            ),
        },
        {"role": "user", "content": f"Create a 10-question multiple-choice quiz from these notes:\n\n{notes.strip()}"},
    ]
    try:
        output = json.loads(_complete(messages, max_tokens=1700, json_mode=True))
        questions = output.get("questions")
        if not isinstance(questions, list) or len(questions) != 10:
            raise ValueError("The AI did not return exactly 10 quiz questions.")
        for question in questions:
            if not isinstance(question, dict):
                raise ValueError("The AI returned an invalid quiz question.")
            if not isinstance(question.get("question"), str) or not question["question"].strip():
                raise ValueError("A quiz question is missing its question text.")
            options = question.get("options")
            if not isinstance(options, list) or len(options) != 4 or not all(isinstance(item, str) and item.strip() for item in options):
                raise ValueError("Each quiz question must have four answer options.")
            answer = question.get("answer")
            if isinstance(answer, bool) or not isinstance(answer, int) or answer not in range(4):
                raise ValueError("Each quiz question must have one valid correct answer.")
            if not isinstance(question.get("explanation"), str):
                raise ValueError("Each quiz question must include an explanation.")
        return jsonify({"questions": questions})
    except AIConfigurationError as error:
        return jsonify({"error": str(error)}), 503
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "Cannot reach Groq. Please try again."}), 503
    except requests.exceptions.Timeout:
        return jsonify({"error": "The Groq quiz request took too long. Please try again."}), 504
    except (requests.RequestException, ValueError, TypeError, KeyError) as error:
        return jsonify({"error": f"Could not generate a quiz: {error}"}), 502


@app.post("/api/chat")
@login_required
def chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    notes = data.get("notes", "")
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Please enter a question."}), 400
    if not isinstance(notes, str):
        return jsonify({"error": "Invalid notes."}), 400

    messages = [
        {
            "role": "system",
            "content": (
                "You are ThinkSpaceAI, a friendly study tutor. Answer clearly and briefly using "
                "the student's notes when relevant. If the notes do not contain the answer, say so.\n\n"
                f"STUDENT NOTES:\n{notes[:6000] or 'No notes have been added yet.'}"
            ),
        },
        {"role": "user", "content": message.strip()},
    ]
    try:
        return jsonify({"reply": _complete(messages, max_tokens=350)})
    except AIConfigurationError as error:
        return jsonify({"error": str(error)}), 503
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "Cannot reach Groq. Please try again."}), 503
    except requests.exceptions.Timeout:
        return jsonify({"error": "The Groq tutor request took too long. Please try again."}), 504
    except (requests.RequestException, ValueError, TypeError, KeyError) as error:
        return jsonify({"error": f"Could not get an AI response: {error}"}), 502


def _complete(messages, max_tokens, json_mode=False):
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise AIConfigurationError("Groq is not configured. Add GROQ_API_KEY to the server environment.")

    payload = {
        "model": MODEL,
        "messages": messages,
        "max_completion_tokens": max_tokens,
        "reasoning_effort": "low",
        "reasoning_format": "hidden",
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    response = requests.post(
        AI_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json=payload,
        timeout=AI_TIMEOUT,
    )
    if response.status_code in (401, 403):
        raise ValueError("Groq rejected the API key. Check GROQ_API_KEY in Render.")
    if response.status_code == 429:
        raise ValueError("Groq's rate limit was reached. Please try again later.")
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Groq returned an empty response.")
    return content.strip()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
