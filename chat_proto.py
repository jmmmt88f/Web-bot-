# -*- coding: utf-8 -*-
"""بناة حزم الشات مع بادئة وتوقيع @jmt8f"""
import random
from encrypt import HELLXenc_packet
from proto import HELLXcreate_proto, HELLXgenerate_packet


def _startup_alt(uid, token, timestamp, key, iv):
    """صيغة بديلة (بايت أول عشوائي) — جُرّبت في إصلاحات OB56"""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    enc = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(token.encode(), 16)).hex()
    return (
        f"{random.randint(101, 149):02x}15{int(uid):016x}{int(timestamp):08x}"
        f"{len(enc) // 2:08x}{enc}"
    )


def _startup_orig(uid, token, timestamp, key, iv):
    """الصيغة الأصلية (0115) اللي اشتغلت مع بوت VOICE_CHAT_REMAKED"""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    enc = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(token.encode(), 16)).hex()
    return (
        f"0115{int(uid):016x}{int(timestamp):08x}"
        f"{len(enc) // 2:08x}{enc}"
    )


def HELLXbuild_auth_startup(uid, token, timestamp, key, iv, variant="orig"):
    """مصادقة اتصال الشات (hex). variant: orig | alt"""
    if variant == "alt":
        return _startup_alt(uid, token, timestamp, key, iv)
    return _startup_orig(uid, token, timestamp, key, iv)


def HELLXbuild_chat_auth(uid: int, region_id, key, iv) -> bytes:
    fields = {1: 3, 2: {1: int(uid), 3: "en", 4: str(region_id)}}
    proto_hex = HELLXcreate_proto(fields).hex()
    return HELLXgenerate_packet(proto_hex, "1215", key, iv)


async def get_randm_avatar():
    avatars = [902000068, 902000016, 902000011, 902000084, 902000085, 902000087, 902000106, 902045016]
    return random.choice(avatars)


async def HELLXbuild_chat_message(uid: int, owner_uid: int, message: str, timestamp: int, key, iv, name: str = "Bot") -> bytes:
    fields = {
        1: 1,
        2: {
            1: uid,
            2: owner_uid,
            4: message,
            5: timestamp,
            7: 6,
            9: {
                1: name,
                2: await get_randm_avatar(),
                3: 901000029,
                4: 330,
                5: 801043518,
                7: 2,
                10: 1,
                12: 0,
                13: "",
                14: {
                    1: uid,
                    2: 8,
                    3: "\u0010\u0015\b\n\u000b\u0013\f\u000f\u0011\u0004\u0007\u0002\u0003\r\u000e\u0012\u0001\u0005\u0006",
                },
                15: {1: 2},
            },
            10: "en",
            13: {3: 1},
            14: "",
        },
    }
    proto_hex = HELLXcreate_proto(fields).hex()
    return HELLXgenerate_packet(proto_hex, "1215", key, iv)
