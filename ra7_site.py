# -*- coding: utf-8 -*-
"""RA7 MUSIC — website + personal bot manager.

Flow: the visitor types their game UID and region -> the site generates a fresh guest account,
logs it in, brings it online and sends ONE friend request to that UID. After the visitor accepts,
the bot can be controlled from the page (join squad code, play music, stop, leave) and in-game
(private chat or squad chat, commands start with ! or with the word RA7).
"""
import os
import re
import time
import json
import asyncio
import logging
import secrets
from aiohttp import web
import auth_store as auth

import login_engine
import friend
from squad_bot import SquadBot
from guest_generator import AccountGenerator, canonical_region

log = logging.getLogger("ra7.site")

BASE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8080"))
MAX_BOTS = int(os.environ.get("RA7_MAX_BOTS", "20"))              # personal bots online at the same time
PER_IP_DAILY = int(os.environ.get("RA7_PER_IP_DAILY", "3"))        # generations per visitor IP per 24h
UID_COOLDOWN = float(os.environ.get("RA7_UID_COOLDOWN_HOURS", "24")) * 3600
BOT_TTL = float(os.environ.get("RA7_BOT_TTL_HOURS", "6")) * 3600   # a personal bot is closed after this long
LOGIN_GAP = float(os.environ.get("LOGIN_GAP_SECONDS", "3"))
CONTACT = os.environ.get("RA7_CONTACT", "jmt8f")
REGIONS = ("BD", "IND", "ID", "ME", "PK", "VN", "TH", "BR", "NA")

STAGES = ["generate", "login", "connect", "join", "ready"]
jobs = {}                 # token -> dict
uid_last = {}             # owner uid -> last creation time
ip_hits = {}              # ip -> [timestamps]
_gate = None
_last_login = [0.0]
_runner = None
_janitor_task = None


def _now():
    return time.time()


def _lock():
    global _gate
    if _gate is None:
        _gate = asyncio.Lock()
    return _gate


PM_HELP = ("[B][C][00FFFF]RA7 MUSIC\n[FFFFFF]join CODE  - bring me to your squad\n"
           "[FFFFFF]play SONG  - play music (inside a squad)\n[FFFFFF]stop / resume / leave\n"
           "[FFD700]In squad chat use ! or RA7 : !play song  |  RA7 stop\n[00FF7F]@" + CONTACT)


def _make_hook(owner_uid):
    owner = str(owner_uid)

    async def hook(bot, cmd, args, sender_uid, private):
        if not private:
            return False                     # squad chat: normal music commands for everyone
        s = str(sender_uid or "")
        if s != owner:
            return True                      # private chat is only for the owner
        if cmd in ("help", "h", "start", "ra7"):
            await bot._private_reply(s, PM_HELP)
        elif cmd == "join" and args:
            ok = await bot.join(args[0])
            await bot._private_reply(s, "[B][C]" + ("[00FF7F]Joined your squad." if ok else "[FF0000]Could not join. Check the squad code."))
        elif cmd == "leave":
            await bot.leave()
            await bot._private_reply(s, "[B][C][00FF7F]Left the squad.")
        elif cmd in ("play", "stop", "resume", "status", "search"):
            if not bot.in_team:
                await bot._private_reply(s, "[B][C][FF9900]Join a squad first:  join CODE")
            else:
                await bot.handle_command("!" + cmd + (" " + " ".join(args) if args else ""), s)
        else:
            return False
        return True

    return hook


def _client_ip(request):
    # Railway public edge overwrites X-Real-IP on public ingress.
    # Do not trust arbitrary browser-supplied custom headers.
    candidate = request.headers.get("X-Real-IP", "").strip()
    if candidate:
        import ipaddress
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    return request.remote or "unknown"


def _user(request):
    u = auth.current_user(request)
    return u if u and u.get("role") == "user" else None


def _admin(request):
    u = auth.current_user(request)
    return bool(u and u.get("role") == "admin")


def _auth_error():
    return _json({"ok": False, "error": "login_required"}, 401)

async def h_login_page(request):
    resp = web.FileResponse(os.path.join(BASE, "static", "login.html"))
    if not request.cookies.get("ra7_device"):
        auth.set_device_cookie(resp, secrets.token_urlsafe(32))
    return resp

async def h_dashboard_page(request):
    return web.FileResponse(os.path.join(BASE, "static", "dashboard.html"))

async def h_admin_page(request):
    return web.FileResponse(os.path.join(BASE, "static", "admin.html"))

async def h_request_code(request):
    return _json({"ok": False, "error": "email_verification_disabled"}, 410)

async def h_register(request):
    try: body = await request.json()
    except Exception: return _json({"ok":False,"error":"bad_request"},400)
    raw, tampered = auth.parse_device_cookie(request.cookies.get("ra7_device", ""))
    if tampered:
        fph = auth.fingerprint_hash(request.headers.get("X-RA7-Fingerprint", ""))
        with auth.db() as c:
            owner = c.execute("SELECT id FROM users WHERE fingerprint_hash=?",(fph,)).fetchone()
            if owner: c.execute("DELETE FROM sessions WHERE user_id=?",(owner["id"],))
            c.execute("INSERT OR REPLACE INTO bans VALUES(?,?,?)",(fph,time.time()+7200,"tampered_device_cookie"))
        resp = _json({"ok":False,"error":"device_cookie_tampered"},403)
        return resp
    fresh = raw is None
    raw = raw or secrets.token_urlsafe(32)
    user, error = await asyncio.to_thread(auth.register,str(body.get("email","")),str(body.get("password","")),str(body.get("code","")),raw,_client_ip(request),request.headers.get("X-RA7-Fingerprint", ""))
    if not user:
        auth.log_access(_client_ip(request), request.path, request.method,
                        'register_blocked', details=error)
        resp = _json({"ok":False,"error":error},403 if "banned" in error or "duplicate" in error else 400)
        if fresh: auth.set_device_cookie(resp,raw)
        return resp
    auth.log_access(_client_ip(request), request.path, request.method, 'register_success', user["id"])
    token=auth.new_session(user["id"],"user")
    resp=_json({"ok":True,"user":user})
    if fresh: auth.set_device_cookie(resp,raw)
    auth.set_session_cookie(resp,token)
    return resp

async def h_login(request):
    try: body=await request.json()
    except Exception: return _json({"ok":False,"error":"bad_request"},400)
    raw,tampered=auth.parse_device_cookie(request.cookies.get("ra7_device",""))
    if tampered:
        return _json({"ok":False,"error":"device_cookie_tampered"},403)
    fresh=raw is None; raw=raw or secrets.token_urlsafe(32)
    user,error=await asyncio.to_thread(auth.login,str(body.get("email","")),str(body.get("password","")),raw,_client_ip(request),request.headers.get("X-RA7-Fingerprint", ""))
    if not user:
        auth.log_access(_client_ip(request), request.path, request.method,
                        'rate_limited' if error == 'rate_limited' else 'login_failed', details=error)
        resp=_json({"ok":False,"error":error},403 if "banned" in error else 401)
        if fresh: auth.set_device_cookie(resp,raw)
        return resp
    auth.log_access(_client_ip(request), request.path, request.method, 'login_success', user["id"])
    token=auth.new_session(user["id"],"user")
    resp=_json({"ok":True,"user":user})
    if fresh: auth.set_device_cookie(resp,raw)
    auth.set_session_cookie(resp,token)
    return resp

async def h_me(request):
    u=_user(request)
    if not u: return _auth_error()
    u["pro"]=auth.is_pro(u["id"])
    u["transactions"]=auth.transactions(u["id"])
    return _json({"ok":True,"user":u,"create_cost":auth.CREATE_COST,"join_cost":auth.JOIN_COST,"play_cost":auth.PLAY_COST})

async def h_logout(request):
    auth.logout(request.cookies.get("ra7_session",""))
    resp=_json({"ok":True}); auth.clear_session_cookie(resp); return resp

async def h_admin_login(request):
    if auth.admin_throttled(_client_ip(request)): return _json({"ok":False,"error":"rate_limited"},429)
    try: body=await request.json()
    except Exception: return _json({"ok":False,"error":"bad_request"},400)
    if not await asyncio.to_thread(auth.admin_login,str(body.get("password",""))): return _json({"ok":False,"error":"invalid_admin_password"},401)
    token=auth.new_session(None,"admin"); resp=_json({"ok":True}); auth.set_session_cookie(resp,token); return resp

async def h_admin_users(request):
    if not _admin(request): return _auth_error()
    return _json({"ok":True,"users":auth.admin_users()})

async def h_admin_credit(request):
    if not _admin(request): return _auth_error()
    try: body=await request.json(); uid=int(body.get("user_id")); amount=int(body.get("amount"))
    except Exception: return _json({"ok":False,"error":"bad_request"},400)
    if not auth.credit(uid,amount): return _json({"ok":False,"error":"invalid_credit"},400)
    return _json({"ok":True,"points":auth.user_points(uid)})

async def h_coupon_redeem(request):
    user=_user(request)
    if not user: return _auth_error()
    try: body=await request.json()
    except Exception: return _json({"ok":False,"error":"bad_request"},400)
    ok,err,awarded=auth.redeem_coupon(user["id"],body.get("code",""))
    if not ok: return _json({"ok":False,"error":err},400)
    return _json({"ok":True,"awarded":awarded,"balance":auth.user_points(user["id"])})

async def h_admin_access(request):
    if not _admin(request): return _auth_error()
    return _json({"ok": True, "events": auth.admin_access_events(), "ips": auth.admin_ip_summary()})

async def _body(request):
    try:
        b=await request.json()
        return b if isinstance(b,dict) else {}
    except Exception: return {}

def _result(ok, error='bad_request'):
    return _json({"ok":True}) if ok else _json({"ok":False,"error":error},400)

async def h_admin_ban_ip(request):
    if not _admin(request): return _auth_error()
    ip=str((await _body(request)).get("ip","")).strip()
    if ip==_client_ip(request): return _result(False,"cannot_ban_own_ip")
    ok=auth.admin_ban_ip(ip)
    if ok: auth.log_access(_client_ip(request), request.path, request.method, 'admin_ip_ban', details=ip)
    return _result(ok,"invalid_ip")

async def h_admin_unban_ip(request):
    if not _admin(request): return _auth_error()
    return _result(auth.admin_unban_ip((await _body(request)).get("ip","")),"invalid_ip")

async def h_admin_banned(request):
    if not _admin(request): return _auth_error()
    return _json({"ok":True,"bans":auth.admin_banned_ips()})

async def h_admin_pro(request):
    if not _admin(request): return _auth_error()
    b=await _body(request)
    try: uid=int(b.get("user_id"))
    except (TypeError,ValueError): return _result(False)
    return _result(auth.set_pro(uid,b.get("pro") is True),"user_not_found")

async def h_admin_password(request):
    if not _admin(request): return _auth_error()
    b=await _body(request)
    try: uid=int(b.get("user_id"))
    except (TypeError,ValueError): return _result(False)
    return _result(*auth.admin_set_password(uid,str(b.get("password",""))))

async def h_owner_password(request):
    if not _admin(request): return _auth_error()
    b=await _body(request)
    ok,err=auth.change_admin_password(str(b.get("current","")),str(b.get("new","")))
    if not ok: return _result(False,err)
    resp=_json({"ok":True}); auth.set_session_cookie(resp,auth.new_session(None,"admin")); return resp

async def h_change_password(request):
    user=_user(request)
    if not user: return _auth_error()
    b=await _body(request)
    ok,err=await asyncio.to_thread(auth.change_password,user["id"],str(b.get("current","")),str(b.get("new","")))
    if not ok: return _result(False,err)
    resp=_json({"ok":True}); auth.set_session_cookie(resp,auth.new_session(user["id"],"user")); return resp

async def h_admin_coupon_create(request):
    if not _admin(request): return _auth_error()
    try:
        body=await request.json()
        points=int(body.get("points",0)); uses=int(body.get("max_uses",1))
        hours=float(body.get("expires_hours",0) or 0)
        code=str(body.get("code","")).strip() or None
    except Exception: return _json({"ok":False,"error":"bad_request"},400)
    coupon=auth.create_coupon(points,uses,hours,code)
    if not coupon: return _json({"ok":False,"error":"invalid_or_duplicate_coupon"},400)
    return _json({"ok":True,"coupon":coupon})

async def h_admin_coupons(request):
    if not _admin(request): return _auth_error()
    return _json({"ok":True,"coupons":auth.list_coupons()})



def _prune(ip):
    cut = _now() - 86400
    ip_hits[ip] = [t for t in ip_hits.get(ip, []) if t > cut]
    return ip_hits[ip]


def _public(j):
    bot = j.get("bot")
    title = ""
    try:
        title = (bot.voice._track_title or "") if bot and bot.voice else ""
    except Exception:
        pass
    return {
        "ok": True, "state": j["state"], "stage": j["stage"], "stages": STAGES, "msg": j["msg"],
        "friend": j.get("friend"), "friend_request": j.get("friend_request"),
        "bot_uid": j.get("bot_uid"), "bot_name": j.get("bot_name"),
        "region": j["region"], "in_team": bool(bot and not bot.closed and bot.in_team),
        "playing": title, "expires_in": max(0, int(j["created"] + BOT_TTL - _now())),
        "error": j.get("error"),
        "details": j.get("details"),
    }


async def _build(j):
    region = j["region"]
    try:
        j["stage"], j["msg"] = "generate", "gen"
        loop = asyncio.get_running_loop()

        def _generator_status(message):
            # Called from the generator worker thread; keep only short status/error text.
            detail = str(message or "").strip()[:300]
            if detail:
                j["details"] = detail
                log.warning("guest generator [%s]: %s", j["token"][:8], detail)

        acc = await loop.run_in_executor(
            None,
            lambda: AccountGenerator.create_one(
                region=canonical_region(region), prefix="RA7", callback=_generator_status
            ),
        )
        if not acc or not acc.get("uid") or not acc.get("password"):
            detail = j.get("details") or "AccountGenerator returned no account; see guest_generator logs."
            raise RuntimeError(detail)
        j["bot_uid"] = str(acc["uid"])

        j["stage"], j["msg"] = "login", "login"
        async with _lock():                                  # one login at a time, spaced
            wait = LOGIN_GAP - (_now() - _last_login[0])
            if wait > 0:
                await asyncio.sleep(wait)
            _last_login[0] = _now()
            login = await login_engine.do_login(str(acc["uid"]), str(acc["password"]), acc.get("region") or canonical_region(region))
        if not login:
            raise RuntimeError("login")

        if j.get("friend_uid"):
            j["stage"], j["msg"] = "friend", "إرسال طلب الصداقة"
            try:
                ok, code = await friend.send_friend_request(login, j["friend_uid"])
                j["friend_request"] = {"ok": bool(ok), "code": str(code), "target_uid": j["friend_uid"]}
                if not ok:
                    log.warning("friend request failed for job %s: %s", j.get("token", "")[:8], code)
            except Exception as friend_error:
                j["friend_request"] = {"ok": False, "code": type(friend_error).__name__, "target_uid": j["friend_uid"]}
                log.warning("friend request exception: %s", friend_error)

        j["stage"], j["msg"] = "connect", "connect"
        bot = SquadBot(login, on_close=lambda b, _t=j["token"]: jobs.get(_t, {}).update(state="closed") if jobs.get(_t) else None)
        await bot.connect()
        bot.persistent = True
        bot.quiet = False
        bot.command_hook = None
        bot.private_owner_uid = str(j.get("friend_uid") or "")
        j["bot"], j["bot_name"], j["bot_uid"] = bot, bot.name, str(bot.uid)

        j["stage"], j["msg"] = "join", "join"
        cost = 0 if auth.is_pro(j["user_id"]) else auth.JOIN_COST
        if not auth.debit(j["user_id"], cost, "join_music_squad"):
            raise RuntimeError("insufficient_points_for_join")
        j["charged_join"] = cost
        joined = await bot.join(j["team_code"])
        if not joined:
            raise RuntimeError("team_join_failed")
        j["stage"], j["state"], j["msg"] = "ready", "ready", "ready"
    except Exception as ex:
        safe_error = f"{j.get('stage')}: {type(ex).__name__}: {str(ex)[:240]}"
        j["error"] = safe_error
        j["msg"] = safe_error
        log.exception("build failed (%s)", j.get("stage"))
        j["state"] = "failed"
        if j.get("charged") and j.get("user_id"):
            auth.refund(j["user_id"], j["charged"], "bot_creation_failed_refund")
            j["charged"] = 0
        if j.get("charged_join") and j.get("user_id"):
            auth.refund(j["user_id"], j["charged_join"], "squad_join_failed_refund")
            j["charged_join"] = 0
        b = j.get("bot")
        if b:
            try:
                await b.close()
            except Exception:
                pass


# ───────────── HTTP handlers ─────────────
def _json(data, status=200):
    return web.json_response(data, status=status)


async def h_index(request):
    resp = web.FileResponse(os.path.join(BASE, "static", "index.html"))
    if not request.cookies.get("ra7_device"):
        auth.set_device_cookie(resp, secrets.token_urlsafe(32))
    return resp


async def h_create(request):
    user = _user(request)
    if not user: return _auth_error()
    try: body = await request.json()
    except Exception: return _json({"ok": False, "error": "bad_request"}, 400)
    region = str(body.get("region", "")).strip().upper()
    team_code = re.sub(r"\D", "", str(body.get("team_code", "")))
    friend_uid = re.sub(r"\D", "", str(body.get("friend_uid", "")))
    if region not in REGIONS: return _json({"ok": False, "error": "bad_region"})
    if not (4 <= len(team_code) <= 12): return _json({"ok": False, "error": "bad_code"})
    if friend_uid and not (8 <= len(friend_uid) <= 12): return _json({"ok": False, "error": "bad_friend_uid"})
    live = [j for j in jobs.values() if j["state"] in ("running", "ready")]
    if len(live) >= MAX_BOTS: return _json({"ok": False, "error": "busy"})
    pro = auth.is_pro(user["id"])
    for j in live:
        if not pro and j.get("user_id") == user["id"]:
            return _json({"ok": True, "token": j["token"], "resumed": True})
    cost = 0 if pro else auth.CREATE_COST
    if not auth.debit(user["id"], cost, "create_music_bot"):
        return _json({"ok": False, "error": "insufficient_points", "required": cost, "balance": auth.user_points(user["id"])}, 402)
    token = secrets.token_urlsafe(32)
    j = {"token": token, "user_id": user["id"], "owner": "", "region": region, "team_code": team_code,
         "friend_uid": friend_uid or None, "friend_request": None,
         "state": "running", "stage": "generate", "msg": "gen", "created": _now(), "bot": None,
         "friend": None, "bot_uid": None, "bot_name": None, "charged": cost,
         "error": None, "details": None}
    jobs[token] = j
    asyncio.create_task(_build(j))
    return _json({"ok": True, "token": token, "balance": auth.user_points(user["id"])})


def _job(request, body=None):
    auth_header = request.headers.get("Authorization", "")
    bearer = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    token = (body or {}).get("token") or bearer or request.query.get("token", "")
    return jobs.get(str(token))


async def h_status(request):
    user = _user(request)
    if not user: return _auth_error()
    j = _job(request)
    if j and j.get("user_id") != user["id"]: j = None
    if not j:
        return _json({"ok": False, "error": "no_job"}, 404)
    return _json(_public(j))


async def h_bots(request):
    user=_user(request)
    if not user: return _auth_error()
    return _json({"ok":True,"bots":[{"token":t,"name":j.get("bot_name"),"state":j["state"],"code":j.get("team_code")}
                  for t,j in jobs.items() if j.get("user_id")==user["id"] and j["state"] in ("running","ready")]})


async def _ctl(request, fn):
    try:
        body = await request.json()
    except Exception:
        return _json({"ok": False, "error": "bad_request"}, 400)
    j = _job(request, body)
    bot = j.get("bot") if j else None
    user = _user(request)
    if not user: return _auth_error()
    if not j or j.get("user_id") != user["id"]:
        log.warning("control %s: unknown or unauthorized token", request.path)
        return _json({"ok": False, "error": "no_job"}, 404)
    if not bot:
        log.warning("control %s: bot not ready (state=%s stage=%s msg=%s)",
                    request.path, j.get("state"), j.get("stage"), j.get("msg"))
        return _json({"ok": False, "error": "no_bot"}, 404)
    if bot.closed:
        # the game connection dropped on its own: don't keep showing "ready"
        log.warning("control %s: bot %s is closed (was state=%s)", request.path, j.get("bot_uid"), j.get("state"))
        if j.get("state") == "ready":
            j["state"] = "closed"
        return _json({"ok": False, "error": "no_bot"}, 404)
    try:
        res = await fn(j, bot, body)
    except Exception as ex:
        log.warning("control error: %s", ex)
        return _json({"ok": False, "error": "failed"})
    return _json(res)


async def h_join(request):
    async def fn(j, bot, body):
        code = re.sub(r"\D", "", str(body.get("code", "")))
        if not (4 <= len(code) <= 12):
            return {"ok": False, "error": "bad_code"}
        cost = 0 if auth.is_pro(j["user_id"]) else auth.JOIN_COST
        if not auth.debit(j["user_id"], cost, "join_music_squad"):
            return {"ok": False, "error": "insufficient_points", "balance": auth.user_points(j["user_id"])}
        try:
            if bot.in_team:
                await bot.leave()
                await asyncio.sleep(1)
            ok = await bot.join(code)
        except Exception:
            auth.refund(j["user_id"], cost, "squad_join_exception_refund")
            raise
        if not ok:
            auth.refund(j["user_id"], cost, "squad_join_failed_refund")
        return {"ok": ok, "error": None if ok else "join_failed", "balance": auth.user_points(j["user_id"])}
    return await _ctl(request, fn)


async def h_play(request):
    async def fn(j, bot, body):
        q = str(body.get("query", "")).strip()[:200]
        if not q:
            return {"ok": False, "error": "empty"}
        if not bot.in_team:
            return {"ok": False, "error": "not_in_squad"}
        await bot.handle_command("!play " + q, str(bot.uid))
        return {"ok": True, "balance": auth.user_points(j["user_id"])}
    return await _ctl(request, fn)


async def h_action(request):
    async def fn(j, bot, body):
        act = str(body.get("action", ""))
        if act in ("stop", "resume", "status"):
            if not bot.in_team:
                return {"ok": False, "error": "not_in_squad"}
            await bot.handle_command("!" + act, str(bot.uid))
        elif act == "leave":
            await bot.leave()
        elif act == "remove":
            await bot.close()
            j["state"] = "closed"
        else:
            return {"ok": False, "error": "bad_action"}
        return {"ok": True}
    return await _ctl(request, fn)


async def h_health(request):
    return web.Response(text="ok")


async def _janitor():
    while True:
        await asyncio.sleep(60)
        now = _now()
        for t, j in list(jobs.items()):
            b = j.get("bot")
            if j["state"] in ("failed", "closed") and now - j["created"] > 900:
                jobs.pop(t, None)
            elif b and not b.closed and now - j["created"] > BOT_TTL:
                try:
                    await b.close()
                except Exception:
                    pass
                j["state"] = "closed"


@web.middleware
async def security_headers(request, handler):
    try:
        auth.log_access(_client_ip(request), request.path, request.method, 'visit')
    except Exception:
        log.exception("access audit write failed")
    owner_path = request.path == "/admin-panel" or request.path.startswith(("/api/admin/", "/static/shared.css", "/static/admin.html"))
    if not owner_path and auth.ip_banned(_client_ip(request)):
        return web.Response(status=403, text="تم حظر عنوان IP الخاص بك من هذا الموقع.")
    response = await handler(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


def build_app():
    app = web.Application(client_max_size=64 * 1024, middlewares=[security_headers])
    app.router.add_static("/static/", os.path.join(BASE, "static"), show_index=False)
    app.router.add_get("/", h_index)
    app.router.add_get("/login", h_login_page)
    app.router.add_get("/dashboard", h_dashboard_page)
    app.router.add_get("/admin-panel", h_admin_page)
    app.router.add_get("/health", h_health)
    app.router.add_post("/api/auth/request-code", h_request_code)
    app.router.add_post("/api/auth/register", h_register)
    app.router.add_post("/api/auth/login", h_login)
    app.router.add_get("/api/auth/me", h_me)
    app.router.add_post("/api/auth/logout", h_logout)
    app.router.add_post("/api/admin/login", h_admin_login)
    app.router.add_get("/api/admin/users", h_admin_users)
    app.router.add_get("/api/admin/access", h_admin_access)
    app.router.add_post("/api/admin/access/ban", h_admin_ban_ip)
    app.router.add_post("/api/admin/access/unban", h_admin_unban_ip)
    app.router.add_get("/api/admin/access/bans", h_admin_banned)
    app.router.add_post("/api/admin/users/pro", h_admin_pro)
    app.router.add_post("/api/admin/users/password", h_admin_password)
    app.router.add_post("/api/admin/password", h_owner_password)
    app.router.add_post("/api/auth/password", h_change_password)
    app.router.add_post("/api/admin/credits/add", h_admin_credit)
    app.router.add_post("/api/admin/coupons", h_admin_coupon_create)
    app.router.add_get("/api/admin/coupons", h_admin_coupons)
    app.router.add_post("/api/coupons/redeem", h_coupon_redeem)
    app.router.add_post("/api/bot/create", h_create)
    app.router.add_get("/api/bot/status", h_status)
    app.router.add_get("/api/bot/list", h_bots)
    app.router.add_post("/api/bot/join", h_join)
    app.router.add_post("/api/bot/play", h_play)
    app.router.add_post("/api/bot/action", h_action)
    try:                                   # keep the original status page of the project
        import admin
        app.router.add_get("/status", admin._page_handler)
        app.router.add_get("/api/status", admin._api_handler)
    except Exception:
        pass
    return app


async def start():
    global _runner, _janitor_task
    _runner = web.AppRunner(build_app())
    await _runner.setup()
    await web.TCPSite(_runner, "0.0.0.0", PORT).start()
    _janitor_task = asyncio.create_task(_janitor())
    log.info("RA7 MUSIC site on port %s", PORT)


async def stop():
    if _janitor_task:
        _janitor_task.cancel()
    for j in list(jobs.values()):
        b = j.get("bot")
        if b and not b.closed:
            try:
                await b.close()
            except Exception:
                pass
    if _runner:
        await _runner.cleanup()


async def run_forever():
    await start()
    try:
        await asyncio.Event().wait()
    finally:
        await stop()
