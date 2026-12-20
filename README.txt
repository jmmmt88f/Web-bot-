RA7 MUSIC — Website + music bot (OB56)
====================================

START
  pip install -r requirements.txt
  python main.py

The website starts on PORT (default 8080). The existing Telegram/music engine
is retained. Without TELEGRAM_BOT_TOKEN the website-only mode can be used as
in the original project; with the token, the Telegram bot and website start.

WEBSITE FLOW
  1. Open /login and create an account using email + password.
  2. Request the six-digit email code and verify it to activate the account.
  3. The browser receives a signed HttpOnly device cookie and a device
     fingerprint is checked by the server. A second account on the same
     browser/device fingerprint is rejected and locked for two hours.
  4. Sign in from the same browser/device. Moving to another browser/device
     triggers a two-hour security lock; account recovery requires admin help.
  5. In /dashboard enter Team Code + region. No player UID is requested and
     no friend request is sent. The generated RA7 guest bot logs in and tries
     to join the supplied team directly.
  6. Bot creation costs 10 RA7 MUSIC points by default. Each play request costs
     1 point by default. The administrator can credit user balances in
     /admin-panel. Costs can be changed with RA7_CREATE_COST / RA7_PLAY_COST.

ADMIN
  /admin-panel
  Initial password: RA7CSC (requested default). Change RA7_ADMIN_PASSWORD
  before public deployment. The password is stored in SQLite as a salted
  PBKDF2-HMAC-SHA256 hash, not as plaintext.

REQUIRED PUBLIC-DEPLOYMENT SETTINGS
  Set RA7_APP_SECRET to a long random secret shared by all app replicas.
  Configure SMTP: RA7_SMTP_HOST, RA7_SMTP_PORT, RA7_SMTP_USER,
  RA7_SMTP_PASSWORD, RA7_SMTP_FROM. Registration is disabled until SMTP is
  configured; the site does not pretend an email was verified.
  Use HTTPS and RA7_COOKIE_SECURE=true. Configure a persistent disk for
  ra7_music.sqlite3 and the generated .ra7_app_secret, or set RA7_DB_PATH and
  RA7_APP_SECRET explicitly.
  RA7_TRUST_PROXY=true only if the hosting reverse proxy sanitizes and sets
  X-Forwarded-For. RA7_BAN_IP defaults to false to avoid locking every visitor
  behind a shared proxy/NAT; the device cookie and fingerprint are still banned.

SECURITY NOTES
  See README_SECURITY.md for the device-binding limitations and deployment
  checklist. A browser cannot expose a hardware-attested ID to an ordinary
  website; browser tokens and fingerprints deter casual duplicate accounts
  but cannot guarantee that a determined person cannot bypass the restriction.

FILES
  ra7_site.py       website/API and personal bot lifecycle
  auth_store.py     independent RA7 MUSIC users, device locks, sessions, points
  static/index.html public landing page
  static/login.html email verification + login/register
  static/dashboard.html music bot + points dashboard
  static/admin.html administrator login + user credits
  reference/glory_originals/ original four GLORY HTML files preserved for reference

The game protocol and audio engine remain in their original files. Direct squad
joining still depends on the game server accepting the supplied Team Code.
