# -*- coding: utf-8 -*-
"""مشغّل الصوت (مستخرج من بوت VOICE_CHAT_REMAKED_OB54)
يتصل بسيرفر صوت الفريق ويرسل الأغنية كصوت Opus.
الاستخدام:
    vp = VoicePlayer(uid, region_prefix="ME", send_chat=async_fn(msg))
    vp.start(voice_region_id)          # من حقل 17 في حزمة الفريق
    await vp.play(url_or_search)       # يشغّل الأغنية
    vp.stop()
"""
import asyncio
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile as _tmp
import time as _time

from proto import HELLXdecode_proto, HELLXenc_varint

_VOICE_DEBUG = os.environ.get("VOICE_DEBUG") == "1"


def HELLXlog(tag, message):
    if tag == "VOICE" and not _VOICE_DEBUG and str(message).startswith(("TCP RX", "UDP RX", "UDP: Frame")):
        return
    print(f"{tag} = > {message}")


_VOICE_BASE_HEX = (
    '0a8e01'
    '0811100b180122'
    '04534f4e59'
    '2a013930cc80868c02'
    '3a0b61726d65616269'
    '2d763761'
    '4200'
    '4a2438323934386166322d313737392d346438372d613864352d356237363962376365623934'
    '522a464644353846423446373646363438433241354532314542434641334141453831423443394237443937'
    '5a05766f696365'
    '62075851'
    '2d42453432'
    '6802'
    '720471636f6d'
    '100b'
)

_VOICE_CUSTOM_MAGIC = bytes.fromhex('feffffff04b50001')


def HELLXbuild_voice_auth(uid: str, region_id: int, voice_port: int, region_prefix: str = "EUROPE") -> bytes:
    base = bytearray(bytes.fromhex(_VOICE_BASE_HEX))
    base[4] = 0x07
    device_id = "FFD58FB4F76F648C2A5E21EBCFA3AAE81B4C9B7D97"
    region_str = f"{region_prefix}_{region_id}"
    field2_str = (device_id + region_str).encode()
    uid_b = uid.encode()
    field2_len = len(field2_str)
    field2_len_varint = bytes([field2_len]) if field2_len < 128 else bytes([0x80 | (field2_len & 0x7F), field2_len >> 7])
    payload = (
        bytes(base)
        + b'\x12' + field2_len_varint + field2_str
        + bytes.fromhex('20052801' '30d008' '380040005001')
        + b'\x5a' + bytes([len(uid_b)]) + uid_b
        + bytes.fromhex('60007000800101')
    )
    return struct.pack('>I', len(payload)) + payload


def HELLXbuild_voice_ping(uid: str, region_id: int, voice_port: int, session_id: int = 0x0b) -> bytes:
    base = bytearray(bytes.fromhex(_VOICE_BASE_HEX))
    base[4] = 0x09
    base_bytes = bytes(base[:-2])
    session_varint = HELLXenc_varint(session_id)
    payload = base_bytes + b'\x10' + session_varint
    return struct.pack('>I', len(payload)) + payload


def HELLXbuild_voice_custom(uid: str, region_id: int, uuid: str = "f687ba460e-9b6b8bc39",
                              device_id: str = "F76F648CCFA3AAE897",
                              mcu_ip: str = "0.0.0.0",
                              region_prefix: str = "EUROPE") -> bytes:
    uid_str = uid.zfill(11)
    uid_last3 = uid_str[-3:].encode()
    region_str = f"{region_prefix}_{region_id}".encode()
    uuid_b = uuid.encode()
    device_b = device_id.encode()
    local_ip = b"0.0.0.0"
    mcu_ip_b = mcu_ip.encode()
    ts = int(_time.time()) & 0xFFFFFFFF
    pkt = bytearray()
    pkt.extend(_VOICE_CUSTOM_MAGIC)
    pkt.extend(b'\x00\x24')
    pkt.extend(uuid_b); pkt.append(0)
    pkt.extend(b'\x00\x2a')
    pkt.extend(device_b); pkt.append(0)
    pkt.extend(b'\x00\x1a')
    pkt.extend(region_str); pkt.append(0)
    pkt.extend(b'\x00\x0b')
    pkt.extend(uid_last3); pkt.extend(b'\x00\x00\x00\x00')
    pkt.extend(b'\x28\x2e\x30\x00')
    pkt.append(0x07)
    pkt.extend(local_ip); pkt.extend(b'\x00')
    pkt.append(0x0d)
    pkt.extend(mcu_ip_b); pkt.extend(b'\x00')
    pkt.extend(b'\x17\x76')
    pkt.extend(struct.pack('>I', ts))
    pkt.extend(b'\x00\x00\x00\x00')
    return struct.pack('>I', len(pkt)) + bytes(pkt)


def HELLXbuild_voice_redirect(uid: str, region_id: int, region_prefix: str = "EUROPE", ext_region: str = "de") -> bytes:
    device_id = "FFD58FB4F76F648C2A5E21EBCFA3AAE81B4C9B7D97"
    region_str = f"{region_prefix}_{region_id}"
    field1 = (device_id + region_str).encode()
    base = bytes.fromhex(_VOICE_BASE_HEX)
    inner = bytearray(base[3:3 + 142])
    inner[1] = 0x11
    ext_b = ext_region.encode()
    payload = bytearray()
    payload.append(0x0a)
    payload.append(len(field1))
    payload.extend(field1)
    payload.append(0x12)
    payload.append(0x8e); payload.append(0x01)
    payload.extend(inner)
    payload.append(0x18); payload.append(0x02)
    payload.append(0x22); payload.append(len(ext_b))
    payload.extend(ext_b)
    return struct.pack('>I', len(payload)) + bytes(payload)


def _yt_dlp_command():
    return [sys.executable, "-m", "yt_dlp"]


# ───────────── تنزيل الصوت بدون كوكيز ─────────────
# 1) يوتيوب بعدة عملاء (tv / android_vr / web_safari / mweb) — كلها بدون تسجيل دخول
# 2) إذا يوتيوب حظر السيرفر (Sign in to confirm you're not a bot) ننتقل تلقائياً لـ SoundCloud بنفس عنوان الأغنية
# المتغيرات: MUSIC_SOURCE=auto|youtube|soundcloud   YT_PROXY=http://...   (اختياري)
_YT_CLIENT_SETS = ("tv,android_vr", "web_safari", "mweb")
_YT_CLIENT_SETS_COOKIES = ("", "web_safari,mweb", "tv")      # مع الكوكيز: عملاء الويب (android/ios يتجاهلون الكوكيز)
_UNAVAILABLE = ("private video", "video unavailable", "has been removed", "copyright", "members-only", "age-restricted")
_BOT_CHECK = ("sign in to confirm", "not a bot", "use --cookies", "po token", "http error 403")


import yt_cookies


def _is_youtube(u):
    return bool(re.search(r"(youtube\.com|youtu\.be)", u or "", re.I))


def _clean_title(t):
    t = re.sub(r"[\(\[][^\)\]]*(official|video|audio|lyric|lyrics|mv|hd|4k|clip|visuali[sz]er)[^\)\]]*[\)\]]", "", t or "", flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -|·")


def _yt_title(url):
    import json as _json
    import urllib.parse
    import urllib.request
    try:
        q = urllib.parse.quote(url, safe="")
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?url={q}&format=json", timeout=8) as r:
            return (_json.loads(r.read().decode("utf-8", "ignore")).get("title") or "").strip()
    except Exception:
        return ""


def _ytdlp_base(raw_path, ffmpeg_path):
    cmd = [
        *_yt_dlp_command(),
        "-f", "bestaudio/best",
        "--no-mtime",
        "--no-simulate",
        "--ffmpeg-location", ffmpeg_path,
        "-o", raw_path + ".%(ext)s",
        "--print", "after_move:filepath",
        "--no-playlist", "--no-warnings",
        "--socket-timeout", "15", "--retries", "2",
    ]
    proxy = os.environ.get("YT_PROXY")
    if proxy:
        cmd += ["--proxy", proxy]
    ck = yt_cookies.cookie_file()
    if ck:
        cmd += ["--cookies", ck]
    for rt in ("deno", "node", "bun"):
        p = shutil.which(rt)
        if not p:
            cand = os.path.join(os.path.dirname(sys.executable), rt)
            p = cand if os.path.exists(cand) else None
        if p:
            cmd += ["--js-runtimes", f"{rt}:{p}"]
    return cmd


def _cleanup_partial(raw_path):
    import glob as _glob
    for f in _glob.glob(raw_path + ".*"):
        try:
            os.unlink(f)
        except Exception:
            pass


def _run_once(cmd, label, timeout=90):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        HELLXlog("YTDLP", f"{label}: timeout")
        return False, "timeout"
    except Exception as e:
        return False, str(e)
    output = "\n".join(x for x in (r.stdout or "", r.stderr or "") if x).strip()
    if r.returncode == 0:
        HELLXlog("YTDLP", f"{label}: OK output={output[-500:]}")
        return True, output
    err = output
    HELLXlog("YTDLP", f"{label}: exit={r.returncode} {err[-500:]}")
    return False, err


def _find_output(raw_path):
    """اعثر على الملف الناتج حتى لو كان صغيراً أو بلا امتداد."""
    import glob as _glob
    candidates = [raw_path] + _glob.glob(raw_path + ".*")
    best, size = None, 0
    ignored = (".part", ".ytdl", ".temp", ".json", ".txt", ".vtt", ".jpg", ".png", ".webp")
    for f in candidates:
        if f.endswith(ignored) or not os.path.isfile(f):
            continue
        try:
            sz = os.path.getsize(f)
        except OSError:
            continue
        if sz > size:
            best, size = f, sz
    return best if size > 0 else None


def _short_err(errs):
    for e in reversed(errs):
        for line in reversed((e or "").splitlines()):
            line = line.strip()
            if line.startswith("ERROR:"):
                return line[6:].strip()[:70]
        if e:
            return e.strip().splitlines()[-1][:70]
    return ""


def _download_audio(target, raw_path, ffmpeg_path, title_hint=""):
    """ينزّل الصوت إلى raw_path.* ويرجع اسم المصدر الناجح. يتأكد أن الملف موجود فعلاً قبل ما يعتبرها نجحت."""
    mode = os.environ.get("MUSIC_SOURCE", "auto").strip().lower()
    base = _ytdlp_base(raw_path, ffmpeg_path)
    errs = []

    def attempt(extra, label):
        _cleanup_partial(raw_path)
        ok, output = _run_once(base + extra, label)
        if ok:
            # yt-dlp prints the final path after post-processing; trust it only
            # when it points to a real file, then fall back to the output template.
            for line in reversed((output or "").splitlines()):
                candidate = line.strip().strip('"').strip("'")
                if candidate and os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
                    HELLXlog("YTDLP", f"{label}: output file={candidate} size={os.path.getsize(candidate)}")
                    return True, ""
            found = _find_output(raw_path)
            if found:
                HELLXlog("YTDLP", f"{label}: detected file={found} size={os.path.getsize(found)}")
                return True, ""
            err = "ERROR: yt-dlp returned success but no output file was found; " + (output or "no path reported")[-350:]
            HELLXlog("YTDLP", f"{label}: {err}")
        else:
            err = output
        _cleanup_partial(raw_path)
        errs.append(err)
        return False, err

    if _is_youtube(target):
        if mode in ("auto", "youtube"):
            blocked = 0
            sets = _YT_CLIENT_SETS_COOKIES if yt_cookies.cookie_file() else _YT_CLIENT_SETS
            for clients in sets:
                extra = ["--extractor-args", f"youtube:player_client={clients}"] if clients else []
                ok, err = attempt(extra + [target], f"youtube[{clients or 'default'}]")
                if ok:
                    return "YouTube"
                low = err.lower()
                if any(m in low for m in _UNAVAILABLE):
                    break                                   # الفيديو نفسه غير متاح: ما فيه فايدة من عميل ثاني
                if any(m in low for m in _BOT_CHECK):
                    blocked += 1
                    if blocked >= 2:
                        break                               # يوتيوب حاظر السيرفر: ننتقل للبديل مباشرة
    else:
        ok, err = attempt([target], "link")
        if ok:
            return "link"

    if mode in ("auto", "soundcloud"):
        q = (title_hint or "").strip()
        if not q and _is_youtube(target):
            q = _yt_title(target)
        terms = []
        for t in (_clean_title(q), q):
            if t and t not in terms:
                terms.append(t)
        for term in terms:
            ok, err = attempt([f"scsearch1:{term}"], "soundcloud")
            if ok:
                return "SoundCloud"
    why = _short_err(errs)
    raise RuntimeError("تعذر التحميل" + (f": {why}" if why else "") + " — جرّب اسماً آخر أو رابط SoundCloud")


def _ffmpeg_executable():
    executable = shutil.which("ffmpeg")
    if executable:
        return executable
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise FileNotFoundError(
            "ffmpeg is not installed. Install imageio-ffmpeg or add ffmpeg to PATH."
        ) from exc


def _ogg_opus_frames_bytes(data: bytes):
    _, frames = _parse_ogg_buf(data, drain_all=True)
    yield from frames


def _parse_ogg_buf(buf: bytes, drain_all=False):
    frames = []
    while True:
        pos = buf.find(b'OggS')
        if pos == -1:
            buf = buf[-3:] if len(buf) >= 3 else buf
            break
        if len(buf) < pos + 27:
            break
        n_segs = buf[pos + 26]
        header_end = pos + 27 + n_segs
        if len(buf) < header_end:
            break
        seg_table = buf[pos + 27: header_end]
        page_size = sum(seg_table)
        if len(buf) < header_end + page_size:
            break
        page_data = buf[header_end: header_end + page_size]
        buf = buf[header_end + page_size:]
        if page_data[:8] in (b'OpusHead', b'OpusTags'):
            continue
        off = 0
        for s in seg_table:
            frame = page_data[off: off + s]
            off += s
            if len(frame) >= 4:
                frames.append(frame)
    return buf, frames


class VoicePlayer:
    def __init__(self, uid, region_prefix="ME", ext_region="ME", send_chat=None):
        self.uid = str(uid)
        self.region_prefix = region_prefix
        self.ext_region = ext_region
        self._send_chat = send_chat
        self.voice_region_id = None
        self.voice_port = None
        self.voice_session_ts = None
        self._sdk_verify_domain = "ff.rtc.grtc.garenanow.com"
        self._voice_f5 = 0
        self._voice_f3 = 0x13e6
        self._voice_writer = None
        self._voice_reader = None
        self._voice_ping_task = None
        self._voice_connect_task = None
        self._voice_ip = None
        self._voice_port = None
        self._udp_task = None
        self._voice_ssrc_refresh = False
        self.opus_bitrate = 18000
        self._current_url = None
        self._current_ogg = None
        self._track_title = ""
        self._track_channel = ""
        self._track_total_frames = 0
        self._track_current_frame = 0
        self._progress_task = None
        self._stopped_frame = 0
        self._volume = 100
        self._lyrics_enabled = False
        self._lyrics_data = []
        self._lyrics_task = None

    async def _send_chat_message(self, message):
        if self._send_chat:
            try:
                await self._send_chat(message)
            except Exception:
                pass

    async def _lyrics_loop(self):
        return

    def configure(self, login_data_raw=None, region=None):
        if login_data_raw:
            try:
                from voice import HELLXextract_garena_voice_data
                vd = HELLXextract_garena_voice_data(login_data_raw)
                for entry in vd.get("idc_servers", []):
                    _, port = entry["ip_port"].split(":")
                    if entry.get("idc") == "IDC2":
                        self.voice_port = int(port)
                    elif self.voice_port is None:
                        self.voice_port = int(port)
                w = vd.get("webrtc")
                if w and w.get("domains"):
                    self._sdk_verify_domain = w["domains"][0]
            except Exception as e:
                HELLXlog("VOICE", f"configure failed: {e}")
        if region and isinstance(region, str) and region.isalpha():
            self.region_prefix = region.upper()
            m = {
                'EUROPE': 'eu', 'VN': 'vn', 'SA': 'sa', 'BR': 'br',
                'ID': 'id', 'TW': 'tw', 'TH': 'th', 'SG': 'sg',
                'ME': 'me', 'IND': 'in', 'NA': 'na', 'LATAM': 'la',
            }
            self.ext_region = m.get(self.region_prefix, self.region_prefix.lower()[:2])

    def start(self, voice_region_id):
        self.voice_region_id = int(voice_region_id)
        if not self._voice_connect_task or self._voice_connect_task.done():
            self._voice_connect_task = asyncio.create_task(self._voice_connect())

    async def play(self, url):
        await self._play_yt(url)

    def stop(self):
        for t in (self._udp_task, self._progress_task, self._voice_ping_task, self._voice_connect_task):
            if t and not t.done():
                t.cancel()
        w = self._voice_writer
        if w:
            try:
                w.close()
            except Exception:
                pass
        self._voice_ip = self._voice_port = None

    async def _voice_connect(self):
        if not self.voice_region_id:
            HELLXlog("VOICE", "ERROR: No region_id")
            return
        self._voice_f5 = 0
        self._voice_f3 = 0x13e6
        import aiohttp as _aiohttp

        async def _read_voice_frame(reader, timeout):
            header = await asyncio.wait_for(reader.readexactly(4), timeout)
            frame_length = struct.unpack('>I', header)[0]
            if frame_length <= 0 or frame_length > 65536:
                raise ValueError(f"invalid voice frame length: {frame_length}")
            return await asyncio.wait_for(reader.readexactly(frame_length), timeout)

        sdk_token = None
        redirect_ip, redirect_port = None, None
        SDK_VERIFY_URL = f"https://{self._sdk_verify_domain}/sdk/sdk_verify"
        _SDK_VERIFY_PAYLOAD = bytes.fromhex(
            '0a8e010800100b180122074f6e65506c75732a013930cc80868c023a0961726d3634'
            '2d76386142004a2439313864346563382d383733332d343930622d626334362d643132'
            '666139396337383238522a464644353846423446373646363438433241354532314542'
            '4346413341414538314234433942374439375a05766f69636562064e45323231316802'
            '720471636f6d12800160ad4251d2f821e2701e5e1d8b607d2b34dcb0c512300ac3e5839'
            '6155780dc64686b20d05581c038ae28539fc3bc21ced330e31721e18e6c626972829f'
            '6878cb8ec7d95f2f7391bd25f9d7296f09f56f9bc5bccabaf10f09b58c39dc02c08995'
            'd6abe727d93bcea4123da86ad42f6500fa68e74ddc2ed2cb7af0aadd22d2ec93180120'
            '063800'
        )

        def _parse_sdk_response(data):
            nonlocal sdk_token, redirect_ip, redirect_port
            if len(data) < 4:
                return
            _vproto = HELLXdecode_proto(data)
            _f5 = _vproto.get('5')
            _candidates = _f5 if isinstance(_f5, list) else ([_f5] if _f5 else [])
            for _r in _candidates:
                if isinstance(_r, bytes):
                    _r = HELLXdecode_proto(_r)
                if isinstance(_r, dict):
                    _rip = _r.get('1')
                    _rport = _r.get('2')
                    if isinstance(_rip, str) and '.' in _rip and _rport:
                        redirect_ip = _rip
                        redirect_port = int(_rport)
                        break
            if not redirect_ip:
                m_ip = re.search(rb'([\d]{1,3}\.[\d]{1,3}\.[\d]{1,3}\.[\d]{1,3})', data)
                if m_ip:
                    redirect_ip = m_ip.group(1).decode()
            m_opus = re.search(rb'OPUS_BITRATE[\x00-\x20]{0,8}(\d{4,6})', data)
            if m_opus:
                _brate = int(m_opus.group(1).decode())
                if 8000 <= _brate <= 64000:
                    self.opus_bitrate = _brate
            _pos = 0
            while _pos < len(data) - 2:
                if data[_pos] == 0x12:
                    _p2 = _pos + 1; _vlen = 0; _shift = 0
                    while _p2 < len(data):
                        _b = data[_p2]; _vlen |= (_b & 0x7F) << _shift; _p2 += 1; _shift += 7
                        if not (_b & 0x80):
                            break
                    if _vlen == 128 and _p2 + 128 <= len(data):
                        sdk_token = data[_p2:_p2 + 128]
                        break
                _pos += 1

        try:
            _ssl_ctx = __import__('ssl').create_default_context()
            _ssl_ctx.check_hostname = False
            _ssl_ctx.verify_mode = __import__('ssl').CERT_NONE
            async with _aiohttp.ClientSession() as _sess:
                async with _sess.post(
                    SDK_VERIFY_URL,
                    data=_SDK_VERIFY_PAYLOAD,
                    headers={
                        "Host": self._sdk_verify_domain,
                        "Accept": "*/*",
                        "Accept-Encoding": "identity",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Content-Length": str(len(_SDK_VERIFY_PAYLOAD)),
                    },
                    ssl=_ssl_ctx,
                    timeout=_aiohttp.ClientTimeout(total=8),
                ) as _resp:
                    _rbody = await _resp.read()
                    if _resp.status == 200 and len(_rbody) > 4:
                        _parse_sdk_response(_rbody)
        except Exception as e:
            HELLXlog("VOICE", f"SDK verify HTTPS failed: {e}")

        if not redirect_ip or not redirect_port:
            HELLXlog("VOICE", "ERROR: No redirect from SDK verify")
            return

        try:
            r2, w2 = await asyncio.wait_for(asyncio.open_connection(redirect_ip, redirect_port), timeout=5.0)
        except Exception as e:
            HELLXlog("VOICE", f"Step2 failed: {e}")
            return

        redir_pkt = HELLXbuild_voice_redirect(self.uid, self.voice_region_id, self.region_prefix, self.ext_region)
        w2.write(redir_pkt)
        await w2.drain()
        voice_ip, voice_port = None, None
        try:
            header2 = await asyncio.wait_for(r2.readexactly(4), timeout=5.0)
            response_length = struct.unpack('>I', header2)[0]
            if 0 < response_length <= 65536:
                resp2 = header2 + await asyncio.wait_for(r2.readexactly(response_length), timeout=5.0)
                proto = HELLXdecode_proto(resp2[4:])
                ip_val = proto.get('1')
                port_val = proto.get('2')
                if isinstance(ip_val, str) and '.' in ip_val:
                    voice_ip = ip_val
                if isinstance(port_val, int):
                    voice_port = port_val
        except asyncio.TimeoutError:
            HELLXlog("VOICE", "Step2: timeout")
        w2.close()

        if not voice_ip or not voice_port:
            HELLXlog("VOICE", "ERROR: No voice IP from redirect")
            return

        try:
            r3, w3 = await asyncio.wait_for(asyncio.open_connection(voice_ip, voice_port), timeout=5.0)
        except Exception as e:
            HELLXlog("VOICE", f"Step3 failed: {e}")
            return

        self._voice_writer = w3
        self._voice_reader = r3
        auth3 = HELLXbuild_voice_auth(self.uid, self.voice_region_id, voice_port, self.region_prefix)
        w3.write(auth3[:4]); await w3.drain()
        w3.write(auth3[4:]); await w3.drain()

        try:
            resp3 = await _read_voice_frame(r3, 3.0)
            if resp3:
                _p = HELLXdecode_proto(resp3)
                self._voice_f3 = int(_p.get('3', 0x13e6))
                f5_value = _p.get('5', _p.get('13', 0))
                if isinstance(f5_value, dict):
                    f5_value = f5_value.get('1', 0)
                if isinstance(f5_value, list):
                    f5_value = f5_value[0] if f5_value else 0
                self._voice_f5 = int(f5_value) & 0xFFFFFFFF
        except (asyncio.TimeoutError, TypeError, ValueError):
            pass

        if self._voice_f5 == 0:
            asyncio.create_task(self._send_chat_message(
                "[FF3B30]Wrong IPs detected, please wait, i will handle!\n"
                "[00FFFF]Make bot leave and create a new team -> invite it.\n"
                "[FFD700]Leave command => @leave or @help  | @jmt8f"
            ))
            try:
                w3.close()
                await w3.wait_closed()
            except Exception:
                pass
            self._voice_writer = None
            self._voice_reader = None
            await asyncio.sleep(3)
            self._voice_connect_task = asyncio.create_task(self._voice_connect())
            return

        custom = HELLXbuild_voice_custom(self.uid, self.voice_region_id, mcu_ip=voice_ip, region_prefix=self.region_prefix)
        w3.write(custom[:4]); await w3.drain()
        w3.write(custom[4:]); await w3.drain()

        if self._voice_ping_task:
            self._voice_ping_task.cancel()
        self._voice_ping_task = asyncio.create_task(self._voice_ping_loop(w3, r3))
        self._voice_ip = voice_ip
        self._voice_port = voice_port

    async def _voice_ping_loop(self, writer, reader):
        try:
            while writer and not writer.transport.is_closing():
                await asyncio.sleep(5)
                try:
                    session_id = getattr(self, '_voice_f3', 0x0b)
                    ping_pkt = HELLXbuild_voice_ping(self.uid, self.voice_region_id, self.voice_port, session_id)
                    writer.write(ping_pkt)
                    await writer.drain()
                except Exception:
                    break
        except asyncio.CancelledError:
            pass

    async def _auto_progress_loop(self):
        try:
            await asyncio.sleep(15)
            while self._udp_task and not self._udp_task.done():
                if self._track_total_frames > 0:
                    frame = self._track_current_frame
                    total = self._track_total_frames
                    elapsed_s = int(frame * 0.02)
                    total_s = int(total * 0.02)
                    pct = min(frame / total, 1.0)
                    bar_len = 16
                    filled = int(bar_len * pct)
                    bar = "[00FFFF]" + "\u25a0" * filled + "[FFFFFF]" + "\u25a1" * (bar_len - filled)
                    elapsed_str = f"{elapsed_s // 60}:{elapsed_s % 60:02d}"
                    total_str = f"{total_s // 60}:{total_s % 60:02d}"
                    playing = not self._udp_task.done()
                    status = "[00FF7F]\u25b6" if playing else "[FF3B30]\u23f8"
                    await self._send_chat_message(
                        f"{status} [FFD700]{self._track_title[:38]}\n"
                        f"[FFFFFF]{self._track_channel[:30]}\n"
                        f"{bar}\n"
                        f"[00FFFF]{elapsed_str} [FFFFFF]/ [00FFFF]{total_str}  "
                        f"[FFD700]Vol:{self._volume}%"
                    )
                await asyncio.sleep(10)
        except asyncio.CancelledError:
            pass

    async def _voice_udp_loop(self, ip: str, port: int, encode_task=None, ogg_data: bytes = None, start_frame: int = 0):
        import socket as _sock
        udp_port = port + 2
        if ogg_data is None and encode_task is not None:
            ogg_data = await encode_task
        if not ogg_data:
            return
        frames = list(_ogg_opus_frames_bytes(ogg_data))
        converted = []
        for f in frames:
            if f[0] == 0x78:
                continue
            if f[0] == 0x4b and len(f) > 2 and f[1] == 0x01:
                converted.append(bytes([0x48]) + f[2:])
            else:
                converted.append(f)
        frames = converted
        udp = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
        magic = b'\x41\x6f'
        seq = random.randint(0, 0xFFFF)
        ts = random.randint(0, 0xFFFFFFFF)
        FRAME_SAMPLES = 0x3c0
        FRAME_DURATION = 0.020
        f3_val = getattr(self, '_voice_f3', 0x13e6)
        FIXED_2 = b'\x00\x00' + f3_val.to_bytes(2, 'big')
        mic_open = b'\x71\x5c\x35\x07\x00\x00\x00\x00\x80\x02\x00\x00\x00\x00' + f3_val.to_bytes(2, 'big')
        udp.setblocking(False)
        try:
            udp.sendto(mic_open, (ip, udp_port))
        except OSError:
            pass
        try:
            while True:
                seq_loop = seq
                ts_loop = ts
                loop_start = start_frame if seq_loop == seq else 0
                self._track_current_frame = loop_start
                next_send = _time.monotonic()
                for i in range(loop_start, len(frames)):
                    opus_frame = frames[i]
                    f5_val = getattr(self, '_voice_f5', 0)
                    FIXED_1 = f5_val.to_bytes(4, 'big')
                    header = struct.pack('>2sHI4s4s', magic, seq_loop & 0xFFFF, ts_loop & 0xFFFFFFFF, FIXED_1, FIXED_2)
                    try:
                        udp.sendto(header + opus_frame, (ip, udp_port))
                    except Exception:
                        pass
                    self._track_current_frame = i
                    seq_loop = (seq_loop + 1) & 0xFFFF
                    ts_loop = (ts_loop + FRAME_SAMPLES) & 0xFFFFFFFF
                    next_send += FRAME_DURATION
                    sleep_time = next_send - _time.monotonic()
                    if sleep_time > 0:
                        try:
                            await asyncio.sleep(sleep_time)
                        except asyncio.CancelledError:
                            self._stopped_frame = i
                            raise
                seq = seq_loop
                ts = ts_loop
                start_frame = 0
        except asyncio.CancelledError:
            pass
        finally:
            udp.close()

    async def _play_yt(self, url: str, lyrics: bool = False):
        self._current_url = url
        self._lyrics_enabled = lyrics
        if self._udp_task and not self._udp_task.done():
            self._udp_task.cancel()
            await asyncio.sleep(0.5)
        if not self._voice_ip or not self._voice_port:
            await self._send_chat_message("[00FFFF]⏳ جاري الاتصال بالصوت... انتظر")
            deadline = asyncio.get_running_loop().time() + 20.0
            while (not self._voice_ip or not self._voice_port) and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.25)
            if not self._voice_ip or not self._voice_port:
                await self._send_chat_message("[FF3B30]❌ فشل الاتصال بالصوت، جرب @play مرة ثانية")
                return
        wav_path = _tmp.mktemp(suffix='.wav')
        ogg_path = _tmp.mktemp(suffix='.opus')
        volume_val = self._volume / 100.0
        src_holder = {}

        def _encode():
            import glob as _glob
            raw_path = _tmp.mktemp()
            ffmpeg_path = _ffmpeg_executable()
            src_holder["src"] = _download_audio(url, raw_path, ffmpeg_path, self._track_title)
            raw_file = _find_output(raw_path)
            if not raw_file:
                raise Exception("ما نزل أي ملف صوت")
            r = subprocess.run([
                _ffmpeg_executable(), "-loglevel", "error", "-y",
                "-i", raw_file,
                "-ar", "16000", "-ac", "1",
                "-af", f"volume={volume_val},loudnorm=I=-16:TP=-1.5:LRA=11",
                wav_path,
            ], capture_output=True, text=True)
            if r.returncode != 0 or not os.path.exists(wav_path):
                HELLXlog("FFMPEG", (r.stderr or "")[-300:])
                raise Exception("فشل تحويل الصوت (ffmpeg)")
            try:
                os.unlink(raw_file)
            except Exception:
                pass
            subprocess.run([
                _ffmpeg_executable(), "-loglevel", "error", "-y", "-i", wav_path,
                "-c:a", "libopus", "-application", "voip",
                "-b:a", str(self.opus_bitrate), "-vbr", "off",
                "-frame_duration", "20", "-ar", "16000", "-ac", "1",
                "-f", "ogg", ogg_path,
            ], check=True)
            data = open(ogg_path, 'rb').read()
            for p in (wav_path, ogg_path):
                try:
                    os.unlink(p)
                except Exception:
                    pass
            return data

        loop = asyncio.get_running_loop()
        try:
            ogg_data = await loop.run_in_executor(None, _encode)
        except Exception as e:
            await self._send_chat_message(f"[FF3B30]❌ فشل التحميل: {str(e)[:60]}")
            return

        await self._send_chat_message(
            f"[00FF7F]▶ يشتغل الآن  [00FFFF]| @jmt8f\n"
            f"[FFD700]{self._track_title[:45]}\n"
            f"[FFFFFF]{self._track_channel[:30]}"
            + (f"\n[00FFFF]🎧 {src_holder['src']}" if src_holder.get("src") not in (None, "YouTube") else "")
        )
        self._current_ogg = ogg_data
        frames_preview = list(_ogg_opus_frames_bytes(ogg_data))
        self._track_total_frames = len(frames_preview)
        self._track_current_frame = 0
        self._udp_task = asyncio.create_task(
            self._voice_udp_loop(self._voice_ip, self._voice_port, ogg_data=ogg_data)
        )
        if self._progress_task and not self._progress_task.done():
            self._progress_task.cancel()
        self._progress_task = asyncio.create_task(self._auto_progress_loop())
