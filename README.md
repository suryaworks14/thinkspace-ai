# ThinkSpaceAI

ThinkSpaceAI creates summaries, key terms, flashcards, quizzes, and tutor
replies using the public Pollinations text AI endpoint. Users can create an
account with an email and password, then sign in to access their server-saved
study sets and quiz progress. Each account's data is isolated. The library lets
you reopen, copy, and delete study sets; deleting a set also removes its
mastered-card and associated quiz progress. AI generation does not require an
API key. The free public service may have availability or rate limits.
Passwords are hashed. Email verification and password recovery are not
implemented yet.

## Run locally

1. Install Python 3.10 or later.
2. In this folder, install the dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Start the website:

   ```powershell
   python app.py
   ```

4. Open <http://127.0.0.1:5000>, create an account, and then sign in.

Notes and prompts are sent to Pollinations for processing. The page displays
this notice without an agreement checkbox. Do not send passwords, personal
information, or confidential material. An internet connection is required.

## Deploy on Render

1. Put the contents of this folder in a GitHub repository. Keep `app.py`,
   `requirements.txt`, and `render.yaml` at the repository root.
2. In Render, choose **New +** → **Blueprint** and connect that repository.
   The Blueprint creates the web service and a free PostgreSQL database, wires
   `DATABASE_URL`, and generates a secure `SECRET_KEY`.
3. The free PostgreSQL database expires after 30 days and is for testing only.
   Do not rely on it for durable account data. Before it expires, migrate to an
   active paid database plan or another PostgreSQL provider.
4. Open the deployed site, create an account, and sign in.

The app does not require an AI API key. Notes and prompts are still sent to
Pollinations for generation, including when the app is hosted on Render.
