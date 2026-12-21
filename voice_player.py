# -*- coding: utf-8 -*-
"""RA7 MUSIC: إصلاح تنزيل الصوت فقط. لا يلمس ملفات الشات."""
from pathlib import Path
import ast
import re

target = Path(__file__).with_name("voice_player.py")
backup = target.with_name("voice_player.py.backup")

def replace(pattern, replacement, source, label):
    result, count = re.subn(pattern, replacement, source, count=1, flags=re.M | re.S)
    if count != 1:
        raise RuntimeError(f"لم أجد موضع {label} المتوقع مرة واحدة؛ لم يتم حفظ أي تعديل.")
    return result

def main():
    if not target.is_file():
        print("ضع هذا الملف بجانب voice_player.py.")
        return 1
    original = target.read_text(encoding="utf-8")
    updated = original

    updated = replace(
        r'        "--no-mtime",\n        "--ffmpeg-location", ffmpeg_path,\n        "-o", raw_path \+ "\.%\(ext\)s",\n        "--no-playlist", "--no-warnings",',
        '        "--no-mtime",\n        "--no-simulate",\n        "--ffmpeg-location", ffmpeg_path,\n        "-o", raw_path + ".%(ext)s",\n        "--print", "after_move:filepath",\n        "--no-playlist", "--no-warnings",',
        updated, "خيارات yt-dlp"
    )

    updated = replace(
        r'    if r\.returncode == 0:\n        HELLXlog\("YTDLP", f"\{label\}: OK"\)\n        return True, ""\n    err = \(r\.stderr or r\.stdout or ""\)\.strip\(\)\n    HELLXlog\("YTDLP", f"\{label\}: exit=\{r\.returncode\} \{err\[-400:\]\}"\)\n    return False, err',
        '    output = "\\n".join(part for part in (r.stdout or "", r.stderr or "") if part).strip()\n'
        '    if r.returncode == 0:\n'
        '        HELLXlog("YTDLP", f"{label}: OK output={output[-400:]}")\n'
        '        return True, output\n'
        '    HELLXlog("YTDLP", f"{label}: exit={r.returncode} {output[-400:]}")\n'
        '    return False, output',
        updated, "نتيجة تشغيل yt-dlp"
    )

    updated = replace(
        r'^def _find_output\(raw_path\):.*?^    return best$',
        'def _find_output(raw_path):\n'
        '    """اعثر على الملف الناتج وتجاهل الملفات المؤقتة."""\n'
        '    import glob as _glob\n'
        '    ignored = (".part", ".ytdl", ".temp", ".json", ".txt", ".vtt", ".jpg", ".png", ".webp")\n'
        '    candidates = [raw_path] + _glob.glob(raw_path + ".*")\n'
        '    best, size = None, 0\n'
        '    for path in candidates:\n'
        '        if path.endswith(ignored) or not os.path.isfile(path):\n'
        '            continue\n'
        '        try:\n'
        '            current_size = os.path.getsize(path)\n'
        '        except OSError:\n'
        '            continue\n'
        '        if current_size > size:\n'
        '            best, size = path, current_size\n'
        '    return best if size > 0 else None',
        updated, "دالة العثور على الملف"
    )

    updated = replace(
        r'^    def attempt\(extra, label\):.*?^        return False, err$',
        '    def attempt(extra, label):\n'
        '        _cleanup_partial(raw_path)\n'
        '        ok, output = _run_once(base + extra, label)\n'
        '        if ok:\n'
        '            for line in reversed((output or "").splitlines()):\n'
        '                candidate = line.strip().strip(chr(34)).strip(chr(39))\n'
        '                try:\n'
        '                    if candidate and os.path.isfile(candidate) and os.path.getsize(candidate) > 0:\n'
        '                        HELLXlog("YTDLP", f"{label}: output file={candidate}")\n'
        '                        return True, ""\n'
        '                except OSError:\n'
        '                    pass\n'
        '            found = _find_output(raw_path)\n'
        '            if found:\n'
        '                HELLXlog("YTDLP", f"{label}: detected file={found}")\n'
        '                return True, ""\n'
        '            err = "ERROR: yt-dlp returned success but no output file was found; " + (output or "no path reported")[-350:]\n'
        '            HELLXlog("YTDLP", f"{label}: {err}")\n'
        '        else:\n'
        '            err = output\n'
        '        _cleanup_partial(raw_path)\n'
        '        errs.append(err)\n'
        '        return False, err',
        updated, "محاولة التنزيل"
    )

    ast.parse(updated, filename=str(target))
    if backup.exists():
        print("النسخة الاحتياطية voice_player.py.backup موجودة بالفعل؛ لم يتم التعديل.")
        return 1
    backup.write_text(original, encoding="utf-8")
    try:
        target.write_text(updated, encoding="utf-8")
        ast.parse(target.read_text(encoding="utf-8"), filename=str(target))
    except Exception:
        target.write_text(original, encoding="utf-8")
        print("فشل التحقق؛ أعدت الملف الأصلي.")
        return 1

    print("تم تعديل voice_player.py فقط.")
    print("تم إنشاء voice_player.py.backup.")
    print("لم يتم لمس squad_bot.py أو chat_proto.py أو ملفات الشات.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
