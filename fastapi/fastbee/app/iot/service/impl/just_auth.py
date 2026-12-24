"""me.zhyd.oauth (JustAuth 1.16.5), only what FastBee's social login reaches: the authorize URL of
the two supported sources, the state checks the login runs, and the random strings.  Kept beside
the services that use it; nothing here talks to the network before the state check that always
fails first in this deployment.

- AuthStateUtils.createState() is UuidUtils.getUUID(): 32 chars from two random longs.
- AuthChecker.checkConfig throws AuthException("Illegal redirect uri") when the platform's
  redirectUri is empty or not http(s).
- login(AuthCallback) throws the code/state checks into its own try: an empty code answers
  AuthResponse(code 5008, "Illegal code"), an uncached state answers (5009, "Illegal state").
"""

from __future__ import annotations

import random
import urllib.parse

WECHAT_OPEN_AUTHORIZE = "https://open.weixin.qq.com/connect/qrconnect"
QQ_AUTHORIZE = "https://graph.qq.com/oauth2.0/authorize"

# AuthResponseStatus codes and messages
SUCCESS, FAILURE, ILLEGAL_CODE, ILLEGAL_STATUS, ILLEGAL_REDIRECT_URI = 2000, 5000, 5008, 5009, 5006
ILLEGAL_REDIRECT_URI_MSG = "Illegal redirect uri"
ILLEGAL_CODE_MSG = "Illegal code"
ILLEGAL_STATE_MSG = "Illegal state"


class AuthException(Exception):
    """me.zhyd.oauth.exception.AuthException; built from a status and a source, the message is
    the status's text with the source's name in brackets."""

    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code
        self.msg = msg

    @classmethod
    def of_status(cls, code: int, msg: str, source_name: str) -> "AuthException":
        return cls(code, f"{msg} [{source_name}]")

    @property
    def message(self) -> str:
        return self.msg


class AuthConfig:
    """me.zhyd.oauth.config.AuthConfig, the builder's four fields the factory sets."""

    def __init__(self, clientId: str, clientSecret: str, redirectUri: str):  # noqa: N803
        self.clientId = clientId
        self.clientSecret = clientSecret
        self.redirectUri = redirectUri
        self.ignoreCheckState = False
        self.ignoreCheckRedirectUri = False


def urlEncode(value: str | None) -> str:  # noqa: N802
    """com.xkcoding.http.util.UrlUtil.urlEncode: URLEncoder's UTF-8 form with +, *, ~ and /
    percent-escaped again."""
    if value is None:
        return ""
    text = urllib.parse.quote_plus(str(value), encoding="utf-8")
    return text.replace("*", "%2A").replace("~", "%7E").replace("/", "%2F")


def url_build(base_url: str, params: list[tuple[str, str]]) -> str:
    """UrlBuilder.build(): the base url, a ? or & appended, the params joined raw (build(false),
    as the oracle's Location shows: the redirect_uri goes out unencoded)."""
    joiner = "?" if "?" not in base_url else "&"
    query = "&".join(f"{key}={value}" for key, value in params)
    return base_url + joiner + query


class AuthStateUtils:
    """me.zhyd.oauth.utils.AuthStateUtils."""

    @staticmethod
    def createState() -> str:  # noqa: N802
        return "%016x%016x" % (random.getrandbits(64), random.getrandbits(64))


class RandomUtil:
    """me.zhyd.oauth.utils.RandomUtil: BASE_CHAR_NUMBER draws."""

    BASE_CHAR_NUMBER = "abcdefghijklmnopqrstuvwxyz0123456789"

    @staticmethod
    def randomString(count: int) -> str:  # noqa: N802
        base = RandomUtil.BASE_CHAR_NUMBER
        return "".join(base[random.randrange(len(base))] for _ in range(count))


def is_http_protocol(redirectUri: str | None) -> bool:  # noqa: N802
    return bool(redirectUri) and redirectUri.startswith("http://")


def is_https_protocol(redirectUri: str | None) -> bool:  # noqa: N802
    return bool(redirectUri) and redirectUri.startswith("https://")


def check_config(config: AuthConfig) -> None:
    """AuthChecker.checkConfig: the redirect uri has to carry a protocol (the Facebook and
    Microsoft-only rules never fire for the two sources FastBee builds)."""
    redirectUri = config.redirectUri  # noqa: N806
    if config.ignoreCheckRedirectUri:
        return
    if not redirectUri:
        raise AuthException(ILLEGAL_REDIRECT_URI, ILLEGAL_REDIRECT_URI_MSG)
    if not is_http_protocol(redirectUri) and not is_https_protocol(redirectUri):
        raise AuthException(ILLEGAL_REDIRECT_URI, ILLEGAL_REDIRECT_URI_MSG)


def check_state(state: str | None, contains_key, source_name: str) -> None:
    """AuthChecker.checkState: an empty or unknown state is an AuthException."""
    if not state or not contains_key(state):
        raise AuthException.of_status(ILLEGAL_STATUS, ILLEGAL_STATE_MSG, source_name)


class AuthResponse:
    """me.zhyd.oauth.model.AuthResponse: the fields FastBee reads (ok() is code == 2000)."""

    def __init__(self, code: int, msg: str | None = None):
        self.code = code
        self.msg = msg
        self.data = None

    def ok(self) -> bool:
        return self.code == SUCCESS


def response_error(error: Exception) -> AuthResponse:
    """AuthDefaultRequest.responseError: an AuthException keeps its own code, anything else is
    FAILURE(5000) with the exception's message."""
    if isinstance(error, AuthException):
        return AuthResponse(error.code, error.msg)
    return AuthResponse(FAILURE, str(error) or None)


class AuthRequest:
    """me.zhyd.oauth.request.AuthDefaultRequest for the two sources FastBee instantiates: the
    authorize url and the login that checks code and state before it would reach the network.
    ``source_name`` is the AuthDefaultSource constant the errors carry in brackets."""

    def __init__(
        self, config: AuthConfig, source_authorize: str, authStateCache, source_name: str
    ):  # noqa: N803
        self.config = config
        self.source_authorize = source_authorize
        self.source_name = source_name
        self.authStateCache = authStateCache
        check_config(config)

    def authorize(self, state: str) -> str:
        """AuthWeChatOpenRequest.authorize for WECHAT_OPEN, AuthDefaultRequest.authorize plus the
        default scope for QQ; getRealState(state) keeps a given state."""
        real_state = self._getRealState(state)  # noqa: N806
        if self.source_authorize == WECHAT_OPEN_AUTHORIZE:
            return url_build(
                self.source_authorize,
                [
                    ("response_type", "code"),
                    ("appid", self.config.clientId),
                    ("redirect_uri", self.config.redirectUri),
                    ("scope", "snsapi_login"),
                    ("state", real_state),
                ],
            )
        return url_build(
            self.source_authorize,
            [
                ("response_type", "code"),
                ("client_id", self.config.clientId),
                ("redirect_uri", self.config.redirectUri),
                ("state", real_state),
                ("scope", "get_user_info"),
            ],
        )

    def _getRealState(self, state: str) -> str:  # noqa: N802
        """AuthDefaultRequest.getRealState: a given state stays, an empty one is drawn; either
        way the cache holds it for the callback's check."""
        if not state:
            state = AuthStateUtils.createState()
        self.authStateCache.cache(state, state)
        return state

    def login(self, authCallback) -> AuthResponse:  # noqa: N802
        """AuthDefaultRequest.login: the checks, then the token request the deployment never
        reaches; a failure of any step is responseError."""
        try:
            if not authCallback.code:
                raise AuthException.of_status(ILLEGAL_CODE, ILLEGAL_CODE_MSG, self.source_name)
            if not self.config.ignoreCheckState:
                check_state(authCallback.state, self.authStateCache.containsKey, self.source_name)
            return self._get_access_token(authCallback)
        except Exception as error:  # the jar logs "Failed to login with oauth authorization."
            return response_error(error)

    def _get_access_token(self, authCallback) -> AuthResponse:
        """The network step: the api is not reachable here, the request fails and the login
        answers responseError the way the jar's IOException would."""
        raise OSError(f"Connection to the token endpoint of {self.source_authorize} failed")
