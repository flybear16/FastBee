"""com.fastbee.sip.util.DigestAuthUtil (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/util/DigestAuthUtil.java):
the digest challenge of a REGISTER and the check of the device's answer — MD5, the RFC 2069 form
(HA1:nonce:HA2) and, with qop=auth, the RFC 2617 one (HA1:nonce:nc:cnonce:qop:HA2)."""

from __future__ import annotations

import hashlib
import random
import time

DEFAULT_ALGORITHM = "MD5"
DEFAULT_SCHEME = "Digest"


def toHexString(data: bytes) -> str:  # noqa: N802
    return data.hex()


class DigestAuthUtil:
    def __init__(self) -> None:
        self.messageDigest = hashlib.md5  # MessageDigest.getInstance(DEFAULT_ALGORITHM)

    def _digest(self, text: str) -> str:
        return toHexString(hashlib.md5(text.encode()).digest())

    def generateNonce(self) -> str:  # noqa: N802
        pad = random.getrandbits(64)  # rand.nextLong()
        nonceString = str(int(time.time() * 1000)) + str(pad)
        return toHexString(hashlib.md5(nonceString.encode()).digest())

    def generateChallenge(self, headerFactory, response, realm: str):  # noqa: N802
        """The WWW-Authenticate header of the 401: realm, a fresh nonce, an empty opaque,
        stale=FALSE and the algorithm, in that order."""
        proxyAuthenticate = headerFactory.createWWWAuthenticateHeader(DEFAULT_SCHEME)
        proxyAuthenticate.setParameter("realm", realm)
        proxyAuthenticate.setParameter("nonce", self.generateNonce())
        proxyAuthenticate.setParameter("opaque", "")
        proxyAuthenticate.setParameter("stale", "FALSE")
        proxyAuthenticate.setParameter("algorithm", DEFAULT_ALGORITHM)
        response.setHeader(proxyAuthenticate)
        return response

    def doAuthenticateHashedPassword(self, request, hashedPassword: str) -> bool:  # noqa: N802
        authHeader = request.getHeader("Authorization")
        if authHeader is None:
            return False
        realm = authHeader.getRealm()
        username = authHeader.getUsername()
        if username is None or realm is None:
            return False
        nonce = authHeader.getNonce()
        uri = authHeader.getURI()
        if uri is None:
            return False
        A2 = request.getMethod().upper() + ":" + str(uri)  # noqa: N806
        HA2 = self._digest(A2)  # noqa: N806
        cnonce = authHeader.getCNonce()
        KD = hashedPassword + ":" + _text(nonce)  # noqa: N806
        if cnonce is not None:
            KD += ":" + cnonce
        KD += ":" + HA2
        return self._digest(KD) == authHeader.getResponse()

    def doAuthenticatePlainTextPassword(self, request, password: str | None) -> bool:  # noqa: N802
        from fastbee.web.errors import NullPointerException

        authHeader = request.getHeader("Authorization")
        if authHeader is None:
            return False
        # authHeader.getRealm().trim(): a credentials header without a realm is a NullPointerException
        if authHeader.getRealm() is None or authHeader.getUsername() is None:
            raise NullPointerException(None)
        realm = authHeader.getRealm().strip()
        username = authHeader.getUsername().strip()
        nonce = authHeader.getNonce()
        uri = authHeader.getURI()
        if uri is None:
            return False
        qop = authHeader.getQop()
        nc = authHeader.getNonceCount()
        ncStr = "00000000" if nc == -1 else format(nc, "08d")  # noqa: N806  # new DecimalFormat("00000000")
        A1 = username + ":" + realm + ":" + _text(password)  # noqa: N806
        A2 = request.getMethod().upper() + ":" + str(uri)  # noqa: N806
        HA1, HA2 = self._digest(A1), self._digest(A2)  # noqa: N806
        cnonce = authHeader.getCNonce()
        KD = HA1 + ":" + _text(nonce)  # noqa: N806
        if qop is not None and qop == "auth":
            if nc != -1:
                KD += ":" + ncStr
            if cnonce is not None:
                KD += ":" + cnonce
            KD += ":" + qop
        KD += ":" + HA2
        return self._digest(KD) == authHeader.getResponse()


def _text(value: str | None) -> str:
    """String concatenation of a null: the four letters."""
    return "null" if value is None else value


__all__ = ["DEFAULT_ALGORITHM", "DEFAULT_SCHEME", "DigestAuthUtil", "toHexString"]
