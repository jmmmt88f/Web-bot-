import asyncio, random, uuid, time, json
import httpx
from datetime import datetime
from google_play_scraper import app as play_scraper
from protobuf_decoder.protobuf_decoder import Parser
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from Pb2 import MajoRLoGinrEs_pb2, PorTs_pb2

AES_KEY = b'4>!?DMF*4U+:T$.4'
AES_IV  = b'tru1*eN!tIC.b}j~'

# إصدار اللعبة الحالي (يُستخدم كاحتياطي إذا فشل جلب الإصدار من سيرفر النسخ)
FALLBACK_RELEASE = 'OB56'
FALLBACK_VERSION = '1.135.3'
FALLBACK_SERVER  = 'https://loginbp.ppmainecoonghj.com/'
FALLBACK_CLIENT  = 'https://clientbp.ppmainecoonghj.com/'

REGION_LANG = {
    "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
    "ME": "ar", "VN": "vi", "TW": "zh", "CIS": "ru", "TH": "th",
    "EU": "en", "US": "en", "SAC": "es", "LK": "en", "BR": "pt",
}

DEFAULT_HEADERS = {
    'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
    'Connection': 'Keep-Alive', 'Accept-Encoding': 'gzip',
    'Content-Type': 'application/x-www-form-urlencoded',
    'Expect': '100-continue', 'X-Unity-Version': '2018.4.12f1',
    'X-GA-SV': '1789535859', 'X-GA': 'v1 1', 'ReleaseVersion': FALLBACK_RELEASE
}


def _pb_varint(n):
    if n < 0: n = (1 << 64) + n
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n: b |= 0x80
        out.append(b)
        if not n: break
    return bytes(out)


def _pb_tag(f, w): return _pb_varint((f << 3) | w)


def _pb_field(f, v):
    if isinstance(v, bool): v = int(v)
    if isinstance(v, int): return _pb_tag(f, 0) + _pb_varint(v)
    if isinstance(v, str):
        d = v.encode('utf-8')
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    if isinstance(v, (bytes, bytearray)):
        d = bytes(v)
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    return b""


async def aes_encrypt(payload, key, iv):
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(payload, AES.block_size))


def get_proto_field(d, key, default=None):
    if not d or not isinstance(d, dict): return default
    if key in d: return d[key].get('data', default)
    if str(key) in d: return d[str(key)].get('data', default)
    return default


async def parse_results(parsed_results):
    result_dict = {}
    for result in parsed_results:
        field_data = {"wire_type": result.wire_type}
        if result.wire_type in ("varint", "string", "bytes"):
            field_data["data"] = result.data
        elif result.wire_type == "length_delimited":
            if hasattr(result.data, "results"):
                field_data["data"] = await parse_results(result.data.results)
            elif isinstance(result.data, list):
                field_data["data"] = await parse_results(result.data)
            else:
                field_data["data"] = str(result.data)
        result_dict[str(result.field)] = field_data
    return result_dict


async def get_playstore_version():
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(
            None, lambda: play_scraper('com.dts.freefireth', lang='hi', country='id'))
        return res.get("version", FALLBACK_VERSION)
    except Exception:
        return FALLBACK_VERSION


async def version_config(client_http, region="IND"):
    app_version = await get_playstore_version()
    lang = REGION_LANG.get(region, "hi")
    api_url = (f"https://version.ggwhitehawk.com/live/ver.php?version={app_version}"
               f"&lang={lang}&device=android&channel=android&appstore=googleplay"
               f"&region={region}&whitelist_version=1.3.0&whitelist_sp_version=1.0.0")
    try:
        res = await client_http.get(api_url)
        data = res.json()
        rel, ver, srv = (data.get("latest_release_version"),
                         data.get("remote_version"), data.get("server_url"))
        if rel and ver and srv:
            return rel, ver, srv
    except Exception:
        pass
    print("[!] version server unreachable, using built-in OB56 defaults")
    return FALLBACK_RELEASE, FALLBACK_VERSION, FALLBACK_SERVER


async def get_access_token(client_http, uid, password, region="IND"):
    """يرجع (open_id, access_token, platform) أو None.
    1) النقطة الجديدة v2 (JSON) — نفس اللي يسجّل فيها المولّد حسابات OB56 (الحسابات الجديدة ما تقبلها النقطة القديمة)
    2) النقطة القديمة (form) — للحسابات القديمة
    كل فشل يُطبع بسببه الحقيقي (HTTP + جزء من الرد) بدل رسالة عامة."""
    try:
        from guest_generator import Config as _GC, _msdk_ua_for_region as _ua
        v2 = (_GC.URL_TOKEN_GRANT, _GC.APP_ID, _GC.CLIENT_SECRET, _ua(region))
    except Exception as e:
        print(f"[!] token v2 unavailable: {e}")
        v2 = None

    if v2:
        url2, cid, secret, ua2 = v2
        body = {"uid": int(uid) if str(uid).isdigit() else str(uid), "password": str(password),
                "client_id": cid, "client_secret": secret, "client_type": 2, "response_type": "token"}
        hdr = {"Host": "100067.connect.garena.com", "Accept": "application/json",
               "Accept-Encoding": "gzip", "Connection": "Keep-Alive",
               "Content-Type": "application/json; charset=utf-8", "User-Agent": ua2}
        for att in range(3):
            try:
                r = await client_http.post(url2, headers=hdr, json=body)
                if r.status_code == 200:
                    rd = r.json()
                    d = rd.get("data") if isinstance(rd.get("data"), dict) else rd
                    if d.get("open_id") and d.get("access_token"):
                        return d["open_id"], d["access_token"], d.get("platform", 4)
                    print(f"[-] token v2: unexpected body {str(r.text)[:140]}")
                    break
                print(f"[-] token v2: HTTP {r.status_code} {str(r.text)[:140]}")
                if r.status_code == 429:
                    await asyncio.sleep(3.0 * (att + 1))
                    continue
                if r.status_code in (400, 401, 403):
                    break
            except Exception as e:
                print(f"[-] token v2 error: {e}")
            await asyncio.sleep(0.5 * (att + 1))

    url = "https://100067.connect.garena.com/oauth/guest/token/grant"
    hdrs = {
        "Host": "100067.connect.garena.com",
        "User-Agent": "GarenaMSDK/4.0.42(Redmi 2404ARN45A ;Android 13;en;IN;app 2.132.0 2019118721;)",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept-Encoding": "gzip, deflate, br", "Connection": "close"
    }
    data = {
        "uid": str(uid), "password": str(password), "response_type": "token",
        "client_type": "2",
        "client_secret": "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
        "client_id": "100067"
    }
    for _ in range(3):
        try:
            r = await client_http.post(url, headers=hdrs, data=data)
            if r.status_code == 200:
                rd = r.json()
                if rd.get("open_id") and rd.get("access_token"):
                    return rd.get("open_id"), rd.get("access_token"), rd.get("platform", 4)
            else:
                print(f"[-] token legacy: HTTP {r.status_code} {str(r.text)[:140]}")
        except Exception as e:
            print(f"[-] token legacy error: {e}")
        await asyncio.sleep(0.5)
    return None


# قيم الجهاز/اللعبة لإصدار OB56
_F57  = '7428b253defc164018c604a1ebbfebdf'
_F74  = '/data/app/com.dts.freefireth-IvlePL3CBy1rVOMJGfd-wA==/lib/arm64'
_F77  = '2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-IvlePL3CBy1rVOMJGfd-wA==/base.apk'
_F94  = 'KqsHT60SZJ2vbUIUIKXlL1vAhOPCowY+c96F3FQ1xVV6FLAULrqvG8rcurMU2tygUYH9ae+rcUYyH9rNoJ/pdHo7KP0='
_F102 = '42501612005d5e004a570f445e07160e4a6e0f020f5d0f7d5c0f7c0b535d6d0f0262'
_F106 = ('https://dl.ak.freefiremobile.com/live/ABHotUpdates/|'
         'https://core-ak.freefiremobile.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685')
_F107 = '1.108e74e66cea27d2'
_F108 = '47475245010101007a020000cff8833a5bee5906e5491c638e6fa114a744e3e5e131eac82310a768847fb8358a817489c1945625a1344568c754ead36f88f25313b5749eecaaaa3a81f91d6bf2efab57aec61f459261933d46ac0835f156906845d2bf0a36bc2dcbfaecd52f398451f027a960103c56929296c279bb428a2fb877d51a453853da6dae08a5cf7177ff990b78adcf8e13e4ec37ba9d6573f3fcbb33f24c455cdf062fec3ff9c2f920dbec40bd27f1703dbf258c6a335cfcc6a1da0ea6d8f1398c3c30cb71664fda515b81ea574bd5e9d17e0f4893a1fcbc9ad0397476ae29c6181d6bdaaef5139dda6120f23ba15654edbbf9b656ad8892debe8e2ca14be60c59ef8e02af8521c3fc7b6ca72be69a0124992a6149ce372031053a0de911d0b69fdab5eb3111e7bca4214ec70c770dce025496730de0e0674e3a9574872596193b399aa4ac78a77ba91499bb9eddd50d5bb76b74ed9bb34ffddfad145caa8c627e09b1b9845c71a38bc4b8551d706a8bcb7906a1db46a8e28b93110e64aafe19c65fca22871b347a1bb1274ef34aa3dca5a13538039969970023565968470f021627f84062e8d6a86a527fd61e8bf0e5fe6a76a06bf338f4369ab0ebe1f1968d814ced7504ccc7fe6af86bb1eb3a2e243ededc38d72b41b414c398500d3132147b991c589cd1096b1d3d777c2cfae8076f044e1812cdfc645af4eeacaa57ebc8636ae5390c52b7206754ed5674b94cdf124878f56682cfc10b4c9c2695a74afb63a47b106ad76688cf936554d9dca3bcf20da3c5f52842dc7449c32c4323bb748753eb5839303c482e3b25471ab4f75c507354a478f1f0c6cab601d4e63653c5bc756dd5cd687d47b0825bda0b728faef36a9db60cd2e8e2dfe001a94fc5f7773117c13ca7d97ea3578ef3933ce6db8f5394665aebebd4ea34b7e009744519255da18e0e8c11cd3e54'


async def build_majorlogin_payload(open_id, access_token, platform, client_version,
                                   gld=False, device_id=None, client_ip=None, region="ME"):
    try:
        f = {
            3: time.strftime('%Y-%m-%d %H:%M:%S'), 4: 'free fire', 5: 1,
            7: str(client_version),
            8: 'Android OS 9 / API-28 (PQ3A.190605.09022056/3793265)',
            9: 'Handheld', 10: 'Verizon', 11: 'WIFI', 12: 1280, 13: 720, 14: '240',
            15: 'x86-64 SSE3 SSE4.1 SSE4.2 AVX | 2865 | 4', 16: 7971,
            17: 'Adreno (TM) 750', 18: 'OpenGL ES 3.1 v1',
            19: device_id or f'Google|{uuid.uuid4()}',
            20: client_ip or f"{random.randint(103,223)}.{random.randint(10,250)}.{random.randint(10,250)}.{random.randint(10,250)}",
            21: 'en', 22: str(open_id), 23: '4', 24: 'Handheld', 25: 'Xiaomi 2210132C',
            26: region, 29: str(access_token), 30: 1, 41: 'Verizon', 42: 'WIFI',
            57: _F57, 60: 51606, 61: 48000, 62: 2519, 63: 726, 64: 24030, 65: 28234,
            66: 50282, 67: 51606, 73: 2, 74: _F74, 76: 1, 77: _F77, 78: 3, 79: 2,
            81: '64', 83: '2019121489', 85: 3, 86: 'OpenGLES2', 87: 4095, 88: 4,
            92: 7210, 93: 'android', 94: _F94, 95: 21111207,
            96: '{"cur_rate":null,"support_etc2":false}', 97: 1,
            99: '0' if gld else '4', 100: '4', 102: bytes.fromhex(_F102),
            104: 43321, 105: 1, 106: _F106, 107: _F107, 108: bytes.fromhex(_F108),
        }
        if gld:
            f[90] = 'Cairo'; f[91] = 'C'; f[103] = 1
        raw = b"".join(_pb_field(k, v) for k, v in f.items())
        return await aes_encrypt(raw, AES_KEY, AES_IV)
    except Exception as e:
        print(f"[BUILD ERROR] {e}")
        return None


async def send_majorlogin(client_http, data, release_version, server_url):
    try:
        url = f"{server_url}MajorLogin" if server_url.endswith('/') else f"{server_url}/MajorLogin"
        req_headers = DEFAULT_HEADERS.copy()
        req_headers["ReleaseVersion"] = str(release_version)
        response = await client_http.post(url, headers=req_headers, data=data)
        if response.status_code != 200 or len(response.content) < 40:
            return None
        res_proto = MajoRLoGinrEs_pb2.MajorLoginRes()
        try: res_proto.ParseFromString(response.content)
        except Exception: pass
        if not (res_proto.account_uid and res_proto.token):
            for offset in range(min(128, len(response.content))):
                try:
                    c = MajoRLoGinrEs_pb2.MajorLoginRes()
                    c.ParseFromString(response.content[offset:])
                    if c.account_uid and c.token: res_proto = c; break
                except Exception: pass
        parsed = Parser().parse(response.content.hex())
        dict_res = await parse_results(parsed)
        key_val = get_proto_field(dict_res, 22) or res_proto.key or AES_KEY
        iv_val = get_proto_field(dict_res, 23) or res_proto.iv or AES_IV
        if isinstance(key_val, str):
            try: key_val = bytes.fromhex(key_val)
            except Exception: pass
        if isinstance(iv_val, str):
            try: iv_val = bytes.fromhex(iv_val)
            except Exception: pass
        res_proto.key = key_val
        res_proto.iv = iv_val
        if not res_proto.url: res_proto.url = server_url
        return res_proto
    except Exception as e:
        print(f"[MAJORLOGIN ERROR] {e}")
        return None


async def send_ping(client_http, release_version):
    """خطوة Ping لسيرفر الدخول (موجودة في المصدر الجديد، الفشل فيها لا يوقف الدخول)"""
    try:
        host = FALLBACK_SERVER.split('//')[1].split('/')[0]
        body = await aes_encrypt(b'', AES_KEY, AES_IV)
        hdrs = DEFAULT_HEADERS.copy()
        hdrs.update({'ReleaseVersion': str(release_version), 'Accept': '*/*',
                     'Accept-Encoding': 'deflate, gzip', 'Authorization': 'Bearer', 'Host': host})
        await client_http.post(FALLBACK_SERVER.rstrip('/') + '/Ping', headers=hdrs, content=body)
    except Exception:
        pass


async def send_getlogin(client_http, data, base_url, token, release_version):
    try:
        url = f"{base_url.rstrip('/')}/GetLoginData"
        req_headers = DEFAULT_HEADERS.copy()
        req_headers["ReleaseVersion"] = str(release_version)
        req_headers['Authorization'] = f"Bearer {token}"
        response = await client_http.post(url, headers=req_headers, data=data)
        if response.status_code != 200: return None
        res_proto = PorTs_pb2.GetLoginData()
        try: res_proto.ParseFromString(response.content)
        except Exception: pass
        parsed = Parser().parse(response.content.hex())
        dict_res = await parse_results(parsed)
        return res_proto, dict_res, response.content
    except Exception as e:
        print(f"[GETLOGIN ERROR] {e}")
        return None


async def do_login(uid, password, region_pref="IND"):
    async with httpx.AsyncClient(verify=False, timeout=15.0) as client_http:
        print("[*] Fetching version config...")
        vc = await version_config(client_http, region_pref)
        if not vc:
            print("[-] Version config error"); return None
        release_version, client_version, server_url = vc
        print(f"[+] Version: {client_version} | Release: {release_version}")

        print("[*] Getting Access Token...")
        tg = await get_access_token(client_http, uid, password, region_pref)
        if not tg:
            print("[-] Token request failed (see the lines above for the HTTP reason)"); return None
        open_id, access_token, platform = tg

        print("[*] Building MajorLogin payload...")
        did = f"Google|{uuid.uuid4()}"
        cip = f"{random.randint(103,223)}.{random.randint(10,250)}.{random.randint(10,250)}.{random.randint(10,250)}"
        payload = await build_majorlogin_payload(open_id, access_token, platform, client_version,
                                                 device_id=did, client_ip=cip, region=region_pref)
        payload_gld = await build_majorlogin_payload(open_id, access_token, platform, client_version,
                                                     gld=True, device_id=did, client_ip=cip, region=region_pref)
        if not payload or not payload_gld:
            print("[-] Build failed"); return None

        major_res = await send_majorlogin(client_http, payload, release_version, server_url)
        if not major_res or not major_res.account_uid:
            print("[-] MajorLogin rejected"); return None

        await send_ping(client_http, release_version)
        print("[*] Getting Login Data...")
        gl = await send_getlogin(client_http, payload_gld, major_res.url, major_res.token, release_version)
        if not gl:
            print("[-] GetLoginData failed"); return None
        res_proto, dict_res, login_data_raw = gl

        online_addr = res_proto.Online_IP_Port or get_proto_field(dict_res, 14, "0.0.0.0:0")
        if ':' in online_addr:
            online_ip, online_port = online_addr.split(":")
        else:
            online_ip, online_port = "0.0.0.0", "0"

        chat_addr = res_proto.AccountIP_Port or get_proto_field(dict_res, 32, online_addr)
        if ':' in chat_addr:
            chat_ip, chat_port = chat_addr.split(":")
        else:
            chat_ip, chat_port = online_ip, online_port

        return {
            "bot_uid":      str(major_res.account_uid),
            "token":        major_res.token,
            "region":       major_res.region or region_pref,
            "key":          major_res.key or AES_KEY,
            "iv":           major_res.iv or AES_IV,
            "timestamp":    major_res.timestamp or int(time.time()),
            "online_ip":    online_ip,
            "online_port":  online_port,
            "chat_ip":      chat_ip,
            "chat_port":    chat_port,
            "account_name": res_proto.AccountName or "Unknown",
            "clan_id":      res_proto.Clan_ID or 0,
            "clan_data":    res_proto.Clan_Compiled_Data or "",
            "server_url":   major_res.url,
            "release_version": release_version,
            "login_data_raw": login_data_raw,
        }
