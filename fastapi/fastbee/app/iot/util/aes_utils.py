"""com.fastbee.iot.util.AESUtils (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/util/AESUtils.java):
AES-128-CBC with PKCS5 padding under the fixed wumei-smart-open vector, base64 wrapped; the
answers the encryptAuthentication path reads (null on any failure) and the MD5 slice."""

from __future__ import annotations

import base64
import hashlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7

# 加密用的Key 可以用26个字母和数字组成 使用AES-128-CBC加密模式，key需要为16位。iv 偏移量，长度16
ivString = "wumei-smart-open"  # noqa: N816
ENCRYPT_MODE = "CBC"  # ECB和CBC两种模式  # noqa: N816


# 加密
def encrypt(plainText: str, key: str) -> str | None:  # noqa: N802, A002
    # 判断Key是否正确
    if key is None or len(key) != 16:
        print("Key不能为空，长度不是16位", end="")
        return None
    try:
        raw = key.encode("utf-8")
        cipher = Cipher(algorithms.AES(raw), modes.CBC(ivString.encode("utf-8")))
        padder = PKCS7(128).padder()  # PKCS5Padding on a 128-bit block
        padded = padder.update(plainText.encode("utf-8")) + padder.finalize()
        encryptor = cipher.encryptor()
        encrypted = encryptor.update(padded) + encryptor.finalize()
        # 此处使用BASE64做转码功能，同时能起到2次加密的作用。
        return base64.b64encode(encrypted).decode("utf-8")
    except Exception as ex:  # noqa: BLE001
        print(ex)
        return None


# 解密
def decrypt(cipherText: str, key: str) -> str | None:  # noqa: N802, A002
    # 判断Key是否正确
    if key is None or len(key) != 16:
        print("Key不能为空，长度不是16位", end="")
        return None
    # 根据html规范，后端接口，接收参数包含+号会被替换为空格。所以这里需要还原回来，不然会造成解密失败
    cipherText = cipherText.replace(" ", "+")

    try:
        raw = key.encode("utf-8")
        cipher = Cipher(algorithms.AES(raw), modes.CBC(ivString.encode("utf-8")))
        # 先用base64解密
        encrypted = base64.b64decode(cipherText)
        try:
            decryptor = cipher.decryptor()
            padded = decryptor.update(encrypted) + decryptor.finalize()
            unpadder = PKCS7(128).unpadder()
            original = unpadder.update(padded) + unpadder.finalize()
            return original.decode("utf-8")
        except Exception:  # noqa: BLE001
            return None
    except Exception as ex:  # noqa: BLE001
        print(ex)
        return None


def getMD5(s: str) -> str | None:  # noqa: N802, A002
    """进行MD5加密: 该字符串的MD5值的8-24位."""
    try:
        md = hashlib.md5()
        md.update(s.encode("utf-8"))  # String.getBytes(): the JVM default, UTF-8 here
        digest = md.digest()
        chars: list[str] = []
        for byte0 in digest:
            chars.append("0123456789ABCDEF"[(byte0 >> 4) & 0xF])
            chars.append("0123456789ABCDEF"[byte0 & 0xF])
        return "".join(chars)[8:24]
    except Exception:  # noqa: BLE001
        return None
