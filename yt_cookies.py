# -*- coding: utf-8 -*-
"""كوكيز يوتيوب (اختياري) — يتعرف عليها من أي مصدر من هذي:

  1) YT_COOKIES       نص ملف cookies.txt كامل (Netscape) داخل متغير بيئة (مناسب لـ Railway)
  2) YT_COOKIES_B64   نفس الملف لكن base64 (لو المنصة تخرّب الأسطر)
  3) YT_COOKIES_FILE  مسار ملف cookies.txt
  4) cookies.txt      بجانب الكود، أو /data/cookies.txt

نكتب نسخة مؤقتة قابلة للكتابة لأن yt-dlp يحدّث الملف أثناء الاستخدام.
"""
import base64
import hashlib
import logging
import os
import tempfile

log = logging.getLogger("ra7.cookies")
BASE = os.path.dirname(os.path.abspath(__file__))
_HEADER = "# Netscape HTTP Cookie File\n"
_state = {"sig": None, "path": None}


def _raw_text():
    t = os.environ.get("YT_COOKIES", "").strip()
    if t:
        return t.replace("\\n", "\n").replace("\\t", "\t")
    b = os.environ.get("YT_COOKIES_B64", "").strip()
    if b:
        try:
            return base64.b64decode(b).decode("utf-8", "ignore")
        except Exception as e:
            log.warning("YT_COOKIES_B64 is not valid base64: %s", e)
    for p in (os.environ.get("YT_COOKIES_FILE", "").strip(),
              os.path.join(BASE, "cookies.txt"), "/data/cookies.txt"):
        if p and os.path.isfile(p):
            try:
                return open(p, encoding="utf-8", errors="ignore").read()
            except Exception as e:
                log.warning("cannot read %s: %s", p, e)
    return ""


def cookie_file():
    """مسار ملف كوكيز جاهز لـ yt-dlp، أو None إذا ما فيه كوكيز."""
    text = _raw_text().strip()
    if not text:
        return None
    sig = hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()
    if _state["sig"] == sig and _state["path"] and os.path.exists(_state["path"]):
        return _state["path"]
    if "youtube.com" not in text and "google.com" not in text:
        log.warning("cookies found but they do not contain youtube.com / google.com lines")
    if not text.startswith("# Netscape") and not text.startswith("# HTTP Cookie"):
        text = _HEADER + text
    path = os.path.join(tempfile.gettempdir(), "ra7_yt_cookies.txt")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.rstrip("\n") + "\n")
    try:
        os.chmod(path, 0o600)
    except Exception:
        pass
    n = sum(1 for l in text.splitlines() if l.strip() and not l.startswith("#") and "\t" in l)
    log.info("YouTube cookies loaded (%s entries)", n)
    _state["sig"], _state["path"] = sig, path
    return path
