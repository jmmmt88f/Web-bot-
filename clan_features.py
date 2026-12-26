# -*- coding: utf-8 -*-
"""Clan lookup and join-request helpers for the live RA7 MUSIC bot."""
import time
import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import infoClan_pb2

AES_KEY = b'4>!?DMF*4U+:T$.4'
AES_IV = b'tru1*eN!tIC.b}j~'
HEADERS_BASE = {
    "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
    "Content-Type": "application/x-www-form-urlencoded",
    "X-Unity-Version": "2018.4.12f1", "X-GA": "v1 1",
}


def _region_url(region, server_url=None):
    reg = str(region or "ME").upper()
    u = str(server_url or "").strip().rstrip("/")
    if reg == "IND" and (not u or "ppmainecoonghj.com" in u or "client.ind.freefiremobile.com" in u):
        return "https://clientbp.freefireind.in"
    if reg in ("BR", "US", "NA", "SAC") and (not u or "ppmainecoonghj.com" in u):
        return "https://client.us.freefiremobile.com"
    return u or "https://clientbp.ppmainecoonghj.com"


def _encrypt(raw):
    return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(raw, AES.block_size))


def _varint(n):
    n = int(n)
    out = bytearray()
    while n > 0x7f:
        out.append((n & 0x7f) | 0x80)
        n >>= 7
    out.append(n & 0x7f)
    return bytes(out)


def _headers(token, base_url, timestamp, release="OB56"):
    host = base_url.replace("https://", "").replace("http://", "").split("/")[0]
    h = dict(HEADERS_BASE)
    h.update({"Authorization": f"Bearer {token}", "X-GA-SV": str(int(timestamp or time.time())),
              "ReleaseVersion": release, "Host": host})
    return h


def _parse_info(raw, clan_id, region):
    for offset in (0, 64, 48, 32, 16):
        try:
            pb = infoClan_pb2.GuildInfoResponse()
            pb.ParseFromString(raw[offset:])
            gi = pb.guildInfo
            if gi and (gi.clanName or gi.clanId):
                return {
                    "clan_id": str(gi.clanId or clan_id),
                    "clan_name": str(gi.clanName or f"Guild {clan_id}"),
                    "captain_uid": int(gi.captainUid or 0),
                    "level": int(gi.clanLevel or 1),
                    "capacity": int(gi.capacity or 55),
                    "member_count": int(gi.memberNum or 0),
                    "approval_method": int(gi.approvalMethod or 0),
                    "slogan": str(gi.slogan or gi.description or ""),
                    "region": str(gi.region or region or "ME"),
                    "honor_points": int(gi.honorPoints or 0),
                    "total_glory": int(gi.totalActivity or 0),
                    "weekly_glory": int(gi.weeklyActivity or 0),
                    "members": [{"uid": str(m.basicInfo.uid),
                                 "name": str(m.basicInfo.nickname),
                                 "weekly": int(m.weeklyActivity or m.contribution or m.totalActivity or 0)}
                                for m in pb.members if getattr(m, "basicInfo", None)],
                }
        except Exception:
            continue
    return None


async def fetch_clan_info(bot, clan_id):
    cid = str(clan_id or "").strip()
    if not cid.isdigit() or not (1 <= len(cid) <= 15):
        return {"ok": False, "error": "invalid_clan_id"}
    base = _region_url(bot.region, bot.login.get("server_url"))
    req = infoClan_pb2.GuildReq()
    req.guildId = int(cid)
    req.garena = 1
    payload = _encrypt(req.SerializeToString())
    headers = _headers(bot.token, base, bot.ts)
    try:
        async with httpx.AsyncClient(verify=False, timeout=14.0) as client:
            resp = await client.post(base + "/GetClanMainPageInfo", headers=headers, content=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"game_http_{resp.status_code}"}
        data = _parse_info(resp.content, cid, bot.region)
        if not data:
            return {"ok": False, "error": "clan_not_found_or_unreadable"}
        return {"ok": True, **data}
    except Exception as exc:
        return {"ok": False, "error": f"network_error: {str(exc)[:100]}"}


async def request_join_clan(bot, clan_id):
    cid = str(clan_id or "").strip()
    if not cid.isdigit() or not (1 <= len(cid) <= 15):
        return False, "invalid_clan_id"
    # RequestJoinClan protocol: guildId (field 1), Garena flag (field 2).
    raw = b"\x08" + _varint(int(cid)) + b"\x10\x01"
    payload = _encrypt(raw)
    base = _region_url(bot.region, bot.login.get("server_url"))
    headers = _headers(bot.token, base, bot.ts)
    try:
        async with httpx.AsyncClient(verify=False, timeout=15.0) as client:
            resp = await client.post(base + "/RequestJoinClan", headers=headers, content=payload)
        if resp.status_code == 200:
            return True, "request_sent"
        return False, (resp.text or f"game_http_{resp.status_code}")[:120]
    except Exception as exc:
        return False, str(exc)[:120]
