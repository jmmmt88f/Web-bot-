RA7 MUSIC — Friend request HTTP 500 and session-cookie repair

Changes:
- Friend request body now encrypts with login_engine.AES_KEY/AES_IV. The previous friend.py imported xC4.Key/Iv, which are the in-game chat packet keys and do not match the HTTP client API keys used by the supplied add-friend source.
- Preserves the bot account UID dynamically as the request author and the target UID as recipient.
- Uses the request headers pattern from the supplied friend-request source.
- Logs a short HTTP response hint without exposing Authorization headers or tokens.
- Dashboard/login API fetches explicitly use same-origin credentials.
- Session cookie SameSite changed from Strict to Lax for normal same-site navigation compatibility.

Important deployment note:
- GET /api/auth/me 401 means the session cookie is absent/invalid or its session row is missing/expired. If it persists after logging in again, configure a persistent Render disk and set RA7_DB_PATH to a file on that mounted disk; otherwise SQLite sessions may be lost after redeploy/restart. Keep HTTPS and RA7_COOKIE_SECURE=true.

Validation: Python syntax compilation and ZIP integrity checked. Live Free Fire friend-request behavior was not tested.
