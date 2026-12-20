# RA7 MUSIC website security and setup

## What changed
- Four website pages are now RA7 MUSIC pages: `static/index.html`, `static/login.html`, `static/dashboard.html`, and `static/admin.html`.
- Registration requires a verified email OTP and a password of at least 10 characters.
- A server-signed, HttpOnly device cookie and a browser/device fingerprint are bound to the first account registered in that browser profile. A second registration attempt with the same cookie or fingerprint triggers a two-hour device lock. A login from a different device triggers a two-hour lock. IP bans are disabled by default to avoid locking all users behind shared NAT/proxies; they can be enabled with `RA7_BAN_IP=true`.
- User passwords are stored as PBKDF2-HMAC-SHA256 hashes; sessions are random, HttpOnly, SameSite=Strict cookies and are stored hashed in SQLite.
- User points and transaction history are stored in a separate `ra7_music.sqlite3` database. Default costs: 10 points to create/join a bot and 1 point per play request. Failed bot creation is refunded.
- The admin panel uses `RA7_ADMIN_PASSWORD` (default `RA7CSC`) and can add points to accounts.
- Bot creation now accepts Team Code + region, creates/logs in the guest account, then calls the existing `SquadBot.join()` directly. The player UID and friend-request step have been removed from the website flow.
- Bot status and control endpoints require an authenticated user and verify that the job belongs to that user.

## Required deployment configuration
1. Set a long random `RA7_APP_SECRET`.
2. Set `RA7_ADMIN_PASSWORD` to a strong private password before public deployment. `RA7CSC` is only the requested initial/default password.
3. Configure SMTP using `RA7_SMTP_HOST`, `RA7_SMTP_PORT`, `RA7_SMTP_USER`, `RA7_SMTP_PASSWORD`, and `RA7_SMTP_FROM`. Email registration is intentionally disabled until SMTP is configured; no fake verification is performed.
4. Serve the site over HTTPS and keep `RA7_COOKIE_SECURE=true`. For local HTTP-only testing, set it to `false` temporarily.
5. Persist the directory containing `ra7_music.sqlite3` and `.ra7_app_secret` across deploys/restarts. If the host has ephemeral storage, configure a persistent volume and set `RA7_DB_PATH` to it. Run a single app replica for this SQLite/in-memory bot manager. If you later move to multiple replicas, the database and live bot-job state need a shared transactional backend; SQLite alone is not sufficient.

## Device-binding limitation
A website cannot read a hardware-verified device ID from an ordinary browser. The signed HttpOnly cookie prevents casual JavaScript edits and is checked server-side. A secondary fingerprint derived from ordinary browser properties can detect many cookie-clearing attempts, but a user who changes browser properties, spoofs headers, or uses another device may obtain a new identity. Email verification, device binding, duplicate registration detection, session controls, and temporary locks make evasion harder, but do not provide hardware-level attestation. Avoid describing this as impossible to bypass.

## Important
The admin password and SMTP credentials must be supplied as environment variables in the hosting panel, not committed into source control. The existing game protocol and audio engine files are retained; live game joining still depends on the game server accepting the Team Code and the underlying protocol implementation.


## RA7 MUSIC points and coupons
- New verified accounts receive a one-time 6-point welcome bonus, recorded in the points ledger.
- Creating a bot costs 1 point; joining/rejoining a squad costs 1 point.
- Playing music is free. Failed bot creation or failed squad joining refunds the relevant charge.
- Admins can add points directly and create coupons with a point value, total redemption limit, optional expiry, and either a custom or generated code.
- Each account can redeem a particular coupon once. Coupon redemption and point credit happen in one SQLite transaction.

\n## IP monitoring and email-free registration\n\nEmail OTP is disabled. Registration uses password + signed device cookie + browser fingerprint checks. Railway public ingress client IP is read from `X-Real-IP`; the app records visitor requests and authentication events in SQLite. Only authenticated administrators can read `/api/admin/access` and block an IP through `/api/admin/access/ban`. IP logs contain personal data: restrict database access and periodically delete old records. IP is a risk signal, not proof of identity; VPNs/mobile networks/shared Wi-Fi can change or share addresses.\n