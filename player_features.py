# -*- coding: utf-8 -*-
"""أوامر معلومات اللاعب العامة؛ لا تطلب كلمات مرور ولا تغيّر الحسابات."""
from __future__ import annotations
import httpx
INFO_API_URL = "https://kiradevx-info.kiradev.workers.dev"
CHECK_API_URL = "https://kiradevx-check.kiradev.workers.dev"

async def _get_json(url: str, params=None):
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
            response = await client.get(url, params=params)
            try: data = response.json()
            except Exception: data = {}
            return response.status_code, data if isinstance(data, dict) else {}
    except Exception:
        return 0, {}

async def player_info(uid: str) -> str:
    status, data = await _get_json(f"{INFO_API_URL}/{uid}")
    rows = data.get("basicinfo") or []
    if status not in (200, 201) or not rows or not isinstance(rows[0], dict):
        return "[FF5555]تعذر جلب معلومات اللاعب من المصدر حالياً."
    p = rows[0]
    name = str(p.get("username") or "غير متوفر").replace("\n", " ")[:48]
    region = str(p.get("region") or "غير متوفر")[:20]
    return ("[C][00FFFF]━━━━◆ [FFFFFF]معلومات اللاعب [00FFFF]◆━━━━\n"
            f"[FFD700]الاسم: [FFFFFF]{name}\n[FFD700]UID: [FFFFFF]{uid}\n"
            f"[FFD700]المستوى: [FFFFFF]{p.get('level', 'غير متوفر')}\n"
            f"[FFD700]المنطقة: [FFFFFF]{region}\n"
            f"[FFD700]الإعجابات: [FFFFFF]{p.get('likes', 'غير متوفر')}\n"
            "[00FFFF]━━━━━━━━━━━━━━━━━━━━")

async def player_bio(uid: str) -> str:
    status, data = await _get_json(f"{INFO_API_URL}/{uid}")
    rows = data.get("basicinfo") or []
    if status not in (200, 201) or not rows or not isinstance(rows[0], dict):
        return "[FF5555]تعذر جلب النبذة حالياً."
    bio = str(rows[0].get("bio") or "لا توجد نبذة").replace("\n", " ")[:240]
    return ("[C][00FFFF]━━━━◆ [FFFFFF]نبذة اللاعب [00FFFF]◆━━━━\n"
            f"[FFD700]UID: [FFFFFF]{uid}\n[FFFFFF]{bio}\n[00FFFF]━━━━━━━━━━━━━━━━━━━━")

async def player_check(uid: str) -> str:
    status, data = await _get_json(f"{CHECK_API_URL}/check", {"uid": uid})
    if status not in (200, 201) or "banned" not in data:
        return "[FFAA00]خدمة التحقق غير متاحة أو لم تُرجع نتيجة مؤكدة."
    label = "[FF5555]الحساب محظور حسب نتيجة الخدمة" if bool(data.get("banned")) else "[00FF7F]الخدمة لم ترصد حظراً"
    return ("[C][00FFFF]━━━━◆ [FFFFFF]فحص الحساب [00FFFF]◆━━━━\n"
            f"[FFD700]UID: [FFFFFF]{uid}\n{label}\n"
            "[FFAA00]هذه نتيجة خدمة خارجية وليست تأكيداً رسمياً من Garena.")
