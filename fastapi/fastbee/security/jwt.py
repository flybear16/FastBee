"""JJWT 0.9.1 tokens as TokenService creates and parses them.

TokenService puts the claims in a HashMap, so Jackson writes them in HashMap iteration order.
The signature is HS512 with the lenient base64 decoding of token.secret, and every part of the
token is base64url without padding.

The rules below were read off JJWT 0.9.1 itself (tests/test_security_oracle.py), not from its
documentation. One thing is not reproduced: the text of the error for a token header that is
not base64url and not JSON. TokenService discards that error (getLoginUser logs it and returns
null), so it is never written to a client.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import re
import time

from fastbee.web.jackson import APP_TZ, HashMap, dumps

_PADDING = 127
_BASE64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_HMAC = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}


class JwtError(Exception):
    """A JwtException, IllegalArgumentException, NumberFormatException or array exception raised
    inside JJWT 0.9.1, carrying the Java class name and getMessage() (which may be None)."""

    def __init__(self, java_class: str, message: str | None):
        super().__init__(message)
        self.java_class = java_class
        self.message = message


def _decode(char: str, alphabet: str) -> int:
    if ord(char) >= 128:
        raise JwtError(
            "java.lang.ArrayIndexOutOfBoundsException", str(ord(char))
        )  # the table has 128 entries
    return _PADDING if char == "=" else alphabet.find(char)  # -1 for every other character: ignored


def _guess_length(text: str, alphabet: str) -> int:
    """The speculative output length: the tail's padding is subtracted, anything odd goes to the upper bound."""
    j = len(text) - 1
    while j >= 0:
        code = _decode(text[j], alphabet)
        if code == _PADDING:
            j -= 1
            continue
        if code == -1:  # most likely this base64 text is indented: go with the upper bound
            return len(text) // 4 * 3
        break
    pad_size = len(text) - (j + 1)
    if pad_size > 2:  # something is wrong with base64: be safe and go with the upper bound
        return len(text) // 4 * 3
    return len(text) // 4 * 3 - pad_size


def lenient_base64(text: str, alphabet: str = _BASE64) -> bytes:
    """javax.xml.bind.DatatypeConverterImpl._parseBase64Binary, the decoder behind JJWT's codecs.
    Characters outside the alphabet are skipped, '=' takes part in the group it sits in, and an
    unpadded last group is dropped, so the 33-character default secret gives 24 bytes and "a"
    gives none. Raises JwtError where the JVM raises."""
    size = _guess_length(text, alphabet)
    if size < 0:
        raise JwtError("java.lang.NegativeArraySizeException", None)  # the JVM raises it without a message
    out = bytearray(size)
    written = 0
    quadruplet, count = [0, 0, 0, 0], 0
    for char in text:
        value = _decode(char, alphabet)
        if value != -1:
            quadruplet[count] = value
            count += 1
        if count < 4:
            continue
        first, second, third, fourth = quadruplet
        bytes_out = [(first << 2) | (second >> 4)]
        if third != _PADDING:
            bytes_out.append((second << 4) | (third >> 2))
        if fourth != _PADDING:
            bytes_out.append((third << 6) | fourth)
        for number in bytes_out:
            if written >= size:
                raise JwtError("java.lang.ArrayIndexOutOfBoundsException", str(written))
            out[written] = number & 0xFF
            written += 1
        count = 0
    return bytes(out[:written])


def signing_key(secret: str) -> bytes:
    """The HMAC key JJWT makes of token.secret: its lenient base64 decoding."""
    return lenient_base64(secret)


def lenient_base64url(text: str) -> bytes:
    """JJWT's Base64UrlCodec: '=' completes a group of four when two or three characters are left over,
    '-' and '_' become '+' and '/', then the same lenient decoder runs. A lone leftover character is lost."""
    remainder = len(text) % 4
    return lenient_base64(
        (text + "=" * (4 - remainder) if remainder in (2, 3) else text).replace("-", "+").replace("_", "/")
    )


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def create_token(claims: dict, secret: str) -> str:
    """Jwts.builder().setClaims(claims).signWith(SignatureAlgorithm.HS512, secret).compact().
    The claims are written in HashMap order; the header is {"alg":"HS512"}."""
    key = signing_key(secret)
    if not key:
        raise JwtError(
            "IllegalArgumentException", "secret key byte array cannot be null or empty."
        )  # SecretKeySpec
    header = _b64url(b'{"alg":"HS512"}')
    payload = _b64url(dumps(HashMap(claims)).encode())
    signature = hmac.new(key, f"{header}.{payload}".encode(), hashlib.sha512).digest()
    return f"{header}.{payload}.{_b64url(signature)}"


def _wall_clock(millis: int) -> str:
    """JJWT prints dates in the JVM's zone with a literal Z on the end, to the second."""
    return dt.datetime.fromtimestamp(millis / 1000, APP_TZ).strftime("%Y-%m-%dT%H:%M:%SZ")


def _millis(value, name: str) -> int:
    """DefaultJwtParser's date of an exp or nbf claim: seconds, also for a decimal or a numeric
    string, times 1000 in Java long arithmetic. Raises JwtError where JJWT raises."""
    if isinstance(value, str):
        if not re.fullmatch(r"-?\d+", value):
            raise JwtError("java.lang.NumberFormatException", f'For input string: "{value}"')
        seconds = int(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        seconds = value
    elif isinstance(value, float):
        seconds = 0 if value != value else max(-(2**63), min(2**63 - 1, int(value)))  # noqa: PLR0124 -- (long) double
    else:
        raise JwtError(
            "IllegalStateException", f"Cannot convert '{name}' value [{_java_text(value)}] to Date instance."
        )
    return (seconds * 1000 + 2**63) % 2**64 - 2**63


def _java_text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(_java_text(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}={_java_text(item)}" for key, item in value.items()) + "}"
    return str(value)


def parse_token(token: str | None, secret: str) -> dict:
    """Jwts.parser().setSigningKey(secret).parseClaimsJws(token).getBody(), as a dict in the
    payload's own key order. Raises JwtError where JJWT raises."""
    if token is None or not token.strip():
        raise JwtError("IllegalArgumentException", "JWT String argument cannot be null or empty.")
    parts = token.split(".")
    if len(parts) != 3:
        raise JwtError(
            "MalformedJwtException",
            f"JWT strings must contain exactly 2 period characters. Found: {len(parts) - 1}",
        )
    encoded_header, encoded_payload, encoded_digest = parts
    if not encoded_payload:
        raise JwtError("MalformedJwtException", f"JWT string '{token}' is missing a body/payload.")
    signed = bool(encoded_digest)
    plaintext = JwtError(
        "UnsupportedJwtException",
        f"{'Signed' if signed else 'Unsigned'} plaintext {'JWSs' if signed else 'JWTs'} are not supported.",
    )

    def decoded(encoded: str) -> str:
        return lenient_base64url(encoded).decode("utf-8", "replace")

    header_text = decoded(encoded_header)
    try:
        header = json.loads(header_text) if header_text else ({} if not encoded_header else None)
    except ValueError:
        header = None
    if header is None:
        raise JwtError("MalformedJwtException", f"Unable to read JSON value: {header_text}")
    try:
        claims = json.loads(decoded(encoded_payload))
    except ValueError:
        raise plaintext from None
    if not isinstance(claims, dict):
        raise plaintext
    if not isinstance(header, dict):
        raise plaintext
    if not signed:
        raise JwtError("UnsupportedJwtException", "Unsigned Claims JWTs are not supported.")
    algorithm = header.get("alg")
    if not isinstance(algorithm, str) or algorithm.lower() == "none":
        raise JwtError(
            "MalformedJwtException",
            "JWT string has a digest/signature, but the header does not reference a valid signature algorithm.",
        )
    name = algorithm.upper()
    if not name.startswith("HS"):
        raise JwtError(
            "IllegalArgumentException",
            "Key bytes can only be specified for HMAC signatures. Please specify a PublicKey or PrivateKey instance.",
        )
    if name not in _HMAC:
        raise JwtError("SignatureException", f"Unsupported signature algorithm '{algorithm}'")
    expected = hmac.new(
        signing_key(secret), f"{encoded_header}.{encoded_payload}".encode(), _HMAC[name]
    ).digest()
    if not hmac.compare_digest(expected, lenient_base64url(encoded_digest)):
        raise JwtError(
            "SignatureException",
            "JWT signature does not match locally computed signature. JWT validity cannot be asserted and should not be trusted.",
        )
    now = int(time.time() * 1000)
    for claim, early in (("nbf", True), ("exp", False)):
        value = claims.get(claim)
        if value is None:
            continue
        moment = _millis(value, claim)
        if (now < moment) if early else (now > moment):
            raise JwtError(
                "PrematureJwtException" if early else "ExpiredJwtException",
                f"{'JWT must not be accepted before' if early else 'JWT expired at'} {_wall_clock(moment)}. Current time: {_wall_clock(now)}, "
                f"a difference of {abs(now - moment)} milliseconds.  Allowed clock skew: 0 milliseconds.",
            )
    return claims
