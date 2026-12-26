# -*- coding: utf-8 -*-
"""
رسائل البوت داخل اللعبة مع بادئة @ وتوقيع @jmt8f
"""
import json
import logging
import os

log = logging.getLogger("messages")

_CFG_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_config.json")
PATH = os.environ.get("MESSAGES_PATH") or os.path.join(
    os.path.dirname(os.environ.get("CONFIG_PATH", _CFG_DEFAULT)), "bot_messages.json"
)

CATALOG = [
    ("help", "قائمة الأوامر (@help أو /help أو !help)",
     "[C][B][00FFFF]━━━━◆ [FFFFFF]RA7 TOP | @jmt8f [00FFFF]◆━━━━\n"
     "[C][00FF7F]قائمة أوامر بوت الفريق\n"
     "[B][FFD700]✦ [FFFFFF]الأوامر الأساسية [FFD700]✦\n"
     "[FFD700]@msg [FFFFFF]النص  [00FF7F]• [FFFFFF]البوت يكتب كلامك\n"
     "[FFD700]@info [FFFFFF]UID  [00FF7F]• [FF0000]تحت الصيانة 🛠\n"
     "[FFD700]@bio [FFFFFF]UID  [00FF7F]• [FF0000]تحت الصيانة 🛠\n"
     "[00FFFF]┄┄┄┄┄┄┄┄┄┄┄┄\n"
     "[B][00FFFF]▸ [FFFFFF]الموسيقى والبحث\n"
     "[FFD700]@play [FFFFFF]اسم أو رابط  [00FF7F]• [FFFFFF]بحث وتشغيل\n"
     "[FFD700]@search [FFFFFF]كلمات  [00FF7F]• [FFFFFF]عرض النتائج\n"
     "[FFD700]@next / @previous  [00FF7F]• [FFFFFF]التنقل بين النتائج\n"
     "[FFD700]@select [FFFFFF]رقم  [00FF7F]• [FFFFFF]تشغيل النتيجة\n"
     "[00FFFF]┄┄┄┄┄┄┄┄┄┄┄┄\n"
     "[B][00FF7F]▸ [FFFFFF]التحكم بالصوت\n"
     "[FFD700]@stop [00FF7F]• [FFFFFF]إيقاف مؤقت  [00FFFF]| [FFD700]@resume [00FF7F]• [FFFFFF]متابعة\n"
     "[FFD700]@status [00FF7F]• [FFFFFF]الحالية  [00FFFF]| [FFD700]@sound [FFFFFF]1-200\n"
     "[00FFFF]┄┄┄┄┄┄┄┄┄┄┄┄\n"
     "[B][00FFFF]▸ [FFFFFF]الرقصات والفريق\n"
     "[FFD700]@dance [FFFFFF]اسم/رقم  [00FF7F]• [FFFFFF]تشغيل رقصة\n"
     "[FFD700]@em [00FF7F]• [FFFFFF]الكل  [00FFFF]| [FFD700]@evo_list [00FF7F]• [FFFFFF]القائمة\n"
     "[FFD700]@3 / @5 / @6  [00FF7F]• [FFFFFF]إنشاء فريق ودعوتك\n"
     "[FFD700]@kl [FFFFFF]ID الرابطة  [00FF7F]• [FFFFFF]معلومات الرابطة والأعضاء\n"
     "[00FFFF]┄┄┄┄┄┄┄┄┄┄┄┄\n"
     "[B][00FFFF]▸ [FFFFFF]معلومات اللاعبين\n"
     "[FFD700]@check [FFFFFF]UID  [00FF7F]• [FFFFFF]فحص الحظر عبر خدمة خارجية\n"
     "[FF0000]@leave  [00FF7F]• [FFFFFF]مغادرة البوت\n"
     "[C][00FFFF]━━━ [FFFFFF]BY @jmt8f [00FFFF]━━━", ()),
    ("play_usage", "طريقة @play لو كتبه بدون اسم",
     "[FF0000]اكتب كذا:\n[FFD700]@play اسم الأغنية\n[FFD700]@play رابط يوتيوب  [00FFFF]| @jmt8f", ()),
    ("searching", "جاري البحث عن الأغنية",
     "[00FFFF]🔎 جاري البحث عن أغنية...\n[FFFFFF]{query}", ("query",)),
    ("not_found", "ما لقى الأغنية", "[FF0000]❌ ما لقيت الأغنية، جرب اسم ثاني  [00FFFF]| @jmt8f", ()),
    ("found_loading", "لقى الأغنية وجاري التحميل",
     "[00FF7F]✅ لقيتها:\n[FFFFFF]{title}\n[FFD700]⏳ جاري التحميل... انتظر شوي", ("title",)),
    ("now_playing", "بدأ التشغيل",
     "[00FF7F]▶ يشتغل الآن  [00FFFF]| @jmt8f\n[FFD700]{title}\n[FFFFFF]{channel}", ("title", "channel")),
    ("voice_connecting", "جاري الاتصال بالصوت", "[00FFFF]⏳ جاري الاتصال بالصوت... انتظر", ()),
    ("voice_failed", "فشل الاتصال بالصوت", "[FF0000]❌ فشل الاتصال بالصوت، جرب @play مرة ثانية  [00FFFF]| @jmt8f", ()),
    ("download_failed", "فشل تحميل الأغنية", "[FF0000]❌ فشل التحميل: {error}", ("error",)),
    ("play_failed", "تعذر تشغيل الصوت", "[FF0000]❌ تعذر تشغيل الصوت، جرب مرة ثانية  [00FFFF]| @jmt8f", ()),
    ("stopped", "إيقاف مؤقت للأغنية",
     "[FF0000]Stopped at {pos} / {total}\n[FFD700]{title}\n[00FFFF]@resume للمتابعة  | @jmt8f", ("pos", "total", "title")),
    ("resumed", "متابعة الأغنية", "[00FFFF]▶ {title}  [00FF7F]| @jmt8f", ("title",)),
    ("nothing_playing", "ما في شي شغال", "[FF0000]ما في شي شغال.  [00FFFF]| @jmt8f", ()),
    ("nothing_to_resume", "ما في شي يكمله", "[FF0000]ما في شي أكمله.  [00FFFF]| @jmt8f", ()),
    ("no_music", "@status وما في موسيقى", "[FFD700]ما في موسيقى. جرب @play [اسم أغنية]  [00FFFF]| @jmt8f", ()),
    ("volume", "تغيير مستوى الصوت", "[00FFFF]Volume {volume}%\n[FFD700]يتغير مع الأغنية الجاية.  | @jmt8f", ("volume",)),
    ("usage_sound", "طريقة @sound", "[FF0000]Usage: @sound [1-200]  [00FFFF]| @jmt8f", ()),
    ("search_none", "البحث ما رجع نتائج", "[FF0000]ما لقيت نتائج.  [00FFFF]| @jmt8f", ()),
    ("search_page", "نتيجة بحث",
     "[00FFFF]🔎 {i}/{n}  [00FF7F]| @jmt8f\n[FFFFFF]{title}\n[00FFFF]{channel} • {duration}\n[FFD700]@select {i} للتشغيل , @next , @previous",
     ("i", "n", "title", "channel", "duration")),
    ("usage_search", "طريقة @search", "[FF0000]Usage: @search [كلمات]  [00FFFF]| @jmt8f", ()),
    ("usage_select", "طريقة @select", "[FF0000]Usage: @select [number]  [00FFFF]| @jmt8f", ()),
    ("invalid_selection", "رقم نتيجة غلط", "[FF0000]Invalid selection.  [00FFFF]| @jmt8f", ()),
    ("no_results_yet", "@next أو @previous قبل البحث", "[FF0000]No search results. Use @search first.  [00FFFF]| @jmt8f", ()),
    ("last_result", "آخر نتيجة", "[00FFFF]آخر نتيجة.  | @jmt8f", ()),
    ("first_result", "أول نتيجة", "[FF0000]أول نتيجة.  [00FFFF]| @jmt8f", ()),
    ("usage_dance", "طريقة @dance", "[FF0000]Usage: @dance [name or id] [uid]  [00FFFF]| @jmt8f", ()),
    ("dance_unknown", "رقصة مو معروفة", "[FF0000]رقصة مو معروفة: {name}\n[FFD700]اكتب @evo_list  [00FFFF]| @jmt8f", ("name",)),
    ("dance_sent", "تم إرسال الرقصة", "[00FFFF]💃 تم إرسال الرقصة.  | @jmt8f", ()),
    ("dance_busy", "الرقص شغال", "[FF0000]الرقص شغال، اكتب @stop أول.  [00FFFF]| @jmt8f", ()),
    ("dance_none", "ما في لاعبين أو رقصات", "[FF0000]ما لقيت لاعبين أو رقصات.  [00FFFF]| @jmt8f", ()),
    ("dance_started", "بدأ رقص كل الرقصات",
     "[00FF7F]💃 بيرقص {players} لاعب بـ {count} رقصة\n[FFD700]@stop للإيقاف  [00FFFF]| @jmt8f", ("players", "count")),
    ("dance_done", "خلصت كل الرقصات", "[00FF7F]✅ خلصت كل الرقصات.  [00FFFF]| @jmt8f", ()),
    ("dance_stopped", "إيقاف الرقص", "[FF0000]⏹ تم إيقاف الرقص.  [00FFFF]| @jmt8f", ()),
    ("team_creating", "جاري إنشاء فريق", "[00FFFF]🔄 جاري إنشاء فريق {size} لاعبين...  | @jmt8f", ("size",)),
    ("no_id", "ما قدر يعرف ايدي اللاعب", "[FF0000]ما قدرت أعرف ايديك  [00FFFF]| @jmt8f", ()),
    ("bye", "عند @leave", "[FF0000]⏹ Bye! 👋  [00FFFF]| @jmt8f", ()),
    ("idle_leave", "يطلع بسبب عدم النشاط", "[FFD700]ما في نشاط، بطلع من الفريق 👋  [00FFFF]| @jmt8f", ()),
    ("error_generic", "خطأ عام", "[FF0000]صار خطأ، جرب مرة ثانية.  [00FFFF]| @jmt8f", ()),
    ("friend_help", "قائمة أوامر البوت الصديق (/help في الخاص)",
     "[00FFFF]🤖 بوت صديق  [00FF7F]| @jmt8f\n[FFD700]/3 /5 /6  ← ينشئ فريق ويدعوك\n[FFD700]/dance كود uid... رقم  ← رقصة للاعبين\n"
     "[FFD700]/evo كود uid... رقم  ← رقصة إيفو\n[00FF7F]/evos كود uid  ← كل الرقصات بدون توقف (للأدمن)\n"
     "[00FF7F]/stop  ← إيقاف /evos\n[FFFFFF]ادعُني لفريقك واكتب @help للموسيقى", ()),
    ("friend_working", "البوت الصديق: جاري التنفيذ", "[00FFFF]🔄 {text}", ("text",)),
    ("friend_ok", "البوت الصديق: تم", "[00FF7F]✅ {text}  [00FFFF]| @jmt8f", ("text",)),
    ("friend_fail", "البوت الصديق: فشل", "[FF0000]❌ {text}  [00FFFF]| @jmt8f", ("text",)),
    ("friend_usage_dance", "البوت الصديق: صيغة /dance و /evo",
     "[FF0000]الصيغة: /{name} كود_الفريق uid1 uid2 رقم_الرقصة  [00FFFF]| @jmt8f", ("name",)),
    ("friend_usage_evos", "البوت الصديق: صيغة /evos", "[FF0000]الصيغة: /evos كود_الفريق uid  [00FFFF]| @jmt8f", ()),
    ("friend_no_admin", "البوت الصديق: أمر للأدمن فقط", "[FF0000]هذا الأمر للأدمن فقط  [00FFFF]| @jmt8f", ()),
    ("private_help", "رد البوت على الخاص",
     "[B][C][00FFFF]أهلاً! أنا بوت موسيقى  [00FF7F]| @jmt8f\n[B][C][FFD700]ادعُني لفريقك، وبعد ما أدخل اكتب @help في شات الفريق\n"
     "[B][C][00FF7F]@5 / @3 / @6 ← أنشئ لك فريق وأدعوك", ()),
    # رسائل جديدة في آخر القائمة حتى لا يتغير ترقيم القديمة
    ("msg_send", "رسالة أمر @msg", "{text}", ("text",)),
    ("usage_msg", "طريقة @msg", "[FF0000]الصيغة: @msg النص  [00FFFF]| @jmt8f", ()),
    ("maintenance", "أمر تحت الصيانة", "[FFD700]🛠 الأمر @{name} تحت الصيانة حالياً  [00FFFF]| @jmt8f", ("name",)),
]

_INDEX = {c[0]: i for i, c in enumerate(CATALOG)}
_over = {}


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def load():
    global _over
    try:
        with open(PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        _over = {k: v for k, v in data.items() if k in _INDEX and isinstance(v, str)}
    except FileNotFoundError:
        _over = {}
    except Exception as e:
        log.warning("messages load failed: %s", e)
        _over = {}


def save():
    try:
        os.makedirs(os.path.dirname(PATH) or ".", exist_ok=True)
        with open(PATH, "w", encoding="utf-8") as f:
            json.dump(_over, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        log.warning("messages save failed: %s", e)
        return False


def text(key):
    tpl = _over.get(key, CATALOG[_INDEX[key]][2])
    # Older bot_messages.json files may override the help text and hide newer commands.
    if key == "help" and key in _over:
        lines = [l for l in tpl.split("\n") if "@info " not in l and "@bio " not in l]
        tpl = "\n".join(lines).rstrip()
        required = (
            "[FFD700]@msg [FFFFFF]النص  [00FF7F]• [FFFFFF]البوت يكتب كلامك",
            "[FFD700]@info [FFFFFF]UID  [00FF7F]• [FF0000]تحت الصيانة 🛠",
            "[FFD700]@bio [FFFFFF]UID  [00FF7F]• [FF0000]تحت الصيانة 🛠",
            "[FFD700]@kl [FFFFFF]ID الرابطة  [00FF7F]• [FFFFFF]معلومات الرابطة والأعضاء",
            "[FFD700]@check [FFFFFF]UID  [00FF7F]• [FFFFFF]فحص الحظر",
        )
        for line in required:
            command = line.split()[0].lower()
            if command not in tpl.lower():
                tpl += "\n" + line
    return tpl


def t(key, **kw):
    tpl = text(key)
    try:
        return tpl.format_map(_Safe(kw))
    except Exception:
        return tpl


def count():
    return len(CATALOG)


def info(num):
    if not (1 <= num <= len(CATALOG)):
        return None
    return CATALOG[num - 1]


def is_modified(key):
    return key in _over


def validate(num, new_text):
    import string
    allowed = set(info(num)[3])
    try:
        names = {f[1] for f in string.Formatter().parse(new_text) if f[1] is not None}
    except ValueError:
        return "الأقواس { } غير متوازنة"
    bad = sorted(n for n in names if n not in allowed)
    if bad:
        ok = ", ".join("{" + a + "}" for a in allowed) or "ما فيها متغيرات"
        return "متغير غير مسموح: " + ", ".join("{" + b + "}" for b in bad) + f"\nالمتاح لهذي الرسالة: {ok}"
    return None


def set_text(num, new_text):
    key = CATALOG[num - 1][0]
    _over[key] = new_text
    return save()


def reset(num):
    key = CATALOG[num - 1][0]
    _over.pop(key, None)
    return save()


load()
