# -*- coding: utf-8 -*-
"""قراءة معلومات الرابطة عبر بروتوكول اللعبة؛ لا ينفذ طلبات انضمام."""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import infoClan_pb2

_AES_KEY = b"4>!?DMF*4U+:T$.4"
_AES_IV = b"tru1*eN!tIC.b}j~"


def _base_url(login: dict, region: str) -> str:
    raw = str(login.get("server_url") or "").strip().rstrip("/")
    if raw:
        return raw
    reg = str(region or "ME").upper()
    if reg == "IND":
        return "https://clientbp.freefireind.in"
    if reg in ("BR", "US", "NA", "SAC"):
        return "https://client.us.freefiremobile.com"
    return "https://clientbp.ppmainecoonghj.com"


def _parse_response(raw: bytes, clan_id: str, region: str) -> Optional[dict]:
    """Parse only a response that identifies the exact requested clan.

    The old parser accepted any protobuf-looking bytes at offsets 0/16/32/48/64.
    That could turn a header or unrelated message into plausible but false clan data.
    """
    if not raw or len(raw) < 10:
        return None
    wanted_id = str(clan_id).strip()
    for offset in range(0, min(len(raw) - 6, 132) + 1):
        if len(raw) <= offset + 6:
            continue
        try:
            response = infoClan_pb2.GuildInfoResponse()
            response.ParseFromString(raw[offset:])
            guild = response.guildInfo
            actual_id = str(getattr(guild, "clanId", 0) or 0)
            # Never accept fallback IDs or a different clan's decoded payload.
            if not guild or actual_id != wanted_id or not str(getattr(guild, "clanName", "") or "").strip():
                continue
            members = []
            for entry in response.members:
                basic = entry.basicInfo
                uid = str(getattr(basic, "uid", 0) or 0)
                if not uid or uid == "0":
                    continue
                members.append({
                    "uid": uid,
                    "name": str(getattr(basic, "nickname", "") or "لا يوجد"),
                    "level": int(getattr(basic, "level", 0) or 0),
                    "rank": int(getattr(basic, "rank", 0) or 0),
                    "rank_points": int(getattr(basic, "rankPoints", 0) or 0),
                    "cs_rank": int(getattr(basic, "csRank", 0) or 0),
                    "liked": int(getattr(basic, "liked", 0) or 0),
                    "role": int(getattr(entry, "role", 0) or 0),
                    "joined_at": int(getattr(entry, "joinTime", 0) or 0),
                    "last_login": int(getattr(basic, "lastLoginAt", 0) or 0),
                    "weekly": int(getattr(entry, "weeklyActivity", 0) or getattr(entry, "contribution", 0) or 0),
                    "total": int(getattr(entry, "totalActivity", 0) or 0),
                    "region": str(getattr(basic, "region", "") or ""),
                })
            members.sort(key=lambda m: (m["weekly"], m["total"]), reverse=True)
            logs = [{"uid": str(item.uid), "points": int(item.points),
                     "type": int(item.type), "timestamp": int(item.timestamp)}
                    for item in response.activityLogs]
            return {
                "clan_id": actual_id,
                "clan_name": str(guild.clanName),
                "captain_uid": str(guild.captainUid or 0),
                "captain_name": next((m["name"] for m in members if m["uid"] == str(guild.captainUid)), "غير متوفر"),
                "level": int(guild.clanLevel or 0),
                "capacity": int(guild.capacity or 0),
                "member_count": int(guild.memberNum or len(members)),
                "approval_method": int(guild.approvalMethod or 0),
                "description": str(guild.description or ""),
                "slogan": str(guild.slogan or ""),
                "region": str(guild.region or region or "غير متوفر"),
                "badge": int(guild.badge or 0),
                "honor_points": int(guild.honorPoints or 0),
                "total_glory": int(guild.totalActivity or 0),
                "weekly_glory": int(guild.weeklyActivity or 0),
                "created_at": int(guild.createAt or 0),
                "last_active": int(guild.lastActive or 0),
                "next_reward_at": int(response.nextRewardAt or 0),
                "members": members,
                "activity_logs": logs,
            }
        except Exception:
            continue
    return None


def _parse_members(raw: bytes, clan_id: str) -> dict:
    wanted_id = str(clan_id).strip()
    for offset in (0, 64, 48, 32, 16):
        if len(raw) <= offset + 6:
            continue
        try:
            response = infoClan_pb2.GuildInfoResponse()
            response.ParseFromString(raw[offset:])
            result = {}
            for entry in response.members:
                entry_clan_id = str(getattr(entry, "clanId", 0) or 0)
                if entry_clan_id != wanted_id:
                    continue
                uid = str(getattr(entry.basicInfo, "uid", 0) or 0)
                # Weekly contribution must come from weeklyActivity/contribution;
                # totalActivity is a lifetime value and must never be labelled weekly.
                points = int(getattr(entry, "weeklyActivity", 0) or getattr(entry, "contribution", 0) or 0)
                if uid and uid != "0":
                    result[uid] = points
            if result:
                return result
        except Exception:
            continue
    return {}


async def fetch_clan_info(bot: Any, clan_id: str) -> dict:
    cid = str(clan_id or "").strip()
    if not cid.isdigit() or not (1 <= len(cid) <= 15):
        return {"ok": False, "error": "invalid_clan_id"}

    login = getattr(bot, "login", {}) or {}
    token = str(getattr(bot, "token", "") or login.get("token") or "")
    if not token:
        return {"ok": False, "error": "missing_game_token"}

    region = str(getattr(bot, "region", "") or login.get("region") or "ME").upper()
    base = _base_url(login, region)
    parsed = urlparse(base)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        return {"ok": False, "error": "invalid_game_server_url"}

    request = infoClan_pb2.GuildReq()
    request.guildId = int(cid)
    request.garena = 1
    payload = AES.new(_AES_KEY, AES.MODE_CBC, _AES_IV).encrypt(pad(request.SerializeToString(), AES.block_size))
    now = int(time.time())
    release = str(login.get("release_version") or "OB56")
    headers = {
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/x-www-form-urlencoded",
        "X-GA": "v1 1", "X-GA-SV": str(int(getattr(bot, "ts", 0) or now)),
        "ReleaseVersion": release, "X-Unity-Version": "2018.4.12f1",
        "Host": parsed.netloc,
    }
    try:
        # TLS verification remains enabled; do not disable certificate checks.
        async with httpx.AsyncClient(timeout=18.0, follow_redirects=False) as client:
            response = await client.post(base + "/GetClanMainPageInfo", headers=headers, content=payload)
            if response.status_code != 200:
                return {"ok": False, "error": f"game_http_{response.status_code}"}
            data = _parse_response(response.content, cid, region)
            if not data:
                return {"ok": False, "error": "clan_not_found_or_unreadable"}
            # نفس الاستعلام الإضافي المستخدم في GLORY لجلب مساهمات الأعضاء إن توفرت.
            try:
                members_response = await client.post(base + "/GetClanMembers", headers=headers, content=payload)
                if members_response.status_code == 200:
                    member_points = _parse_members(members_response.content, cid)
                    if member_points:
                        for member in data["members"]:
                            if member["uid"] in member_points:
                                member["weekly"] = member_points[member["uid"]]
                        data["members"].sort(key=lambda m: (m["weekly"], m["total"]), reverse=True)
                        data["member_glory"] = member_points
            except httpx.HTTPError:
                pass
        return {"ok": True, **data, "updated_at": now}
    except httpx.TimeoutException:
        return {"ok": False, "error": "game_server_timeout"}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"network_error: {str(exc)[:100]}"}
    except Exception as exc:
        return {"ok": False, "error": f"lookup_error: {str(exc)[:100]}"}


def format_clan_report(data: dict) -> str:
    def stamp(value):
        try:
            value = int(value or 0)
            return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M") if value > 0 else "غير متوفر"
        except Exception:
            return "غير متوفر"

    lines = [
        "[C][FFD700]✦━━━━━━━━━━━━━━━━━━━━✦",
        "[C][00FFFF]      RA7 TOP  •  CLAN PROFILE",
        "[C][FFD700]✦━━━━━━━━━━━━━━━━━━━━✦",
        f"[C][00FF7F]✦ اسم الرابطة: [FFFFFF]{data.get('clan_name') or 'غير متوفر'}",
        f"[FFD700]معرّف الرابطة: [FFFFFF]{data.get('clan_id', '-')}",
        f"[FFD700]المستوى: [FFFFFF]{data.get('level', 0)}",
        f"[FFD700]الأعضاء: [FFFFFF]{data.get('member_count', 0)}/{data.get('capacity', 0)}",
        f"[FFD700]القائد: [FFFFFF]{data.get('captain_name', 'غير متوفر')} [00FFFF]| UID: {data.get('captain_uid', '0')}",
        f"[FFD700]المنطقة: [FFFFFF]{data.get('region', '-')}",
        f"[FFD700]الشعار/Badge: [FFFFFF]{data.get('badge', 0)}",
        f"[FFD700]نقاط الشرف: [FFFFFF]{data.get('honor_points', 0)}",
        f"[FFD700]طريقة القبول (كود اللعبة): [FFFFFF]{data.get('approval_method', 0)}",
        f"[FFD700]Glory الكلي: [FFFFFF]{data.get('total_glory', 0)}",
        f"[FFD700]Glory الأسبوعي: [FFFFFF]{data.get('weekly_glory', 0)}",
        f"[FFD700]تاريخ الإنشاء: [FFFFFF]{stamp(data.get('created_at'))}",
        f"[FFD700]آخر نشاط: [FFFFFF]{stamp(data.get('last_active'))}",
        f"[FFD700]المكافأة القادمة (وقت Unix): [FFFFFF]{data.get('next_reward_at', 0)}",
    ]
    slogan = data.get("slogan") or data.get("description")
    if slogan:
        lines.append(f"[FFD700]الوصف: [FFFFFF]{slogan}")
    lines.append("[00FFFF]━━━━◆ [FFFFFF]الأعضاء حسب المساهمة [00FFFF]◆━━━━")
    members = data.get("members") or []
    if not members:
        lines.append("[FFFFFF]تفاصيل الأعضاء غير متاحة من استجابة الخادم.")
    else:
        for index, member in enumerate(members, 1):
            lines.append(
                f"[FFD700]{index}. [FFFFFF]{member.get('name') or 'لا يوجد'} "
                f"[00FFFF]| UID: {member.get('uid')} [00FF7F]| Lv.{member.get('level', 0)} "
                f"[FFD700]| أسبوعي: {member.get('weekly', 0)} | كلي: {member.get('total', 0)} "
                f"[00FFFF]| رتبة: {member.get('role', 0)} | نقاط رانك: {member.get('rank_points', 0)} "
                f"[FFFFFF]| إعجابات: {member.get('liked', 0)}"
            )
    logs = data.get("activity_logs") or []
    if logs:
        lines.append("[00FFFF]━━━━◆ [FFFFFF]آخر سجلات النشاط [00FFFF]◆━━━━")
        for item in logs[-5:]:
            lines.append(f"[FFFFFF]UID {item['uid']} [00FF7F]| +{item['points']} [FFD700]| {stamp(item['timestamp'])}")
    lines.append("[00FFFF]━━━━━━━━━━━━━━━━━━━━━━━━")
    return "\n".join(lines)
