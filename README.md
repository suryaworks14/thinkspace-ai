# ThinkSpaceAI

ThinkSpaceAI creates summaries, key terms, flashcards, quizzes, and tutor
replies using Groq's `openai/gpt-oss-20b` model. Users can create an account
with an email and password, then sign in to access their server-saved study
sets and quiz progress. Each account's data is isolated. The library lets you
reopen, copy, and delete study sets; deleting a set also removes its
mastered-card and associated quiz progress. Groq requires a server-side API
key, and its free-tier usage is subject to account rate limits. See Groq's
[rate limits](https://console.groq.com/docs/rate-limits).
Passwords are hashed. Email verification and password recovery are not
implemented yet.

## Run locally

1. Install Python 3.10 or later.
2. Set `GROQ_API_KEY` in your shell environment, then install the dependencies:

   ```powershell
   $env:GROQ_API_KEY = "your-Groq-API-key"
   python -m pip install -r requirements.txt
   ```

3. Start the website:

   ```powershell
   python app.py
   ```

4. Open <http://127.0.0.1:5000>, create an account, and then sign in.

Notes and prompts are sent to Groq for processing. Do not send passwords,
personal information, or confidential material. An internet connection is
required.

## Deploy on Render

1. Put the contents of this folder in a GitHub repository. Keep `app.py`,
   `requirements.txt`, and `render.yaml` at the repository root.
2. In Render, choose **New +** → **Blueprint** and connect that repository.
   The Blueprint creates the web service and a free PostgreSQL database, wires
   `DATABASE_URL`, generates a secure `SECRET_KEY`, and prompts for
   `GROQ_API_KEY`.
3. The free PostgreSQL database expires after 30 days and is for testing only.
   Do not rely on it for durable account data. Before it expires, migrate to an
   active paid database plan or another PostgreSQL provider.
4. If the Blueprint does not prompt for the API key, add `GROQ_API_KEY` in the
   Render service's **Environment** settings. Never commit or share the key.
   Groq's free-tier availability and rate limits are controlled by your Groq
   account.
5. Open the deployed site, create an account, and sign in.

The key is sent only from the server to Groq and is never exposed in the
browser. Study content and prompts are sent to Groq for generation, including
when the app is hosted on Render.
