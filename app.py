from flask import Flask, render_template, request, redirect, url_for, session, flash
from pymongo import MongoClient
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
import os
import requests

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_NAME = os.getenv("DB_NAME", "student_project")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

try:
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    client.admin.command("ping")
    db = client[DB_NAME]
    users_collection = db["users"]
    mongo_status = "connected"
except Exception:
    db = None
    users_collection = None
    mongo_status = "not-connected"


def ask_groq(question: str, api_key: str) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {"role": "user", "content": question}
        ],
        "temperature": 0.7
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
    except requests.RequestException as exc:
        return f"Groq request failed: {exc}"

    if not response.ok:
        return f"Groq API error: {response.status_code} - {response.text}"

    try:
        data = response.json()
    except ValueError:
        return "Groq API returned an invalid JSON response."

    return data.get("choices", [{}])[0].get("message", {}).get("content", "No answer returned")


@app.route("/")
def index():
    return render_template("index.html", mongo_status=mongo_status)


def normalize_username(value: str) -> str:
    return " ".join(value.strip().lower().split())


def normalize_email(value: str) -> str:
    return value.strip().lower()


@app.route("/register", methods=["POST"])
def register():
    username = normalize_username(request.form.get("username", ""))
    email = normalize_email(request.form.get("email", ""))
    password = request.form.get("password", "").strip()
    groq_api_key = request.form.get("groq_api_key", "").strip() or GROQ_API_KEY

    if not all([username, email, password]):
        flash("Please complete all required registration fields.")
        return redirect(url_for("index"))

    if not groq_api_key:
        flash("Please provide a Groq API key in the form or set GROQ_API_KEY in the .env file.")
        return redirect(url_for("index"))

    if users_collection is None:
        flash("MongoDB is not available. Start MongoDB and update MONGO_URI if needed.")
        return redirect(url_for("index"))

    if users_collection.find_one({"username": username}):
        flash("This username is already registered.")
        return redirect(url_for("index"))

    if users_collection.find_one({"email": email}):
        flash("This email address is already registered.")
        return redirect(url_for("index"))

    hashed_password = generate_password_hash(password)

    users_collection.insert_one({
        "username": username,
        "email": email,
        "password": hashed_password,
        "groq_api_key": groq_api_key,
        "created_at": datetime.now(timezone.utc)
    })

    session["username"] = username
    session["groq_api_key"] = groq_api_key
    flash("Registration successful.")
    return redirect(url_for("chat"))


@app.route("/login", methods=["POST"])
def login():
    login_identifier = normalize_username(request.form.get("login_identifier", ""))
    password = request.form.get("password", "").strip()

    if not login_identifier or not password:
        flash("Please enter your username/email and password.")
        return redirect(url_for("index"))

    if users_collection is None:
        flash("MongoDB is not available. Start MongoDB and update MONGO_URI if needed.")
        return redirect(url_for("index"))

    user = users_collection.find_one({"username": login_identifier})
    if user is None:
        user = users_collection.find_one({"email": login_identifier})

    if user is None or not check_password_hash(user.get("password", ""), password):
        flash("Invalid username/email or password.")
        return redirect(url_for("index"))

    session["username"] = user.get("username")
    session["groq_api_key"] = user.get("groq_api_key") or GROQ_API_KEY
    flash("Login successful.")
    return redirect(url_for("chat"))


@app.route("/chat", methods=["GET", "POST"])
def chat():
    if not session.get("username"):
        return redirect(url_for("index"))

    answer = None
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        api_key = session.get("groq_api_key") or GROQ_API_KEY

        if not question:
            flash("Please enter a question to ask Groq.")
        elif not api_key:
            flash("Your Groq API key is missing from the session and from the .env file.")
        else:
            answer = ask_groq(question, api_key)
            flash("Groq response received.")

    return render_template("chat.html", username=session["username"], answer=answer)


if __name__ == "__main__":
    app.run(debug=True)