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
BOT_TTL = float(os.environ.get("RA7_BOT_TTL_HOURS", "6")) * 3600   # a personal bot is rebuilt after this long
LOGIN_GAP = float(os.environ.get("LOGIN_GAP_SECONDS", "3"))
CONTACT = os.environ.get("RA7_CONTACT", "jmt8f")
REGIONS = ("BD", "IND", "ID", "ME", "PK", "VN", "TH", "BR", "NA")

STAGES = ["generate", "login", "connect", "friend", "ready"]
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
    fwd = request.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else request.remote) or "?"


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
        "friend": j.get("friend"), "bot_uid": j.get("bot_uid"), "bot_name": j.get("bot_name"),
        "region": j["region"], "in_team": bool(bot and not bot.closed and bot.in_team),
        "playing": title, "expires_in": max(0, int(j["created"] + BOT_TTL - _now())),
    }


async def _keep_or_rebuild(token):
    j = jobs.get(token)
    if not j or j.get("manual_close") or j.get("state") == "closed":
        return
    if j.get("rebuilding"):
        return
    j["rebuilding"] = True
    try:
        old_bot = j.get("bot")
        if old_bot and not old_bot.closed:
            try:
                await old_bot.close()
            except Exception:
                pass
        j["bot"] = None
        j["state"] = "running"
        await asyncio.sleep(2)
        await _build(j)
    finally:
        j["rebuilding"] = False


async def _build(j):
    owner = j["owner"]
    region = j["region"]
    try:
        j["stage"], j["msg"] = "generate", "gen"
        loop = asyncio.get_running_loop()
        acc = await loop.run_in_executor(None, lambda: AccountGenerator.create_one(region=canonical_region(region), prefix="RA7"))
        if not acc or not acc.get("uid") or not acc.get("password"):
            raise RuntimeError("generate")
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

        j["stage"], j["msg"] = "connect", "connect"

        def _on_bot_close(_bot, _t=j["token"]):
            cur = jobs.get(_t)
            if not cur:
                return
            if cur.get("manual_close"):
                cur["state"] = "closed"
            elif cur.get("state") == "ready":
                asyncio.create_task(_keep_or_rebuild(_t))

        bot = SquadBot(login, on_close=_on_bot_close)
        await bot.connect()
        bot.persistent = True
        bot.quiet = False
        bot.command_hook = _make_hook(owner)
        j["bot"], j["bot_name"], j["bot_uid"] = bot, bot.name, str(bot.uid)

        j["stage"], j["msg"] = "friend", "friend"
        ok, code = await friend.send_friend_request(login, owner)
        j["friend"] = "sent" if ok else code

        j["stage"], j["state"], j["msg"] = "ready", "ready", "ready"
    except Exception as ex:
        log.warning("build failed (%s): %s", j.get("stage"), ex)
        j["state"], j["msg"] = "failed", f"fail_{j.get('stage')}"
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
    return web.FileResponse(os.path.join(BASE, "static", "index.html"))


async def h_create(request):
    try:
        body = await request.json()
    except Exception:
        return _json({"ok": False, "error": "bad_request"}, 400)
    uid = str(body.get("uid", "")).strip()
    region = str(body.get("region", "")).strip().upper()
    if not re.fullmatch(r"\d{6,12}", uid):
        return _json({"ok": False, "error": "bad_uid"})
    if region not in REGIONS:
        return _json({"ok": False, "error": "bad_region"})
    live = [j for j in jobs.values() if j["state"] in ("running", "ready")]
    if len(live) >= MAX_BOTS:
        return _json({"ok": False, "error": "busy"})
    for j in live:
        if j["owner"] == uid:
            return _json({"ok": True, "token": j["token"], "resumed": True})     # same player: reuse his bot
    # If the user previously closed or failed, allow creating a new bot immediately
    has_old_closed = any(j["owner"] == uid and j["state"] in ("closed", "failed") for j in jobs.values())
    ip = _client_ip(request)
    if not has_old_closed and len(_prune(ip)) >= PER_IP_DAILY:
        return _json({"ok": False, "error": "limit_ip"})
    if not has_old_closed and _now() - uid_last.get(uid, 0) < UID_COOLDOWN:
        return _json({"ok": False, "error": "limit_uid"})
    ip_hits.setdefault(ip, []).append(_now())
    uid_last[uid] = _now()
    token = secrets.token_urlsafe(18)
    j = {"token": token, "owner": uid, "region": region, "state": "running", "stage": "generate", "msg": "gen",
         "created": _now(), "bot": None, "friend": None, "bot_uid": None, "bot_name": None,
         "manual_close": False, "rebuilding": False}
    jobs[token] = j
    asyncio.create_task(_build(j))
    return _json({"ok": True, "token": token})


def _job(request, body=None):
    token = (body or {}).get("token") or request.query.get("token", "")
    return jobs.get(str(token))


async def h_status(request):
    j = _job(request)
    if not j:
        return _json({"ok": False, "error": "no_job"}, 404)
    return _json(_public(j))


async def _ctl(request, fn):
    try:
        body = await request.json()
    except Exception:
        return _json({"ok": False, "error": "bad_request"}, 400)
    j = _job(request, body)
    bot = j.get("bot") if j else None
    if not j or not bot or bot.closed:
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
        log.info("JOIN REQUEST: token=%s bot=%s code=%s in_team=%s closed=%s",
                 j.get("token"), j.get("bot_uid"), code, bot.in_team, bot.closed)
        if not (4 <= len(code) <= 12):
            return {"ok": False, "error": "bad_code", "detail": "كود الفريق يجب أن يكون بين 4 و 12 رقماً"}
        # إذا كان اتصال الأونلاين مغلقاً نعيد بناء البوت أولاً
        if not bot.online_w or bot.online_w.transport.is_closing():
            log.warning("JOIN: online connection closed for bot %s, rebuilding...", j.get("bot_uid"))
            asyncio.create_task(_keep_or_rebuild(j["token"]))
            return {"ok": False, "error": "reconnecting", "detail": "البوت يعيد الاتصال، انتظر 5 ثوانٍ وجرب مجدداً"}
        if bot.in_team:
            await bot.leave()
            await asyncio.sleep(1)
        ok = await bot.join(code)
        log.info("JOIN RESULT: bot=%s code=%s ok=%s", j.get("bot_uid"), code, ok)
        return {
            "ok": ok,
            "error": None if ok else "join_failed",
            "detail": None if ok else "لم يصل تأكيد الانضمام من سيرفر اللعبة"
        }
    return await _ctl(request, fn)


async def h_play(request):
    async def fn(j, bot, body):
        q = str(body.get("query", "")).strip()[:200]
        if not q:
            return {"ok": False, "error": "empty"}
        if not bot.in_team:
            return {"ok": False, "error": "not_in_squad"}
        await bot.handle_command("!play " + q, j["owner"])
        return {"ok": True}
    return await _ctl(request, fn)


async def h_action(request):
    async def fn(j, bot, body):
        act = str(body.get("action", ""))
        if act in ("stop", "resume", "status"):
            if not bot.in_team:
                return {"ok": False, "error": "not_in_squad"}
            await bot.handle_command("!" + act, j["owner"])
        elif act == "leave":
            await bot.leave()
        elif act == "remove":
            j["manual_close"] = True
            j["state"] = "closed"
            uid_last.pop(j.get("owner"), None)
            await bot.close()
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
            elif b and not b.closed and not j.get("manual_close") and now - j["created"] > BOT_TTL:
                j["created"] = now
                asyncio.create_task(_keep_or_rebuild(t))


def build_app():
    app = web.Application(client_max_size=64 * 1024)
    app.router.add_get("/", h_index)
    app.router.add_get("/health", h_health)
    app.router.add_post("/api/bot/create", h_create)
    app.router.add_get("/api/bot/status", h_status)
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
            j["manual_close"] = True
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
