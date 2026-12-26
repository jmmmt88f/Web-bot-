# -*- coding: utf-8 -*-
"""RA7: send ONE friend request from a bot account to the player who asked for the bot.

Best effort: the request format follows the same HTTP pattern used by RemoveFriend in the
original project. It is not guaranteed to work on every game version; the site shows the
bot's UID so the player can always add it manually.
"""
import os
import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from login_engine import AES_KEY, AES_IV


def _varint(n: int) -> bytes:
    n = int(n)
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def build_body(author_uid, target_uid, key=None, iv=None) -> bytes:
    """Build the request using the AES material negotiated for this login session."""
    key = key or AES_KEY
    iv = iv or AES_IV
    if not isinstance(key, (bytes, bytearray)):
        key = bytes.fromhex(str(key))
    if not isinstance(iv, (bytes, bytearray)):
        iv = bytes.fromhex(str(iv))
    if len(key) not in (16, 24, 32) or len(iv) != AES.block_size:
        raise ValueError("invalid_session_aes_material")
    raw = b"\x08" + _varint(author_uid) + b"\x10" + _varint(target_uid) + b"\x18\x01"
    return AES.new(bytes(key), AES.MODE_CBC, bytes(iv)).encrypt(pad(raw, AES.block_size))


async def send_friend_request(login: dict, target_uid, timeout: float = 15.0):
    """Returns (ok: bool, code: str). code in: sent | region | auth | http_<n> | error"""
    # Friend requests use the game client API host, not the MajorLogin host.
    # The login response may contain a loginbp URL, which returns HTTP 500 for this route.
    base = str(os.environ.get(
        "FF_CLIENT_API_URL", "https://clientbp.ppmainecoonghj.com"
    )).rstrip("/")
    if not login.get("token") or not login.get("bot_uid"):
        return False, "auth"
    headers = {
        "X-Unity-Version": "2018.4.11f1",
        "ReleaseVersion": str(login.get("release_version") or os.environ.get("FF_RELEASE", "OB56")),
        "Content-Type": "application/x-www-form-urlencoded",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(__import__("time").time())),
        "Authorization": f"Bearer {login['token']}",
        "User-Agent": "Dalvik/2.1.0 (Linux; Android 9)",
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
    }
    # do_login() returns the negotiated AES key/IV from MajorLogin.  Using only
    # the static defaults can make the game API reject the add-friend request.
    body = build_body(
        login["bot_uid"], target_uid,
        login.get("key") or AES_KEY,
        login.get("iv") or AES_IV,
    )
    try:
        async with httpx.AsyncClient(verify=False, timeout=timeout, follow_redirects=False) as c:
            r = await c.post(base + "/RequestAddingFriend", headers=headers, content=body)
    except httpx.TimeoutException:
        return False, "timeout"
    except Exception as exc:
        # Do not log or return credentials, request headers, or token values.
        return False, "network_error"
    if r.status_code == 200:
        return True, "sent"
    body_text = (r.text or "").upper()[:500]
    if "NOT_SAME_REGION" in body_text:
        return False, "region"
    if r.status_code in (401, 403):
        return False, "auth"
    # Keep UI code concise; log only a short response hint, never headers/tokens.
    import logging
    logging.getLogger(__name__).warning(
        "RequestAddingFriend returned HTTP %s; response_hint=%r",
        r.status_code, (r.text or "")[:160]
    )
    return False, f"http_{r.status_code}"
