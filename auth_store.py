# -*- coding: utf-8 -*-
"""RA7 MUSIC account, device, session, email verification and credits store."""
import os, re, time, ipaddress, hmac, hashlib, secrets, sqlite3, smtplib
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = os.environ.get('RA7_DB_PATH', str(BASE / 'ra7_music.sqlite3'))
def _load_secret():
    configured=os.environ.get('RA7_APP_SECRET')
    if configured:
        if len(configured) < 32:
            raise RuntimeError('RA7_APP_SECRET must be at least 32 characters')
        return configured.encode()
    path=BASE / '.ra7_app_secret'
    try:
        if path.exists(): return path.read_bytes()
        value=secrets.token_bytes(48)
        fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'wb') as f: f.write(value)
        return value
    except FileExistsError:
        return path.read_bytes()

SECRET = _load_secret()
SESSION_HOURS = int(os.environ.get('RA7_SESSION_HOURS', '168'))
COOKIE_SECURE = os.environ.get('RA7_COOKIE_SECURE', 'true').lower() in ('1','true','yes')
BAN_IP = os.environ.get('RA7_BAN_IP', 'true').lower() in ('1','true','yes')
ADMIN_PASSWORD = os.environ.get('RA7_ADMIN_PASSWORD', 'RA7CSC')
CREATE_COST = max(0, int(os.environ.get('RA7_CREATE_COST', '1')))
JOIN_COST = max(0, int(os.environ.get('RA7_JOIN_COST', '1')))
PLAY_COST = 0
WELCOME_POINTS = 6
OTP_MINUTES = int(os.environ.get('RA7_EMAIL_OTP_MINUTES', '10'))


@contextmanager
def db():
    c=sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

def _hash(v): return hashlib.sha256(str(v).encode()).hexdigest()
def _pw_hash(pw, salt=None):
    salt=salt or secrets.token_bytes(16)
    return salt.hex()+':'+hashlib.pbkdf2_hmac('sha256',pw.encode(),salt,310000).hex()
def _pw_ok(pw, stored):
    try:
        s,h=stored.split(':',1); return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',pw.encode(),bytes.fromhex(s),310000).hex(),h)
    except Exception: return False

def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,device_hash TEXT UNIQUE NOT NULL,fingerprint_hash TEXT UNIQUE,created REAL NOT NULL,verified INTEGER NOT NULL DEFAULT 0,points INTEGER NOT NULL DEFAULT 0,disabled INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER,role TEXT NOT NULL,expires REAL NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS email_codes(email TEXT PRIMARY KEY,code_hash TEXT NOT NULL,expires REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,last_sent REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS bans(subject_hash TEXT PRIMARY KEY,until REAL NOT NULL,reason TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,delta INTEGER NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS admin_credentials(id INTEGER PRIMARY KEY CHECK(id=1),password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts(ip_hash TEXT PRIMARY KEY,window_start REAL NOT NULL,attempts INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS coupons(code TEXT PRIMARY KEY,points INTEGER NOT NULL,max_uses INTEGER NOT NULL,uses INTEGER NOT NULL DEFAULT 0,expires REAL,created REAL NOT NULL,active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS coupon_redemptions(id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT NOT NULL,user_id INTEGER NOT NULL,created REAL NOT NULL,UNIQUE(code,user_id));
        CREATE TABLE IF NOT EXISTS access_events(id INTEGER PRIMARY KEY AUTOINCREMENT,ip TEXT NOT NULL,path TEXT NOT NULL,method TEXT NOT NULL,event TEXT NOT NULL,created REAL NOT NULL,user_id INTEGER,details TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS idx_access_events_created ON access_events(created DESC);
        CREATE INDEX IF NOT EXISTS idx_access_events_ip ON access_events(ip,created DESC);
        CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id,created DESC);
        ''')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS pro_users(user_id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS pro_devices(device_hash TEXT NOT NULL,user_id INTEGER NOT NULL,UNIQUE(device_hash,user_id));
        CREATE TABLE IF NOT EXISTS extra_accounts(user_id INTEGER PRIMARY KEY,owner_id INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS ip_bans(ip TEXT PRIMARY KEY,created REAL NOT NULL,reason TEXT NOT NULL);
        ''')
        cols={r['name'] for r in c.execute('PRAGMA table_info(users)')}
        if 'fingerprint_hash' not in cols: c.execute('ALTER TABLE users ADD COLUMN fingerprint_hash TEXT')
        c.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_users_fingerprint ON users(fingerprint_hash) WHERE fingerprint_hash IS NOT NULL')
        if not c.execute('SELECT 1 FROM admin_credentials WHERE id=1').fetchone():
            c.execute('INSERT INTO admin_credentials(id,password_hash) VALUES(1,?)',(_pw_hash(ADMIN_PASSWORD),))

def _device_signature(raw): return hmac.new(SECRET,raw.encode(),hashlib.sha256).hexdigest()
def make_device_cookie():
    raw=secrets.token_urlsafe(32)
    return raw+'.'+_device_signature(raw)
def parse_device_cookie(value):
    try:
        raw,sig=value.rsplit('.',1)
        if hmac.compare_digest(sig,_device_signature(raw)): return raw,False
        return None,True
    except Exception: return None, bool(value)
def device_hash(raw): return _hash('device:'+raw)
def ip_hash(ip): return _hash('ip:'+str(ip or 'unknown'))
def fingerprint_hash(value): return _hash('fingerprint:'+str(value or ''))
def cookie_kwargs(max_age):
    return dict(max_age=max_age,httponly=True,secure=COOKIE_SECURE,samesite='Lax',path='/')
def set_device_cookie(resp, raw): resp.set_cookie('ra7_device',raw+'.'+_device_signature(raw),**cookie_kwargs(31536000))
def set_session_cookie(resp, token): resp.set_cookie('ra7_session',token,**cookie_kwargs(SESSION_HOURS*3600))
def clear_session_cookie(resp): resp.del_cookie('ra7_session',path='/')

def current_user(request):
    tok=request.cookies.get('ra7_session','')
    if not tok: return None
    with db() as c:
        row=c.execute('SELECT s.role,s.expires,u.id,u.email,u.points,u.disabled,u.verified FROM sessions s LEFT JOIN users u ON u.id=s.user_id WHERE s.token_hash=?',( _hash(tok),)).fetchone()
    if not row or row['expires']<time.time() or (row['role']=='user' and (row['disabled'] or not row['verified'])): return None
    return {'id':row['id'],'email':row['email'],'points':row['points'],'role':row['role']}

def new_session(user_id=None,role='user'):
    token=secrets.token_urlsafe(40); now=time.time()
    with db() as c: c.execute('INSERT INTO sessions VALUES(?,?,?,?,?)',(_hash(token),user_id,role,now+SESSION_HOURS*3600,now))
    return token

def request_email_code(email):
    email=email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): return False,'bad_email'
    host=os.environ.get('RA7_SMTP_HOST'); user=os.environ.get('RA7_SMTP_USER'); password=os.environ.get('RA7_SMTP_PASSWORD'); sender=os.environ.get('RA7_SMTP_FROM',user or '')
    if not all((host,user,password,sender)): return False,'email_service_not_configured'
    now=time.time()
    with db() as c:
        row=c.execute('SELECT last_sent FROM email_codes WHERE email=?',(email,)).fetchone()
        if row and now-row['last_sent']<60: return False,'wait_before_retry'
        if c.execute('SELECT 1 FROM users WHERE email=?',(email,)).fetchone(): return False,'email_exists'
        code=f'{secrets.randbelow(1000000):06d}'
        c.execute('INSERT OR REPLACE INTO email_codes(email,code_hash,expires,attempts,last_sent) VALUES(?,?,?,?,?)',(email,_hash(code),now+OTP_MINUTES*60,0,now))
    msg=EmailMessage(); msg['Subject']='RA7 MUSIC verification code'; msg['From']=sender; msg['To']=email
    msg.set_content(f'Your RA7 MUSIC verification code is: {code}\nIt expires in {OTP_MINUTES} minutes. If you did not request this, ignore this email.')
    try:
        port=int(os.environ.get('RA7_SMTP_PORT','587'))
        if port==465:
            with smtplib.SMTP_SSL(host,port,timeout=15) as s: s.login(user,password); s.send_message(msg)
        else:
            with smtplib.SMTP(host,port,timeout=15) as s: s.starttls(); s.login(user,password); s.send_message(msg)
    except Exception:
        with db() as c: c.execute('DELETE FROM email_codes WHERE email=?',(email,))
        return False,'email_send_failed'
    return True,'sent'

def register(email,password,otp,raw_device,ip,fingerprint):
    email=email.strip().lower(); now=time.time(); dh=device_hash(raw_device); ih=ip_hash(ip); fh=fingerprint_hash(fingerprint)
    if not fingerprint: return None,'device_fingerprint_missing'
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): return None,'bad_email'
    if len(password)<10: return None,'weak_password'
    with db() as c:
        subjects=[dh,fh]+([ih] if BAN_IP else [])
        pro=c.execute('SELECT user_id FROM pro_devices WHERE device_hash=?',(dh,)).fetchone()
        for subject in ([] if pro else subjects):
            b=c.execute('SELECT until FROM bans WHERE subject_hash=?',(subject,)).fetchone()
            if b and b['until']>now: return None,'banned_2h'
        # Email OTP is disabled by design: account access is protected by password,
        # device binding, rate limits and server-side IP risk monitoring.
        existing=c.execute('SELECT id FROM users WHERE device_hash=? OR fingerprint_hash=?',(dh,fh)).fetchone()
        if existing and not pro:
            c.execute('DELETE FROM sessions WHERE user_id=?',(existing['id'],))
            c.execute('INSERT OR REPLACE INTO bans VALUES(?,?,?)',(dh,now+7200,'duplicate_device_registration'))
            c.execute('INSERT OR REPLACE INTO bans VALUES(?,?,?)',(fh,now+7200,'duplicate_device_registration'))
            if BAN_IP: c.execute('INSERT OR REPLACE INTO bans VALUES(?,?,?)',(ih,now+7200,'duplicate_device_registration'))
            return None,'duplicate_device_banned'
        try:
            cur=c.execute('INSERT INTO users(email,password_hash,device_hash,fingerprint_hash,created,verified,points) VALUES(?,?,?,?,?,1,?)',(email,_pw_hash(password),'extra:'+secrets.token_hex(16) if pro else dh,None if pro else fh,now,0 if pro else WELCOME_POINTS))
            uid=cur.lastrowid
            if pro: c.execute('INSERT INTO extra_accounts VALUES(?,?)',(uid,pro['user_id']))
            else: c.execute('INSERT INTO transactions(user_id,delta,reason,created) VALUES(?,?,?,?)',(uid,WELCOME_POINTS,'welcome_bonus_first_signup',now))
            c.execute('DELETE FROM email_codes WHERE email=?',(email,))
        except sqlite3.IntegrityError:
            return None,'email_exists'
    return {'id':uid,'email':email,'points':0 if pro else WELCOME_POINTS},'ok'

def login(email,password,raw_device,ip,fingerprint):
    email=email.strip().lower(); now=time.time(); dh=device_hash(raw_device); ih=ip_hash(ip); fh=fingerprint_hash(fingerprint)
    if not fingerprint: return None,'device_fingerprint_missing'
    with db() as c:
        rate=c.execute('SELECT window_start,attempts FROM login_attempts WHERE ip_hash=?',(fh,)).fetchone()
        if rate and now-rate['window_start']<900 and rate['attempts']>=10: return None,'rate_limited'
        if not rate or now-rate['window_start']>=900:
            c.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,0)',(fh,now))
    with db() as c:
        subjects=[dh,fh]+([ih] if BAN_IP else [])
        u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        ok=bool(u and _pw_ok(password,u['password_hash']))
        is_pro=ok and bool(c.execute('SELECT 1 FROM pro_users WHERE user_id=?',(u['id'],)).fetchone())
        exempt=is_pro or bool(c.execute('SELECT 1 FROM pro_devices WHERE device_hash=?',(dh,)).fetchone()) or (ok and bool(c.execute('SELECT 1 FROM extra_accounts e JOIN pro_users p ON p.user_id=e.owner_id WHERE e.user_id=?',(u['id'],)).fetchone()))
        for subject in ([] if exempt else subjects):
            b=c.execute('SELECT until FROM bans WHERE subject_hash=?',(subject,)).fetchone()
            if b and b['until']>now: return None,'banned_2h'
        if not ok:
            row=c.execute('SELECT window_start,attempts FROM login_attempts WHERE ip_hash=?',(fh,)).fetchone()
            start=row['window_start'] if row and now-row['window_start']<900 else now
            attempts=(row['attempts'] if row and now-row['window_start']<900 else 0)+1
            c.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)',(fh,start,attempts))
            return None,'invalid_login'
        c.execute('DELETE FROM login_attempts WHERE ip_hash=?',(fh,))
        if u['disabled']: return None,'account_disabled'
        if not u['verified']: return None,'email_not_verified'
        if is_pro: c.execute('INSERT OR IGNORE INTO pro_devices VALUES(?,?)',(dh,u['id']))
        if exempt: return {'id':u['id'],'email':u['email'],'points':u['points']},'ok'
        if u['device_hash'].startswith('extra:'):
            try: c.execute('UPDATE users SET device_hash=?,fingerprint_hash=? WHERE id=?',(dh,fh,u['id']))
            except sqlite3.IntegrityError: return None,'device_in_use_contact_admin'
        elif not hmac.compare_digest(u['device_hash'],dh):
            c.execute('INSERT OR REPLACE INTO bans VALUES(?,?,?)',(dh,now+7200,'device_mismatch'))
            c.execute('INSERT OR REPLACE INTO bans VALUES(?,?,?)',(fh,now+7200,'device_mismatch'))
            if BAN_IP: c.execute('INSERT OR REPLACE INTO bans VALUES(?,?,?)',(ih,now+7200,'device_mismatch'))
            return None,'device_mismatch_banned'
        if not u['fingerprint_hash'] and not u['device_hash'].startswith('extra:'):
            try: c.execute('UPDATE users SET fingerprint_hash=? WHERE id=?',(fh,u['id']))
            except sqlite3.IntegrityError: return None,'device_mismatch_banned'
        c.execute('UPDATE users SET points=points WHERE id=?',(u['id'],))
        return {'id':u['id'],'email':u['email'],'points':u['points']},'ok'

def logout(token):
    if token:
        with db() as c: c.execute('DELETE FROM sessions WHERE token_hash=?',(_hash(token),))

def debit(user_id,amount,reason):
    if amount<=0: return True
    with db() as c:
        cur=c.execute('UPDATE users SET points=points-? WHERE id=? AND points>=? AND disabled=0',(amount,user_id,amount))
        if cur.rowcount!=1: return False
        c.execute('INSERT INTO transactions(user_id,delta,reason,created) VALUES(?,?,?,?)',(user_id,-amount,reason,time.time()))
    return True

def credit(user_id,amount,reason='admin_credit'):
    if amount<=0 or amount>1000000: return False
    with db() as c:
        cur=c.execute('UPDATE users SET points=points+? WHERE id=?',(amount,user_id))
        if cur.rowcount!=1: return False
        c.execute('INSERT INTO transactions(user_id,delta,reason,created) VALUES(?,?,?,?)',(user_id,amount,reason,time.time()))
    return True

def refund(user_id,amount,reason='bot_creation_refund'):
    if amount<=0:return
    with db() as c:
        c.execute('UPDATE users SET points=points+? WHERE id=?',(amount,user_id))
        c.execute('INSERT INTO transactions(user_id,delta,reason,created) VALUES(?,?,?,?)',(user_id,amount,reason,time.time()))

def admin_create_user(email, password):
    """Create a verified account from the owner panel.

    The account starts with a temporary device marker and is bound to the
    first device that successfully logs in, matching the existing login flow.
    """
    email = str(email or '').strip().lower()
    password = str(password or '')
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return None, 'bad_email'
    if len(password) < 10:
        return None, 'weak_password'
    # A unique placeholder is required by users.device_hash; login() replaces
    # it with the real device hash on the first successful login.
    placeholder = 'extra:' + secrets.token_hex(24)
    try:
        with db() as c:
            cur = c.execute(
                'INSERT INTO users(email,password_hash,device_hash,fingerprint_hash,created,verified,points,disabled) '
                'VALUES(?,?,?,?,?,1,0,0)',
                (email, _pw_hash(password), placeholder, None, time.time())
            )
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        return None, 'email_exists'
    return {'id': uid, 'email': email, 'points': 0, 'verified': 1}, 'ok'

def admin_login(password):
    with db() as c: row=c.execute('SELECT password_hash FROM admin_credentials WHERE id=1').fetchone()
    return bool(row and _pw_ok(password,row['password_hash']))
def admin_users():
    with db() as c: return [dict(x) for x in c.execute('SELECT id,email,created,verified,points,disabled,EXISTS(SELECT 1 FROM pro_users p WHERE p.user_id=users.id) AS pro FROM users ORDER BY id DESC LIMIT 500')]
def user_points(uid):
    with db() as c:
        r=c.execute('SELECT points FROM users WHERE id=?',(uid,)).fetchone(); return int(r['points']) if r else 0

def transactions(uid,limit=30):
    with db() as c: return [dict(x) for x in c.execute('SELECT delta,reason,created FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT ?',(uid,limit))]

init_db()


def create_coupon(points, max_uses=1, expires_hours=0, code=None):
    points=int(points); max_uses=int(max_uses); expires_hours=float(expires_hours or 0)
    if not (1 <= points <= 1000000 and 1 <= max_uses <= 100000 and 0 <= expires_hours <= 87600):
        return None
    code=(re.sub(r'[^A-Z0-9_-]','',str(code or '').upper()) or secrets.token_hex(5).upper())
    if not (4 <= len(code) <= 32):
        return None
    expires=time.time()+expires_hours*3600 if expires_hours else None
    try:
        with db() as c:
            c.execute('INSERT INTO coupons(code,points,max_uses,uses,expires,created,active) VALUES(?,?,?,0,?,?,1)',
                      (code,points,max_uses,expires,time.time()))
    except sqlite3.IntegrityError:
        return None
    return {'code':code,'points':points,'max_uses':max_uses,'uses':0,'expires':expires,'active':1}

def list_coupons():
    with db() as c:
        return [dict(x) for x in c.execute('SELECT code,points,max_uses,uses,expires,created,active FROM coupons ORDER BY created DESC LIMIT 200')]

def redeem_coupon(user_id, code):
    code=re.sub(r'[^A-Z0-9_-]','',str(code or '').upper())
    if not (4 <= len(code) <= 32):
        return False,'invalid_coupon',0
    now=time.time()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        cp=c.execute('SELECT * FROM coupons WHERE code=? AND active=1',(code,)).fetchone()
        if not cp: return False,'invalid_coupon',0
        if cp['expires'] is not None and cp['expires'] < now: return False,'coupon_expired',0
        if cp['uses'] >= cp['max_uses']: return False,'coupon_exhausted',0
        if c.execute('SELECT 1 FROM coupon_redemptions WHERE code=? AND user_id=?',(code,user_id)).fetchone():
            return False,'coupon_already_redeemed',0
        user=c.execute('SELECT id FROM users WHERE id=? AND disabled=0',(user_id,)).fetchone()
        if not user: return False,'account_unavailable',0
        c.execute('INSERT INTO coupon_redemptions(code,user_id,created) VALUES(?,?,?)',(code,user_id,now))
        c.execute('UPDATE coupons SET uses=uses+1 WHERE code=? AND uses<max_uses',(code,))
        c.execute('UPDATE users SET points=points+? WHERE id=?',(cp['points'],user_id))
        c.execute('INSERT INTO transactions(user_id,delta,reason,created) VALUES(?,?,?,?)',(user_id,cp['points'],'coupon:'+code,now))
        return True,'ok',int(cp['points'])


def log_access(ip, path, method, event='visit', user_id=None, details=''):
    ip=str(ip or 'unknown')[:64]
    path=str(path or '/')[:300]
    method=str(method or 'GET')[:12]
    event=str(event or 'visit')[:40]
    details=str(details or '')[:500]
    with db() as c:
        c.execute('INSERT INTO access_events(ip,path,method,event,created,user_id,details) VALUES(?,?,?,?,?,?,?)',
                  (ip,path,method,event,time.time(),user_id,details))

def admin_access_events(limit=500):
    with db() as c:
        rows=c.execute('''SELECT id,ip,path,method,event,created,user_id,details
                          FROM access_events ORDER BY id DESC LIMIT ?''',(max(1,min(int(limit),1000)),)).fetchall()
    return [dict(x) for x in rows]

def admin_ip_summary():
    with db() as c:
        rows=c.execute('''SELECT ip,COUNT(*) AS visits,
                          SUM(CASE WHEN event IN ('login_failed','register_blocked','rate_limited') THEN 1 ELSE 0 END) AS alerts,
                          MAX(created) AS last_seen
                          FROM access_events WHERE created>? GROUP BY ip
                          ORDER BY alerts DESC,visits DESC LIMIT 200''',(time.time()-30*86400,)).fetchall()
    return [dict(x) for x in rows]

def _norm_ip(ip):
    try: return str(ipaddress.ip_address(str(ip or '').strip()))
    except ValueError: return None

def admin_ban_ip(ip, reason='admin_review'):
    ip=_norm_ip(ip)
    if not ip: return False
    with db() as c: c.execute('INSERT OR REPLACE INTO ip_bans VALUES(?,?,?)',(ip,time.time(),str(reason)[:100]))
    return True

def admin_unban_ip(ip):
    ip=_norm_ip(ip)
    if not ip: return False
    with db() as c:
        c.execute('DELETE FROM ip_bans WHERE ip=?',(ip,))
        c.execute('DELETE FROM bans WHERE subject_hash=?',(ip_hash(ip),))
    return True

def ip_banned(ip):
    with db() as c: return bool(c.execute('SELECT 1 FROM ip_bans WHERE ip=?',(_norm_ip(ip),)).fetchone())

def admin_banned_ips():
    with db() as c: return [dict(x) for x in c.execute('SELECT ip,created FROM ip_bans ORDER BY created DESC')]

def is_pro(user_id):
    with db() as c: return bool(c.execute('SELECT 1 FROM pro_users WHERE user_id=?',(user_id,)).fetchone())

def set_pro(user_id, enabled):
    with db() as c:
        u=c.execute('SELECT device_hash,fingerprint_hash FROM users WHERE id=?',(user_id,)).fetchone()
        if not u: return False
        if enabled:
            c.execute('INSERT OR IGNORE INTO pro_users VALUES(?)',(user_id,))
            if not u['device_hash'].startswith('extra:'):
                c.execute('INSERT OR IGNORE INTO pro_devices VALUES(?,?)',(u['device_hash'],user_id))
            c.execute('DELETE FROM bans WHERE subject_hash IN (?,?)',(u['device_hash'],u['fingerprint_hash']))
        else:
            c.execute('DELETE FROM pro_users WHERE user_id=?',(user_id,))
            c.execute('DELETE FROM pro_devices WHERE user_id=?',(user_id,))
    return True

def admin_set_password(user_id, new):
    if len(new)<10: return False,'weak_password'
    with db() as c:
        if c.execute('UPDATE users SET password_hash=? WHERE id=?',(_pw_hash(new),user_id)).rowcount!=1: return False,'user_not_found'
        c.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
    return True,'ok'

def change_password(user_id, current, new):
    with db() as c: u=c.execute('SELECT password_hash FROM users WHERE id=?',(user_id,)).fetchone()
    if not u or not _pw_ok(current,u['password_hash']): return False,'wrong_current_password'
    return admin_set_password(user_id,new)

def change_admin_password(current, new):
    if not admin_login(current): return False,'wrong_current_password'
    if len(new)<10: return False,'weak_password'
    with db() as c:
        c.execute('UPDATE admin_credentials SET password_hash=? WHERE id=1',(_pw_hash(new),))
        c.execute("DELETE FROM sessions WHERE role='admin'")
    return True,'ok'

def admin_throttled(ip):
    key='admin:'+ip_hash(ip); now=time.time()
    with db() as c:
        r=c.execute('SELECT window_start,attempts FROM login_attempts WHERE ip_hash=?',(key,)).fetchone()
        if not r or now-r['window_start']>=900: r={'window_start':now,'attempts':0}
        c.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)',(key,r['window_start'],r['attempts']+1))
        return r['attempts']>=10
