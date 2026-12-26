# -*- coding: utf-8 -*-
"""
SquadBot: جلسة بوت داخل اللعبة
- اتصال الشات والأونلاين
- قراءة أوامر اللاعبين من شات الفريق (@ أو / أو !)
- تشغيل الصوت عبر VoicePlayer
- أوامر الرقص والفرق
"""
import asyncio
import contextvars
import json
import logging
import os
import re
import yt_cookies
import struct
import time

import messages as M
from proto import HELLXdecode_proto
from chat_proto import HELLXbuild_auth_startup, HELLXbuild_chat_auth, HELLXbuild_chat_message
from voice_player import VoicePlayer
from app_2 import build_ob55_online_auth, JoinSq_original, MahirAccepted
from xC4 import Emote_k, ExiT, OpEnSq, cHSq, SEnd_InV, xSEndMsg
try:
    from Pb2 import DEcwHisPErMsG_pb2
except Exception:
    DEcwHisPErMsG_pb2 = None

log = logging.getLogger("squad_bot")
_PRIVATE_REPLY_UID = contextvars.ContextVar("ra7_private_reply_uid", default=None)

ALONE_GRACE = int(os.environ.get("ALONE_GRACE_SECONDS", "45"))
WATCH_EVERY = 10
IDLE_LEAVE = int(os.environ.get("IDLE_LEAVE_MINUTES", "20")) * 60


def _walk_ints(o, out):
    if isinstance(o, dict):
        for v in o.values():
            _walk_ints(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk_ints(v, out)
    elif isinstance(o, int) and not isinstance(o, bool):
        out.append(o)


def _looks_like_uid(n):
    if not (100_000_000 <= n <= 99_999_999_999):
        return False
    if 1_500_000_000 <= n <= 2_100_000_000:
        return False
    if 900_000_000 <= n <= 910_000_000:
        return False
    return True


EMOTE_DELAY = 4.0

EVO_MAP = {
    "scarlet": 909039011, "tiger": 909042008, "woodpecker": 909042008,
    "dreamland": 909051003, "m60": 909051003, "xm8": 909000085,
    "devil": 909000090, "famas": 909000090, "booyahday": 909000098, "ump": 909000098,
    "m4a1": 909033001, "m4": 909033001, "mp40": 909040010, "100lvl": 909042007,
    "throne": 909000014, "heart": 909000045, "love": 909000045,
    "laugh": 909000002, "lol": 909000002, "ak": 909000063, "mp5": 909033002,
    "p90": 909049010, "groza": 909041005, "an94": 909035012, "scar": 909000068,
    "m1887": 909035007, "g18": 909038012, "thompson": 909038010,
    "parafal": 909045001, "namdam": 909037011,
}

HELP_TEXT = (
    "[00FFFF]🎵 أوامر الموسيقى  [00FF7F]| @jmt8f\n"
    "[FFD700]@play اسم أغنية  ← بحث وتشغيل\n"
    "[FFD700]@play رابط  ← تشغيل من رابط\n"
    "[FFD700]@search كلمات  ← عرض نتائج البحث\n"
    "[FFFFFF]@next / @previous  ← تنقل بين النتائج\n"
    "[FFFFFF]@select رقم  ← تشغيل نتيجة\n"
    "[00FF7F]@stop  ← إيقاف مؤقت\n"
    "[00FF7F]@resume  ← متابعة\n"
    "[00FF7F]@status  ← الأغنية الحالية\n"
    "[00FF7F]@sound 1-200  ← مستوى الصوت\n"
    "[FFD700]@dance اسم/رقم  ← رقصة\n"
    "[FFD700]@em  ← كل الرقصات\n"
    "[FFD700]@evo_list  ← أسماء الرقصات\n"
    "[00FFFF]@5 / @3 / @6  ← ينشئ فريق ويدعوك\n"
    "[FFD700]@kl ID  ← معلومات الرابطة والأعضاء\n"
    "[00FFFF]@msg كود_الفريق نص  ← إرسال رسالة ملونة 30 مرة داخل الفريق\n"
    "[FF0000]@leave  ← خروج البوت"
)

EVO_LIST_TEXT = (
    "[00FFFF]» EVO  [00FF7F]| @jmt8f «\n"
    "[FFD700]scarlet 909039011\n"
    "tiger , woodpecker 909042008\n"
    "dreamland , m60 909051003\n"
    "xm8 909000085 , devil , famas 909000090\n"
    "booyahday , ump 909000098\n"
    "m4a1 , m4 909033001 , mp40 909040010\n"
    "100lvl 909042007 , throne 909000014\n"
    "heart , love 909000045 , laugh , lol 909000002\n"
    "[00FFFF]@dance {name or id} [uid]"
)


def _load_emote_maps():
    base = os.path.dirname(os.path.abspath(__file__))
    evo, single = {}, {}
    try:
        with open(os.path.join(base, "emotes.json"), "r", encoding="utf-8") as f:
            evo = {int(i["Number"]): int(i["Id"]) for i in json.load(f)}
    except Exception as e:
        log.warning("emotes.json: %s", e)
    try:
        with open(os.path.join(base, "singele_emote.json"), "r", encoding="utf-8") as f:
            single = {str(i["Number"]): int(i["Id"]) for i in json.load(f)}
    except Exception as e:
        log.warning("singele_emote.json: %s", e)
    return evo, single


def _fmt(sec):
    sec = int(max(sec or 0, 0))
    return f"{sec // 60}:{sec % 60:02d}"


def _yt_oembed(url):
    """عنوان فيديو يوتيوب بدون كوكيز ولا yt-dlp (oEmbed). يرجع (title, author) أو None"""
    import urllib.request, urllib.parse
    try:
        q = urllib.parse.quote(url, safe="")
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?url={q}&format=json", timeout=8) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        return d.get("title") or "", d.get("author_name") or ""
    except Exception:
        return None


def _ytdl_search(query, n=1):
    """يرجع [{title,url,channel,duration,source}] — يوتيوب أولاً ثم SoundCloud (بدون كوكيز)"""
    import yt_dlp
    mode = os.environ.get("MUSIC_SOURCE", "auto").strip().lower()   # auto | youtube | soundcloud
    base = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True,
            "noplaylist": True, "socket_timeout": 15}
    ck = yt_cookies.cookie_file()
    if ck:
        base["cookiefile"] = ck
    if os.environ.get("YT_PROXY"):
        base["proxy"] = os.environ["YT_PROXY"]
    _ytdl_search.last_error = ""

    def run(expr, extra=None):
        opts = dict(base)
        opts.update(extra or {})
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(expr, download=False)

    def norm(entries, source):
        out = []
        for e in entries or []:
            if not e:
                continue
            url = e.get("webpage_url") or e.get("url") or (
                f"https://www.youtube.com/watch?v={e.get('id')}" if source == "youtube" and e.get("id") else "")
            if not url:
                continue
            out.append({"title": e.get("title") or "?", "url": url,
                        "channel": e.get("uploader") or e.get("channel") or "",
                        "duration": int(e.get("duration") or 0), "source": source})
        return out

    if query.startswith(("http://", "https://")):
        if "youtube.com" in query or "youtu.be" in query:
            t = _yt_oembed(query)
            if t and t[0]:
                return [{"title": t[0], "url": query, "channel": t[1], "duration": 0, "source": "youtube"}]
        try:
            info = run(query)
            return [{"title": info.get("title") or query, "url": info.get("webpage_url") or query,
                     "channel": info.get("uploader") or info.get("channel") or "",
                     "duration": int(info.get("duration") or 0), "source": "link"}]
        except Exception as e:
            log.warning("link info failed: %s", str(e)[:150])
            return [{"title": query[:60], "url": query, "channel": "", "duration": 0, "source": "link"}]

    out = []
    if mode in ("auto", "youtube"):
        try:
            info = run(f"ytsearch{n}:{query}")
            out = norm(info.get("entries"), "youtube")
            if not out:
                _ytdl_search.last_error = "YouTube returned no results"
        except Exception as e:
            _ytdl_search.last_error = str(e).replace("ERROR:", "").strip().splitlines()[-1][:70]
            log.warning("youtube search failed: %s", str(e)[:200])
    if not out and mode in ("auto", "soundcloud"):
        try:
            info = run(f"scsearch{n}:{query}")
            out = norm(info.get("entries"), "soundcloud")
        except Exception as e:
            _ytdl_search.last_error = _ytdl_search.last_error or str(e).replace("ERROR:", "").strip().splitlines()[-1][:70]
            log.warning("soundcloud search failed: %s", str(e)[:200])
    return out


_ytdl_search.last_error = ""


def load_all_emote_ids():
    ids, seen = [], set()
    base = os.path.dirname(os.path.abspath(__file__))
    for name in ("emotes.json", "singele_emote.json"):
        try:
            with open(os.path.join(base, name), "r", encoding="utf-8") as f:
                for item in json.load(f):
                    eid = int(item["Id"])
                    if eid not in seen:
                        seen.add(eid)
                        ids.append(eid)
        except Exception as e:
            log.warning("تعذر قراءة %s: %s", name, e)
    return ids


# الخط داخل اللعبة ما يعرض الإيموجي (يطلع مربعات) والرسائل الطويلة جداً ما توصل: ننظّف ونقسّم
_EMOJI_RE = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF\u23E9-\u23FF\uFE0F\u200d]")
CHAT_CHUNK_BYTES = int(os.environ.get("CHAT_CHUNK_BYTES", "200"))


def _clean_chat_text(msg):
    return re.sub(r"[ \t]{2,}", " ", _EMOJI_RE.sub("", str(msg))).replace(" \n", "\n").strip()


def _chunk_chat(msg, limit=None):
    """Split game-chat text into UTF-8-safe packets under the protocol limit.

    The previous implementation only split at newlines. A single long member
    row could therefore exceed CHAT_CHUNK_BYTES and be rejected by the game.
    This version also splits long lines at word boundaries, then at Unicode
    character boundaries only when one token itself is too long.
    """
    try:
        limit = int(limit or CHAT_CHUNK_BYTES)
    except (TypeError, ValueError):
        limit = 200
    # Keep a conservative hard ceiling even if an environment override is too high.
    limit = max(32, min(limit, 200))

    chunks, cur = [], ""

    def size(value):
        return len(value.encode("utf-8"))

    def flush():
        nonlocal cur
        if cur.strip():
            chunks.append(cur)
        cur = ""

    for line_no, line in enumerate(str(msg).split("\n")):
        if line_no:
            if cur and size(cur + "\n") <= limit:
                cur += "\n"
            else:
                flush()

        # Keep spaces between words, but never let one long row bypass the cap.
        for token in re.findall(r"\S+|\s+", line):
            if not cur and token.isspace():
                continue
            candidate = cur + token
            if size(candidate) <= limit:
                cur = candidate
                continue

            if cur:
                flush()

            if size(token) <= limit:
                cur = token.lstrip()
                continue

            # A single long word/UID/name: split by Unicode code point, not bytes.
            piece = ""
            for char in token:
                if piece and size(piece + char) > limit:
                    chunks.append(piece)
                    piece = char
                else:
                    piece += char
            cur = piece

    flush()
    return [part for part in chunks if part.strip()]



class SquadBot:
    def __init__(self, login, on_close=None, on_joined=None):
        self.login = login
        self.uid = int(login["bot_uid"])
        self.token = login["token"]
        self.key, self.iv = login["key"], login["iv"]
        self.ts = int(login["timestamp"])
        self.region = (login.get("region") or "ME")
        self.name = login.get("account_name") or "Bot"
        self.on_close = on_close
        self.on_joined = on_joined

        self.online_r = self.online_w = None
        self.chat_r = self.chat_w = None
        self._chat_buf = bytearray()
        self._chat_read_task = None
        self._chat_keep_task = None
        self._chat_ts = 0.0
        self._online_buf = bytearray()
        self._tasks = []
        self.closed = False

        self.persistent = False
        self._last_invite = None
        self.owner_uid = None
        self.private_owner_uid = None
        self.voice_region_id = None
        self.chat_region_id = None
        self._joined = asyncio.Event()

        self.voice = None
        self._search_results = []
        self.command_hook = None
        self.quiet = False
        self._others = {}
        self._roster_sigs = set()
        self._alone_since = None
        self._last_activity = time.time()
        self._watch_task = None
        self._search_query = ""
        self._search_page = 0
        self._em_task = None

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self._tasks.append(t)
        return t

    async def connect(self):
        r = self.login
        if not await self._open_chat():
            raise ConnectionError("chat connection rejected by server")

        auth, _ = build_ob55_online_auth(self.uid, self.token, self.ts, self.key, self.iv)
        self.online_r, self.online_w = await asyncio.wait_for(
            asyncio.open_connection(r["online_ip"], int(r["online_port"])), 10)
        self.online_w.write(auth)
        await self.online_w.drain()
        self._spawn(self._online_read_loop())
        self._spawn(self._keepalive(self.online_w))

        self.voice = VoicePlayer(
            str(self.uid),
            region_prefix=self.region.upper(),
            ext_region=self.region.lower()[:2],
            send_chat=self.say,
        )
        self.voice.configure(r.get("login_data_raw"), self.region)

    async def _keepalive(self, writer):
        try:
            while not self.closed and not writer.transport.is_closing():
                await asyncio.sleep(5)
                try:
                    writer.write(bytes.fromhex("0201"))
                    await writer.drain()
                except Exception:
                    break
        except asyncio.CancelledError:
            pass

    async def _open_chat(self):
        """يفتح اتصال الشات. يجرّب صيغة المصادقة الأصلية ثم البديلة، ويعتمد الأولى اللي ما يقفل السيرفر اتصالها.
        تقدر تفرض صيغة بالمتغير CHAT_STARTUP=orig أو alt."""
        r = self.login
        forced = os.environ.get("CHAT_STARTUP", "").strip().lower()
        variants = [forced] if forced in ("orig", "alt") else ["orig", "alt"]
        self._chat_opening = True
        try:
            return await self._open_chat_variants(r, variants)
        finally:
            self._chat_opening = False

    async def _open_chat_variants(self, r, variants):
        for v in variants:
            for t in (getattr(self, "_chat_read_task", None), getattr(self, "_chat_keep_task", None)):
                if t and not t.done():
                    t.cancel()
            try:
                if getattr(self, "chat_w", None):
                    self.chat_w.close()
            except Exception:
                pass
            try:
                self.chat_r, self.chat_w = await asyncio.wait_for(
                    asyncio.open_connection(r["chat_ip"], int(r["chat_port"])), 10)
            except Exception as e:
                log.warning("CHAT_CONNECT failed (%s): %s", v, e)
                continue
            self._chat_buf = bytearray()
            self._chat_eof = False
            self._chat_rx = 0
            self.chat_w.write(bytes.fromhex(
                HELLXbuild_auth_startup(self.uid, self.token, self.ts, self.key, self.iv, variant=v)))
            await self.chat_w.drain()
            self._chat_read_task = self._spawn(self._chat_read_loop())
            self._chat_keep_task = self._spawn(self._keepalive(self.chat_w))
            self._chat_ts = time.time()
            await asyncio.sleep(2.5)
            if self._chat_eof or self.chat_w.is_closing():
                log.warning("CHAT_STARTUP variant=%s REJECTED (server closed the socket)", v)
                continue
            self._chat_variant = v
            log.info("CHAT_STARTUP variant=%s accepted (rx_frames=%s)", v, self._chat_rx)
            return True
        return False

    async def _reconnect_chat(self):
        ok = await self._open_chat()
        log.info("chat reconnected ok=%s", ok)
        return ok

    async def _send_chat_auth(self):
        """ينضم لغرفة شات الفريق: المفتاح هو UID قائد الفريق (owner) مو UID البوت"""
        owner = self.owner_uid or self.uid
        try:
            self.chat_w.write(HELLXbuild_chat_auth(owner, str(self.chat_region_id), self.key, self.iv))
            await self.chat_w.drain()
            log.info("CHAT_AUTH sent owner=%s region_id=%s", owner, self.chat_region_id)
            return True
        except Exception as e:
            log.warning("chat auth failed: %s", e)
            return False

    async def _chat_recover(self):
        """الشات انقطع (السيرفر أغلقه): نعيد الاتصال وننضم لغرفة الفريق من جديد"""
        if getattr(self, "_chat_recovering", False) or self.closed:
            return
        self._chat_recovering = True
        try:
            await asyncio.sleep(1)
            if await self._reconnect_chat() and self.in_team:
                await self._send_chat_auth()
        except Exception as e:
            log.warning("chat recover failed: %s", e)
        finally:
            self._chat_recovering = False

    async def join(self, team_code, timeout=12):
        self._joined.clear()
        self.online_w.write(await JoinSq_original(str(team_code), self.key, self.iv))
        await self.online_w.drain()
        try:
            await asyncio.wait_for(self._joined.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            log.warning(
                "join team %s timed out (bot %s, online_closing=%s)",
                team_code,
                self.uid,
                self.online_w.transport.is_closing() if self.online_w else None,
            )
            return False

    async def _on_joined(self, f5):
        self.voice_region_id = int(f5.get("17"))
        self.chat_region_id = int(self.voice_region_id / 256 + 0.5) * 256
        try:
            self.owner_uid = int(f5.get("1", self.uid))
        except Exception:
            self.owner_uid = self.uid
        self._others = {}
        self._alone_since = None
        self._last_activity = time.time()
        if self.owner_uid and self.owner_uid != self.uid:
            self._others[self.owner_uid] = time.time()
        if not self.quiet and (not self._watch_task or self._watch_task.done()):
            self._watch_task = self._spawn(self._watch_loop())
        self._joined.set()
        if self.on_joined:
            try:
                self.on_joined()
            except Exception:
                pass
        if not self.quiet and time.time() - self._chat_ts > 300:
            try:
                await self._reconnect_chat()
            except Exception as e:
                log.warning("chat reconnect failed: %s", e)
        await self._send_chat_auth()
        if self.quiet:
            return
        if self.voice:
            self.voice.stop()
            self.voice.voice_region_id = None
            self.voice.start(self.voice_region_id)
        await asyncio.sleep(2.5)
        if not self.chat_w or self.chat_w.is_closing():
            log.error("WELCOME_NOT_SENT: chat writer is unavailable (uid=%s)", self.uid)
            return
        sent = False
        for attempt in range(1, 4):
            sent = await self._say_squad(M.t("help"))
            log.info("WELCOME_SEND attempt=%s queued=%s uid=%s", attempt, sent, self.uid)
            if sent:
                break
            await asyncio.sleep(2)
        if not sent:
            log.error("WELCOME_NOT_SENT: all send attempts failed (uid=%s)", self.uid)

    async def leave(self):
        try:
            self.online_w.write(await ExiT(None, self.key, self.iv))
            await self.online_w.drain()
        except Exception:
            pass
        self._reset_team()

    def _reset_team(self):
        if self._watch_task and not self._watch_task.done() and self._watch_task is not asyncio.current_task():
            self._watch_task.cancel()
        self._watch_task = None
        self._alone_since = None
        if self._em_task and not self._em_task.done():
            self._em_task.cancel()
        if self.voice:
            self.voice.stop()
        self.voice_region_id = self.chat_region_id = self.owner_uid = None
        self._last_invite = None
        self._joined.clear()

    @property
    def in_team(self):
        return bool(self.voice_region_id)

    async def _online_read_loop(self):
        try:
            while True:
                data = await self.online_r.read(16384)
                if not data:
                    break
                self._online_buf.extend(data)
                await self._drain_frames(self._online_buf, self._on_online_packet)
        except asyncio.CancelledError:
            return
        except Exception as e:
            log.warning("online loop: %s", e)
        await self.close()

    async def _chat_read_loop(self):
        try:
            while True:
                data = await self.chat_r.read(16384)
                if not data:
                    break
                self._chat_rx = getattr(self, "_chat_rx", 0) + 1
                if self._chat_rx <= 5:
                    log.info("CHAT_RAW #%s len=%s head=%s", self._chat_rx, len(data), data[:12].hex())
                if data.hex().startswith("120000"):
                    asyncio.create_task(self._on_whisper(data))
                self._chat_buf.extend(data)
                await self._drain_frames(self._chat_buf, self._on_chat_packet)
        except asyncio.CancelledError:
            return
        except Exception as e:
            log.warning("chat loop: %s", e)
        self._chat_eof = True
        if (not self.closed and not getattr(self, "_chat_opening", False)
                and asyncio.current_task() is getattr(self, "_chat_read_task", None)):
            log.warning("CHAT_SOCKET_CLOSED by server -> reconnecting")
            asyncio.create_task(self._chat_recover())

    @staticmethod
    async def _drain_frames(buf, handler):
        pos = 0
        while len(buf) - pos >= 5:
            length = struct.unpack(">I", buf[pos + 1:pos + 5])[0]
            if 0 < length < 200000:
                if pos + 5 + length > len(buf):
                    break
                payload = bytes(buf[pos + 5:pos + 5 + length])
                try:
                    pd = HELLXdecode_proto(payload)
                    if pd:
                        await handler(pd)
                except Exception as e:
                    log.warning("packet error: %s", e)
                pos += 5 + length
            else:
                pos += 1
        if pos:
            del buf[:pos]

    async def _on_online_packet(self, pd):
        f5 = pd.get("5")
        if not isinstance(f5, dict):
            return
        code = f5.get("8")
        if isinstance(code, str) and "_" in code and code != self._last_invite and self.persistent and not self.in_team:
            self._last_invite = code
            try:
                owner = int(f5.get("1", self.uid))
                self.online_w.write(await MahirAccepted(owner, code, self.key, self.iv, self.region))
                await self.online_w.drain()
                log.info("invite accepted code=%s", code)
            except Exception as e:
                log.warning("accept invite failed: %s", e)
        if self.in_team:
            self._track_roster(f5)
        if not self.voice_region_id and f5.get("17"):
            await self._on_joined(f5)

    def _track_roster(self, f5):
        nums = []
        _walk_ints(f5, nums)
        others = {n for n in nums if _looks_like_uid(n) and n != self.uid}
        sig = tuple(sorted(str(k) for k in f5.keys()))
        now = time.time()
        if others:
            for n in others:
                self._others[n] = now
            self._roster_sigs.add(sig)
            self._alone_since = None
            self._last_activity = now
        elif sig in self._roster_sigs and self._alone_since is None:
            self._alone_since = now
            log.info("team roster has no one else (alone?) sig=%s", sig)

    def _is_playing(self):
        try:
            t = self.voice._udp_task
            return bool(t and not t.done())
        except Exception:
            return False

    async def _leave_team(self, reason):
        log.info("leaving team (%s)", reason)
        if self.persistent:
            await self.leave()
        else:
            await self.close()

    async def _watch_loop(self):
        try:
            while not self.closed and self.in_team:
                await asyncio.sleep(WATCH_EVERY)
                now = time.time()
                if self._alone_since and now - self._alone_since >= ALONE_GRACE:
                    await self._leave_team("alone")
                    return
                if IDLE_LEAVE and now - self._last_activity >= IDLE_LEAVE and not self._is_playing():
                    await self.say(M.t("idle_leave"))
                    await self._leave_team("idle")
                    return
        except asyncio.CancelledError:
            return

    async def _private_reply(self, uid, text):
        try:
            if not self.chat_w or self.chat_w.transport.is_closing():
                return False
            parts = _chunk_chat(_clean_chat_text(text))
            for index, part in enumerate(parts):
                pkt = await xSEndMsg(part, 2, int(uid), int(uid), self.key, self.iv)
                self.chat_w.write(pkt)
                await self.chat_w.drain()
                if index + 1 < len(parts):
                    await asyncio.sleep(0.35)
            return True
        except Exception as e:
            log.warning("private reply failed: %s", e)
            return False

    async def _on_whisper(self, data):
        if DEcwHisPErMsG_pb2 is None:
            return
        try:
            proto = DEcwHisPErMsG_pb2.DecodeWhisper()
            proto.ParseFromString(bytes.fromhex(data.hex()[10:]))
            uid, ctype, msg = proto.Data.uid, proto.Data.chat_type, proto.Data.msg.strip()
        except Exception:
            return
        if ctype in (0, 1) or not msg or str(uid) == str(self.uid):
            return
        # Only the UID entered on the website can control this bot through friend DM.
        if not self.private_owner_uid or str(uid) != str(self.private_owner_uid):
            log.info("private command ignored from non-owner friend uid=%s", uid)
            return
        log.info("private [%s]: %s", uid, msg)
        if msg.lower().startswith("ra7 "):
            msg = msg[4:].strip() or "help"
        cmd = msg.lower().split()[0]
        if cmd[:1] in ("/", "!", "@"):
            cmd = cmd[1:]
        if self.command_hook:
            try:
                if await self.command_hook(self, cmd, msg.split()[1:], uid, True):
                    return
            except Exception as e:
                log.warning("command hook error (private): %s", e)
        # Private friend chat accepts the same @commands as squad chat.
        # Replies from handle_command are routed back to this friend, not to the squad.
        if msg[:1] not in ("@", "!", "/") and not msg.lower().startswith("ra7 "):
            await self._private_reply(uid, M.t("private_help"))
            return
        token = _PRIVATE_REPLY_UID.set(str(uid))
        try:
            await self.handle_command(msg, str(uid))
        finally:
            _PRIVATE_REPLY_UID.reset(token)

    async def _on_chat_packet(self, pd):
        f5 = pd.get("5")
        if not isinstance(f5, dict):
            return
        sender = str(f5.get("1", ""))
        message = f5.get("4", "")
        msg_type = str(f5.get("3", 0))
        if not isinstance(message, str) or not message.strip():
            return
        if sender == str(self.uid) or not self.in_team:
            return
        log.info("CHAT_TEXT_RECEIVED type=%s sender=%s text=%r", msg_type, sender, message[:160])
        name = ""
        f9 = f5.get("9")
        if isinstance(f9, dict):
            name = str(f9.get("1", ""))
        log.info("[%s|%s]: %s", name, sender, message)
        if sender.isdigit():
            self._others[int(sender)] = time.time()
        self._alone_since = None
        self._last_activity = time.time()
        asyncio.create_task(self.handle_command(message.strip(), sender))

    async def _say_squad(self, message):
        if not self.chat_w or self.chat_w.transport.is_closing():
            log.warning("say(): chat connection is closed, message dropped")
            return False
        try:
            owner = self.owner_uid or self.uid
            parts = _chunk_chat(_clean_chat_text(message))
            for n, part in enumerate(parts):
                pkt = await HELLXbuild_chat_message(
                    self.uid, owner, part, int(time.time()), self.key, self.iv, name=self.name
                )
                self.chat_w.write(pkt)
                await self.chat_w.drain()
                if n + 1 < len(parts):
                    await asyncio.sleep(0.45)
            return True
        except Exception as e:
            log.warning("send failed: %s", e)
            return False

    async def say(self, message):
        private_uid = _PRIVATE_REPLY_UID.get()
        if private_uid:
            return await self._private_reply(private_uid, message)
        return await self._say_squad(message)

    async def handle_command(self, message, sender_uid=None):
        msg = str(message or "").strip()
        if not msg:
            return
        if msg.lower().startswith("ra7 "):
            msg = msg[4:].strip()
        raw_parts = msg.split()
        head = raw_parts[0].strip()
        if head.startswith(("/", "!", "@")):
            head = head[1:]
        if "@" in head:
            head = head.split("@", 1)[0]
        if not head:
            return
        cmd = "@" + head.lower()
        args = raw_parts[1:]
        log.info("COMMAND_PARSED cmd=%s args=%s sender=%s", cmd, args[:5], sender_uid)
        if self.command_hook:
            try:
                if await self.command_hook(self, cmd[1:], args, sender_uid, False):
                    return
            except Exception as e:
                log.warning("command hook error: %s", e)
        try:
            if cmd == "@help":
                await self.say(M.t("help"))
            elif cmd == "@kl":
                if not args:
                    await self.say("[FF4444]اكتب الأمر هكذا: [FFD700]@kl 3585736637")
                    return
                from clan_features import fetch_clan_info, format_clan_report
                await self.say("[00FFFF]🔎 جاري جلب معلومات الرابطة...")
                result = await fetch_clan_info(self, args[0])
                if not result.get("ok"):
                    await self.say("[FF4444]تعذر جلب معلومات الرابطة: [FFFFFF]" + str(result.get("error", "unknown")))
                    return
                await self.say(format_clan_report(result))
            elif cmd == "@msg":
                # Example: @msg 123456789 RA7 TOP {name}
                if len(raw_parts) < 3 or not raw_parts[1].isdigit():
                    await self.say("[FF4444]الاستخدام: [FFD700]@msg كود_الفريق نص_الرسالة")
                    return
                team_code = raw_parts[1]
                message_text = " ".join(raw_parts[2:]).strip()
                if not message_text:
                    await self.say("[FF4444]اكتب نص الرسالة بعد كود الفريق.")
                    return
                message_text = (message_text
                                .replace("{name}", str(self.name or "RA7 BOT"))
                                .replace("{uid}", str(self.uid)))
                if len(message_text.encode("utf-8")) > 180:
                    await self.say("[FF4444]الرسالة طويلة جداً. اختصرها حتى لا تتجاوز حد الشات.")
                    return
                await self.say("[00FFFF]✦ RA7 TOP | جاري دخول الفريق لإرسال رسالتك...")
                joined = await self._join_team_code(team_code, attempts=2, wait=6.0)
                if not joined:
                    await self.say("[FF4444]تعذر دخول الفريق. تحقق من الكود وأن الفريق مفتوح.")
                    return
                colors = ("FFD700", "00FFFF", "00FF7F", "FF66CC", "FF8C00", "FFFFFF")
                sent = 0
                try:
                    await asyncio.sleep(0.7)
                    for i in range(30):
                        colored = f"[b][c][{colors[i % len(colors)]}]{message_text}"
                        if not await self._say_squad(colored):
                            break
                        sent += 1
                        await asyncio.sleep(0.5)
                finally:
                    try:
                        await self._send_online(await ExiT(None, self.key, self.iv))
                    except Exception as leave_error:
                        log.warning("msg command leave failed: %s", leave_error)
                await self.say(f"[00FF7F]✦ اكتمل إرسال {sent}/30 رسالة ملونة.")
            elif cmd in ("@info", "@bio", "@check"):
                if not args or not args[0].isdigit():
                    await self.say(f"[FF4444]طريقة الاستخدام: [FFD700]{cmd} UID")
                    return
                from player_features import player_info, player_bio, player_check
                await self.say("[00FFFF]✦ RA7 TOP | جاري جلب بيانات اللاعب...")
                if cmd == "@info":
                    reply = await player_info(args[0])
                elif cmd == "@bio":
                    reply = await player_bio(args[0])
                else:
                    reply = await player_check(args[0])
                await self.say(reply)
            elif cmd == "@play":
                if not args:
                    await self.say(M.t("play_usage"))
                    return
                if args[-1].lower() in ("on", "off"):
                    args = args[:-1]
                await self._play_query(" ".join(args))
            elif cmd in ("@3", "@5", "@6"):
                if not sender_uid or not str(sender_uid).isdigit():
                    await self.say(M.t("no_id"))
                    return
                await self.say(M.t("team_creating", size=cmd[1:]))
                await self.make_team(int(cmd[1:]), int(sender_uid))
            elif cmd == "@search":
                if not args:
                    await self.say(M.t("usage_search"))
                    return
                await self._do_search(" ".join(args))
            elif cmd == "@next":
                if not self._search_results:
                    await self.say(M.t("no_results_yet"))
                elif self._search_page >= len(self._search_results) - 1:
                    await self.say(M.t("last_result"))
                else:
                    self._search_page += 1
                    await self._show_search_page()
            elif cmd in ("@previous", "@prev"):
                if not self._search_results:
                    await self.say(M.t("no_results_yet"))
                elif self._search_page <= 0:
                    await self.say(M.t("first_result"))
                else:
                    self._search_page -= 1
                    await self._show_search_page()
            elif cmd == "@select":
                if not args or not args[0].isdigit():
                    await self.say(M.t("usage_select"))
                    return
                idx = int(args[0]) - 1
                if not self._search_results or not (0 <= idx < len(self._search_results)):
                    await self.say(M.t("invalid_selection"))
                    return
                await self._play_item(self._search_results[idx])
            elif cmd == "@sound":
                if not args or not args[0].isdigit() or not (1 <= int(args[0]) <= 200):
                    await self.say(M.t("usage_sound"))
                    return
                self.voice._volume = int(args[0])
                await self.say(M.t("volume", volume=args[0]))
            elif cmd == "@stop":
                await self._stop()
            elif cmd == "@resume":
                await self._resume()
            elif cmd == "@status":
                await self._status()
            elif cmd == "@evo_list":
                await self.say(EVO_LIST_TEXT)
            elif cmd == "@dance":
                await self._dance(args, sender_uid)
            elif cmd == "@em":
                await self._start_em(args, sender_uid)
            elif cmd == "@leave":
                await self.say(M.t("bye"))
                await asyncio.sleep(1)
                if self.persistent:
                    await self.leave()
                else:
                    await self.close()
        except Exception as e:
            log.warning("command error [%s]: %s", message[:20], e)
            await self.say(M.t("error_generic"))

    async def _play_query(self, query):
        loop = asyncio.get_running_loop()
        await self.say(M.t("searching", query=query[:40]))
        results = await loop.run_in_executor(None, _ytdl_search, query, 1)
        if not results:
            why = getattr(_ytdl_search, "last_error", "")
            await self.say(M.t("not_found") + (f"\n[FF9900]{why}" if why else ""))
            return
        await self._play_item(results[0])

    async def _play_item(self, item):
        v = self.voice
        v._track_title = item["title"]
        v._track_channel = item.get("channel", "")
        await self.say(M.t("found_loading", title=item["title"][:50]))
        asyncio.create_task(self._play_voice(item["url"]))

    async def _play_voice(self, url):
        try:
            await self.voice.play(url)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.warning("voice play failed: %s", e)
            await self.say(M.t("play_failed"))

    async def _do_search(self, query):
        loop = asyncio.get_running_loop()
        self._search_query = query
        self._search_results = await loop.run_in_executor(None, _ytdl_search, query, 10)
        self._search_page = 0
        if not self._search_results:
            why = getattr(_ytdl_search, "last_error", "")
            await self.say(M.t("search_none") + (f"\n[FF9900]{why}" if why else ""))
            return
        await self._show_search_page()

    async def _show_search_page(self):
        i = self._search_page
        r = self._search_results[i]
        await self.say(M.t(
            "search_page",
            i=i + 1,
            n=len(self._search_results),
            title=r["title"][:55],
            channel=r.get("channel", "")[:30],
            duration=_fmt(r.get("duration")),
        ))

    async def _stop(self):
        v = self.voice
        playing = v._udp_task and not v._udp_task.done()
        if self._em_task and not self._em_task.done():
            self._em_task.cancel()
            if not playing:
                await self.say(M.t("dance_stopped"))
        if playing:
            v._udp_task.cancel()
            for t in (v._progress_task, v._lyrics_task):
                if t and not t.done():
                    t.cancel()
            v._stopped_frame = v._track_current_frame
            await self.say(M.t(
                "stopped",
                pos=_fmt(v._stopped_frame * 0.02),
                total=_fmt(v._track_total_frames * 0.02),
                title=v._track_title,
            ))
        elif not (self._em_task and not self._em_task.done()):
            await self.say(M.t("nothing_playing"))

    async def _resume(self):
        v = self.voice
        if v._current_ogg and v._voice_ip:
            await self.say(M.t("resumed", title=v._track_title))
            v._udp_task = asyncio.create_task(v._voice_udp_loop(
                v._voice_ip, v._voice_port, ogg_data=v._current_ogg,
                start_frame=getattr(v, "_stopped_frame", 0),
            ))
            if v._progress_task and not v._progress_task.done():
                v._progress_task.cancel()
            v._progress_task = asyncio.create_task(v._auto_progress_loop())
        else:
            await self.say(M.t("nothing_to_resume"))

    async def _status(self):
        v = self.voice
        if v._track_title and v._track_total_frames > 0:
            frac = min(v._track_current_frame / v._track_total_frames, 1.0)
            filled = int(18 * frac)
            bar = "[00FFFF]" + "▓" * filled + "[FFFFFF]" + "░" * (18 - filled)
            playing = v._udp_task and not v._udp_task.done()
            await self.say(
                f"{'[00FF7F]▶' if playing else '[FF0000]⏸'} [FFD700]{v._track_title[:40]}\n"
                f"{bar}\n[FFFFFF]{_fmt(v._track_current_frame * 0.02)} / {_fmt(v._track_total_frames * 0.02)}"
                f"  [00FFFF]Vol:{v._volume}% | @jmt8f"
            )
        else:
            await self.say(M.t("no_music"))

    def _resolve_emote(self, token):
        t = token.lower()
        if t in EVO_MAP:
            return EVO_MAP[t]
        return int(t) if t.isdigit() else None

    async def _dance(self, args, sender_uid):
        if not args:
            await self.say(M.t("usage_dance"))
            return
        eid = self._resolve_emote(args[0])
        if eid is None:
            await self.say(M.t("dance_unknown", name=args[0]))
            return
        target = int(args[1]) if len(args) > 1 and args[1].isdigit() else int(sender_uid or self.owner_uid or self.uid)
        self.online_w.write(await Emote_k(target, eid, self.key, self.iv, self.region))
        await self.online_w.drain()
        await self.say(M.t("dance_sent"))

    async def _start_em(self, args, sender_uid):
        if self._em_task and not self._em_task.done():
            await self.say(M.t("dance_busy"))
            return
        extra = [int(a) for a in args if a.isdigit()]
        if extra:
            targets = extra
        else:
            targets = []
            for t in (sender_uid, self.owner_uid):
                if t and int(t) != self.uid and int(t) not in targets:
                    targets.append(int(t))
        emotes = load_all_emote_ids()
        if not targets or not emotes:
            await self.say(M.t("dance_none"))
            return
        await self.say(M.t("dance_started", players=len(targets), count=len(emotes)))
        self._em_task = asyncio.create_task(self._em_loop(targets, emotes))

    async def _em_loop(self, targets, emotes):
        try:
            for eid in emotes:
                for t in targets:
                    self.online_w.write(await Emote_k(t, eid, self.key, self.iv, self.region))
                    await self.online_w.drain()
                    await asyncio.sleep(0.15)
                await asyncio.sleep(EMOTE_DELAY)
            await self.say(M.t("dance_done"))
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.warning("em loop: %s", e)

    async def _send_online(self, pkt):
        self.online_w.write(pkt)
        await self.online_w.drain()

    async def make_team(self, size, target_uid):
        key, iv, region = self.key, self.iv, self.region
        try:
            if size != 3:
                await self._send_online(await ExiT(target_uid, key, iv))
                await asyncio.sleep(0.3)
            await self._send_online(await OpEnSq(key, iv, region))
            await asyncio.sleep(0.3)
            await self._send_online(await cHSq(size, target_uid, key, iv, region))
            await asyncio.sleep(0.3)
            await self._send_online(await SEnd_InV(size, target_uid, key, iv, region))
            await asyncio.sleep(3.5)
            await self._send_online(await ExiT(None, key, iv))
            self._reset_team()
            return True, f"تم إرسال دعوة فريق {size} لاعبين إلى {target_uid} | @jmt8f"
        except Exception as e:
            log.warning("make_team failed: %s", e)
            return False, f"خطأ: {e}"

    async def _join_team_code(self, team_code, attempts=3, wait=6.0):
        for i in range(attempts):
            self._reset_team()
            await self._send_online(await JoinSq_original(str(team_code), self.key, self.iv))
            try:
                await asyncio.wait_for(self._joined.wait(), wait)
                return True
            except asyncio.TimeoutError:
                log.warning("join team %s: no confirmation (attempt %d/%d)", team_code, i + 1, attempts)
                try:
                    await self._send_online(await ExiT(None, self.key, self.iv))
                except Exception:
                    pass
                await asyncio.sleep(1.0)
        return False

    async def dance_uids(self, team_code, uids, number, evo=False):
        evo_map, single_map = _load_emote_maps()
        number = str(number)
        if evo:
            if not number.isdigit() or int(number) not in evo_map:
                return False, f"رقم رقصة الإيفو '{number}' غير موجود"
            emote_id = evo_map[int(number)]
        else:
            if number not in single_map:
                return False, f"رقم الرقصة '{number}' غير موجود"
            emote_id = single_map[number]
        key, iv, region = self.key, self.iv, self.region
        try:
            if not await self._join_team_code(team_code):
                return False, "ما قدرت أنضم للفريق، تأكد من الكود وإن الفريق مفتوح"
            await asyncio.sleep(0.7)
            sc = 0
            for t in uids:
                try:
                    await self._send_online(await Emote_k(int(t), int(emote_id), key, iv, region))
                    sc += 1
                    await asyncio.sleep(0.15)
                except Exception:
                    pass
            await asyncio.sleep(0.5)
            await self._send_online(await ExiT(None, key, iv))
            self._reset_team()
            kind = "إيفو " if evo else ""
            return True, f"تم إرسال رقصة {kind}{number} إلى {sc} لاعب في الفريق {team_code} | @jmt8f"
        except Exception as e:
            log.warning("dance_uids failed: %s", e)
            return False, f"خطأ: {e}"

    async def evos_loop(self, team_code, uid, delay=4.0, on_round=None):
        evo_map, single_map = _load_emote_maps()
        ids, seen = [], set()
        singles = sorted(single_map, key=lambda x: int(x) if x.isdigit() else 0)
        for eid in [evo_map[k] for k in sorted(evo_map)] + [single_map[k] for k in singles]:
            if eid not in seen:
                seen.add(eid)
                ids.append(eid)
        if not ids:
            return False, "ما لقيت ملفات الرقصات (emotes.json / singele_emote.json)"
        key, iv, region = self.key, self.iv, self.region
        if not await self._join_team_code(team_code):
            return False, "ما قدرت أنضم للفريق، تأكد من الكود وإن الفريق مفتوح"
        await asyncio.sleep(1.0)
        rounds = 0
        try:
            while not self.closed:
                for eid in ids:
                    if self.closed:
                        break
                    try:
                        await self._send_online(await Emote_k(int(uid), int(eid), key, iv, region))
                    except (ConnectionError, OSError, AttributeError) as e:
                        log.warning("evos: connection lost: %s", e)
                        self.closed = True
                        break
                    except Exception as e:
                        log.warning("evos: emote %s failed: %s", eid, e)
                    await asyncio.sleep(delay)
                rounds += 1
                if on_round:
                    try:
                        await on_round(rounds, len(ids))
                    except Exception:
                        pass
        finally:
            try:
                if not self.closed:
                    await self._send_online(await ExiT(None, key, iv))
            except Exception:
                pass
            self._reset_team()
        return True, "انتهت"

    async def close(self):
        if self.closed:
            return
        self.closed = True
        self._reset_team()
        for w in (self.online_w, self.chat_w):
            if w:
                try:
                    if w is self.online_w and not w.transport.is_closing():
                        w.write(await ExiT(None, self.key, self.iv))
                        await w.drain()
                except Exception:
                    pass
                try:
                    w.close()
                except Exception:
                    pass
        me = asyncio.current_task()
        for t in self._tasks:
            if t is not me and not t.done():
                t.cancel()
        if self.on_close:
            try:
                self.on_close(self)
            except Exception:
                pass
