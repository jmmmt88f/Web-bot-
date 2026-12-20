# -*- coding: utf-8 -*-
"""
رسائل بوت فري فاير داخل اللعبة — هوية RA7 TOP
الثيم الحالي: نار ذهبي
كل رسالة لها رقم، وتتعدل من تيليجرام بـ /change
(تنحفظ في bot_messages.json بجانب ملف الإعدادات، أو في MESSAGES_PATH)
ألوان فري فاير:
  [FFAA00] ذهبي   [FF6B00] برتقالي ناري   [FFD54F] أصفر فاتح
  [00E676] أخضر   [00D4FF] سماوي         [FF3B30] أحمر
  [FFFFFF] أبيض   [C8D0DC] رمادي فضي     [B] عريض  [C] توسيط
"""
import json
import logging
import os

log = logging.getLogger("messages")

_CFG_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_config.json")
PATH = os.environ.get("MESSAGES_PATH") or os.path.join(
    os.path.dirname(os.environ.get("CONFIG_PATH", _CFG_DEFAULT)), "bot_messages.json")

# (المفتاح، الوصف، النص الافتراضي، المتغيرات المسموحة). الرقم = ترتيبه في القائمة
CATALOG = [
    ("help", "قائمة الأوامر (!help)",
     "[C][B][FFAA00]━━━━◆ [FFFFFF]RA7 TOP [FFAA00]◆━━━━\n"
     "[C][FF6B00]قائمة أوامر بوت الفريق\n"
     "[B][FFAA00]▸ [FFFFFF]الموسيقى والبحث\n"
     "[FFD54F]!play [C8D0DC]اسم أو رابط  [FF6B00]• [FFFFFF]بحث وتشغيل\n"
     "[FFD54F]!search [C8D0DC]كلمات  [FF6B00]• [FFFFFF]عرض النتائج\n"
     "[FFD54F]!next / !previous  [FF6B00]• [FFFFFF]التنقل بين النتائج\n"
     "[FFD54F]!select [C8D0DC]رقم  [FF6B00]• [FFFFFF]تشغيل النتيجة\n"
     "[B][00E676]▸ [FFFFFF]التحكم بالصوت\n"
     "[FFD54F]!stop [FF6B00]• [FFFFFF]إيقاف مؤقت  [C8D0DC]| [FFD54F]!resume [FF6B00]• [FFFFFF]متابعة\n"
     "[FFD54F]!status [FF6B00]• [FFFFFF]الحالية  [C8D0DC]| [FFD54F]!sound [C8D0DC]1-200\n"
     "[B][FF6B00]▸ [FFFFFF]الرقصات والفريق\n"
     "[FFD54F]!dance [C8D0DC]اسم/رقم  [FF6B00]• [FFFFFF]تشغيل رقصة\n"
     "[FFD54F]!em [FF6B00]• [FFFFFF]الكل  [C8D0DC]| [FFD54F]!evo_list [FF6B00]• [FFFFFF]القائمة\n"
     "[FFD54F]!3 / !5 / !6  [FF6B00]• [FFFFFF]إنشاء فريق ودعوتك\n"
     "[FF3B30]!leave  [FF6B00]• [FFFFFF]مغادرة البوت\n"
     "[C][FFAA00]━━━━━━━━━━━━━━━━━",
     ()),
    ("play_usage", "طريقة !play لو كتبه بدون اسم",
     "[B][FFAA00]◆ [FFFFFF]RA7 TOP [FFAA00]• [FF6B00]طريقة التشغيل\n"
     "[FFD54F]!play [FFFFFF]اسم الأغنية\n"
     "[FFD54F]!play [FFFFFF]رابط يوتيوب\n"
     "[C8D0DC]مثال: [FFD54F]!play شيلة حماس",
     ()),
    ("searching", "جاري البحث عن الأغنية",
     "[B][FFAA00]◆ [00D4FF]جاري البحث الآن...\n"
     "[FFFFFF]{query}\n"
     "[C8D0DC]الانتظار لحظات • RA7 TOP",
     ("query",)),
    ("not_found", "ما لقى الأغنية",
     "[B][FF3B30]✕ [FFFFFF]لم يتم العثور على الأغنية\n[C8D0DC]جرّب البحث باسم آخر أو أوضح",
     ()),
    ("found_loading", "لقى الأغنية وجاري التحميل",
     "[B][00E676]✓ [FFFFFF]تم العثور على الأغنية\n"
     "[FFD54F]{title}\n"
     "[C8D0DC]جاري التجهيز للتشغيل... انتظر لحظة",
     ("title",)),
    ("now_playing", "بدأ التشغيل",
     "[C][B][FFAA00]━━━◆ [FFFFFF]RA7 TOP [FFAA00]◆━━━\n"
     "[C][B][00E676]▶ [FFFFFF]يشتغل الآن\n"
     "[C][FFD54F]{title}\n"
     "[C][C8D0DC]{channel}\n"
     "[C][FFAA00]━━━━━━━━━━━━━━━━",
     ("title", "channel")),
    ("voice_connecting", "جاري الاتصال بالصوت",
     "[B][00D4FF]▸ [FFFFFF]جاري الاتصال بقناة الصوت...\n[C8D0DC]يرجى الانتظار لحظات",
     ()),
    ("voice_failed", "فشل الاتصال بالصوت",
     "[B][FF3B30]✕ [FFFFFF]تعذر الاتصال بقناة الصوت\n[C8D0DC]أعد المحاولة باستخدام [FFD54F]!play",
     ()),
    ("download_failed", "فشل تحميل الأغنية",
     "[B][FF3B30]✕ [FFFFFF]فشل تحميل المقطع الصوتي\n[C8D0DC]السبب: [FF6B00]{error}",
     ("error",)),
    ("play_failed", "تعذر تشغيل الصوت",
     "[B][FF3B30]✕ [FFFFFF]تعذر تشغيل الصوت حالياً\n[C8D0DC]جرّب إعادة الأمر مرة أخرى",
     ()),
    ("stopped", "إيقاف مؤقت للأغنية",
     "[B][FF6B00]⏸ [FFFFFF]تم الإيقاف المؤقت  [C8D0DC]({pos} / {total})\n"
     "[FFD54F]{title}\n"
     "[C8D0DC]للمتابعة اكتب [00E676]!resume",
     ("pos", "total", "title")),
    ("resumed", "متابعة الأغنية",
     "[B][00E676]▶ [FFFFFF]تمت متابعة التشغيل\n[FFD54F]{title}",
     ("title",)),
    ("nothing_playing", "ما في شي شغال",
     "[B][FF6B00]▸ [FFFFFF]لا يوجد أي مقطع قيد التشغيل حالياً",
     ()),
    ("nothing_to_resume", "ما في شي يكمله",
     "[B][FF6B00]▸ [FFFFFF]لا يوجد مقطع متوقف لاستكماله",
     ()),
    ("no_music", "!status وما في موسيقى",
     "[B][FFAA00]◆ [FFFFFF]لا توجد موسيقى حالياً\n[C8D0DC]للتشغيل اكتب: [FFD54F]!play [FFFFFF]اسم الأغنية",
     ()),
    ("volume", "تغيير مستوى الصوت",
     "[B][00D4FF]▸ [FFFFFF]تم ضبط مستوى الصوت على [FFAA00]{volume}%\n[C8D0DC]يُطبّق التغيير مع الأغنية القادمة",
     ("volume",)),
    ("usage_sound", "طريقة !sound",
     "[B][FF6B00]▸ [FFFFFF]طريقة ضبط الصوت: [FFD54F]!sound [1-200]\n[C8D0DC]مثال: [FFD54F]!sound 120",
     ()),
    ("search_none", "البحث ما رجع نتائج",
     "[B][FF3B30]✕ [FFFFFF]لا توجد نتائج مطابقة لبحثك\n[C8D0DC]جرّب كلمات بحث مختلفة",
     ()),
    ("search_page", "نتيجة بحث",
     "[B][FFAA00]━━◆ [FFFFFF]RA7 TOP [FFAA00]• [FFD54F]نتيجة {i} من {n} [FFAA00]◆━━\n"
     "[B][FFFFFF]{title}\n"
     "[00D4FF]{channel}  [C8D0DC]•  [FF6B00]{duration}\n"
     "[FFD54F]!select {i} [C8D0DC]للتشغيل  |  [FFD54F]!next  [C8D0DC]|  [FFD54F]!previous",
     ("i", "n", "title", "channel", "duration")),
    ("usage_search", "طريقة !search",
     "[B][FF6B00]▸ [FFFFFF]طريقة البحث: [FFD54F]!search [FFFFFF]اسم الأغنية\n[C8D0DC]مثال: [FFD54F]!search ريمكس حماس",
     ()),
    ("usage_select", "طريقة !select",
     "[B][FF6B00]▸ [FFFFFF]طريقة الاختيار: [FFD54F]!select [FFFFFF]رقم النتيجة\n[C8D0DC]مثال: [FFD54F]!select 1",
     ()),
    ("invalid_selection", "رقم نتيجة غلط",
     "[B][FF3B30]✕ [FFFFFF]رقم النتيجة غير صحيح\n[C8D0DC]اختر رقماً موجوداً في نتائج البحث",
     ()),
    ("no_results_yet", "!next أو !previous قبل البحث",
     "[B][FF6B00]▸ [FFFFFF]لا توجد نتائج بحث حالياً\n[C8D0DC]استخدم [FFD54F]!search [C8D0DC]أولاً لعرض النتائج",
     ()),
    ("last_result", "آخر نتيجة",
     "[B][FFAA00]◆ [FFFFFF]وصلت إلى آخر نتيجة في القائمة",
     ()),
    ("first_result", "أول نتيجة",
     "[B][FFAA00]◆ [FFFFFF]أنت الآن عند أول نتيجة في القائمة",
     ()),
    ("usage_dance", "طريقة !dance",
     "[B][FF6B00]▸ [FFFFFF]طريقة الرقصة: [FFD54F]!dance [FFFFFF]اسم أو رقم [C8D0DC][UID]\n[C8D0DC]لعرض الأسماء اكتب [FFD54F]!evo_list",
     ()),
    ("dance_unknown", "رقصة مو معروفة",
     "[B][FF3B30]✕ [FFFFFF]الرقصة غير موجودة: [FF6B00]{name}\n[C8D0DC]لعرض كل الرقصات اكتب [FFD54F]!evo_list",
     ("name",)),
    ("dance_sent", "تم إرسال الرقصة",
     "[B][00E676]✓ [FFFFFF]تم تنفيذ الرقصة بنجاح [FFAA00]◆ RA7 TOP",
     ()),
    ("dance_busy", "الرقص شغال",
     "[B][FF6B00]▸ [FFFFFF]يوجد عرض رقص قيد التشغيل حالياً\n[C8D0DC]اكتب [FF3B30]!stop [C8D0DC]لإيقافه أولاً",
     ()),
    ("dance_none", "ما في لاعبين أو رقصات",
     "[B][FF3B30]✕ [FFFFFF]لم يتم العثور على لاعبين أو رقصات متاحة",
     ()),
    ("dance_started", "بدأ رقص كل الرقصات",
     "[C][B][FFAA00]━━◆ [FFFFFF]RA7 TOP [FFAA00]◆━━\n"
     "[C][B][00E676]▶ [FFFFFF]انطلاق عرض الرقصات\n"
     "[C][FFD54F]{players} [FFFFFF]لاعب  [FF6B00]•  [FFD54F]{count} [FFFFFF]رقصة\n"
     "[C][C8D0DC]لإيقاف العرض اكتب [FF3B30]!stop",
     ("players", "count")),
    ("dance_done", "خلصت كل الرقصات",
     "[B][00E676]✓ [FFFFFF]اكتملت جميع الرقصات بنجاح [FFAA00]◆",
     ()),
    ("dance_stopped", "إيقاف الرقص",
     "[B][FF6B00]⏹ [FFFFFF]تم إيقاف عرض الرقصات",
     ()),
    ("team_creating", "جاري إنشاء فريق",
     "[B][FFAA00]◆ [FFFFFF]RA7 TOP [FFAA00]• [00D4FF]جاري إنشاء الفريق\n[FFFFFF]الحجم: [FFD54F]{size} [FFFFFF]لاعبين • ستصلك الدعوة حالاً",
     ("size",)),
    ("no_id", "ما قدر يعرف ايدي اللاعب",
     "[B][FF3B30]✕ [FFFFFF]تعذر قراءة معرّف اللاعب (UID)\n[C8D0DC]حاول إرسال الأمر مرة أخرى",
     ()),
    ("bye", "عند !leave",
     "[C][B][FFAA00]━━◆ [FFFFFF]RA7 TOP [FFAA00]◆━━\n"
     "[C][FFFFFF]شكراً لاستخدامك البوت\n"
     "[C][FF6B00]تمت مغادرة الفريق • نراك قريباً",
     ()),
    ("idle_leave", "يطلع بسبب عدم النشاط",
     "[B][FFAA00]◆ [FFFFFF]RA7 TOP\n[C8D0DC]تمت المغادرة بسبب عدم النشاط • ادعُني في أي وقت",
     ()),
    ("error_generic", "خطأ عام",
     "[B][FF3B30]✕ [FFFFFF]حدث خطأ غير متوقع\n[C8D0DC]يرجى المحاولة مرة أخرى بعد قليل",
     ()),
    ("friend_help", "قائمة أوامر البوت الصديق (/help في الخاص)",
     "[C][B][FFAA00]━━━━◆ [FFFFFF]RA7 TOP [FFAA00]◆━━━━\n"
     "[C][FF6B00]أوامر البوت الصديق\n"
     "[FFD54F]/3 /5 /6  [FF6B00]• [FFFFFF]إنشاء فريق ودعوتك\n"
     "[FFD54F]/dance [C8D0DC]كود uid رقم  [FF6B00]• [FFFFFF]رقصة للاعبين\n"
     "[FFD54F]/evo [C8D0DC]كود uid رقم  [FF6B00]• [FFFFFF]رقصة إيفو\n"
     "[00E676]/evos [C8D0DC]كود uid  [FF6B00]• [FFFFFF]كل الرقصات (للأدمن)\n"
     "[00E676]/stop  [FF6B00]• [FFFFFF]إيقاف عرض /evos\n"
     "[C][C8D0DC]ادعُني لفريقك واكتب [FFD54F]!help [C8D0DC]للموسيقى\n"
     "[C][FFAA00]━━━━━━━━━━━━━━━━━",
     ()),
    ("friend_working", "البوت الصديق: جاري التنفيذ",
     "[B][00D4FF]▸ [FFFFFF]جاري التنفيذ: [FFD54F]{text}",
     ("text",)),
    ("friend_ok", "البوت الصديق: تم",
     "[B][00E676]✓ [FFFFFF]{text}",
     ("text",)),
    ("friend_fail", "البوت الصديق: فشل",
     "[B][FF3B30]✕ [FFFFFF]{text}",
     ("text",)),
    ("friend_usage_dance", "البوت الصديق: صيغة /dance و /evo",
     "[B][FF6B00]▸ [FFFFFF]الصيغة الصحيحة:\n[FFD54F]/{name} [FFFFFF]كود_الفريق uid1 uid2 رقم_الرقصة",
     ("name",)),
    ("friend_usage_evos", "البوت الصديق: صيغة /evos",
     "[B][FF6B00]▸ [FFFFFF]الصيغة الصحيحة:\n[FFD54F]/evos [FFFFFF]كود_الفريق uid",
     ()),
    ("friend_no_admin", "البوت الصديق: أمر للأدمن فقط",
     "[B][FF3B30]✕ [FFFFFF]هذا الأمر مخصص للأدمن فقط",
     ()),
    ("private_help", "رد البوت على الخاص",
     "[C][B][FFAA00]━━━━◆ [FFFFFF]RA7 TOP [FFAA00]◆━━━━\n"
     "[C][B][FFFFFF]أهلاً بك في بوت الموسيقى والرقصات\n"
     "[C][FFD54F]ادعُني لفريقك ثم اكتب !help في شات الفريق\n"
     "[C][00E676]/3 /5 /6 [C8D0DC]• [FFFFFF]لإنشاء فريق ودعوتك فوراً\n"
     "[C][FFAA00]━━━━━━━━━━━━━━━━━",
     ()),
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
    """النص الحالي (المعدّل أو الافتراضي) بدون تعبئة المتغيرات"""
    return _over.get(key, CATALOG[_INDEX[key]][2])


def t(key, **kw):
    tpl = text(key)
    try:
        return tpl.format_map(_Safe(kw))
    except Exception:
        return tpl


def count():
    return len(CATALOG)


def info(num):
    """(key, label, default, allowed_vars) لرقم الرسالة (يبدأ من 1) أو None"""
    if not (1 <= num <= len(CATALOG)):
        return None
    return CATALOG[num - 1]


def is_modified(key):
    return key in _over


def validate(num, new_text):
    """يرجع رسالة خطأ أو None. نمنع المتغيرات الغير معروفة للرسالة"""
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
