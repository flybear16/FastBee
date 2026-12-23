"""The security layer against the harness Redis (port 6380, index 9): sessions, permissions, the
password policy, the retry counter and the client address rules.

The session bytes are checked against the Java backend's own serializer in test_fastjson_oracle.py;
here the pieces are exercised the way the request filter chain uses them.
"""

import time
import uuid
from types import SimpleNamespace

import pytest
import redis as redis_module

from fastbee import fastjson
from fastbee.app.common.core.domain.entity.sys_role import SysRole
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.core.domain.model.login_user import LoginUser
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.common.utils import password_policy, security_utils, string_utils
from fastbee.app.common.utils.ip import address_utils, ip_utils
from fastbee.app.framework.web.service import permission_service
from fastbee.app.framework.web.service.sys_password_service import SysPasswordService
from fastbee.app.framework.web.service.token_service import TokenService
from fastbee.security import jwt
from fastbee.security.authentication import AuthenticationContextHolder, UsernamePasswordAuthenticationToken
from fastbee.web import context
from fastbee.web.errors import (
    JavaError,
    ServiceException,
    UserPasswordNotMatchException,
    UserPasswordRetryLimitExceedException,
    handle,
)
from fastbee.web.jackson import HashSet
from fastbee.web.text import simple_match

SECRET = "abcdefghijklfastbeesmartrstuvwxyz"
KNOWN = "$2a$10$7JB720yubVSZvUI0rEqK/.VqGOZTH.ulu33dHOiBE8ByOhJIrdAu2"  # admin123
DAY_MS = 1440 * 60 * 1000


@pytest.fixture(scope="module")
def client():
    connection = redis_module.Redis(host="127.0.0.1", port=6380, db=9, socket_connect_timeout=1)
    try:
        connection.ping()
    except redis_module.RedisError:
        pytest.skip("the harness Redis on port 6380 is not running")
    yield connection
    for pattern in ("login_tokens:*", "login_userId:*", "pwd_err_cnt:*"):
        for key in connection.keys(pattern):
            connection.delete(key)


@pytest.fixture(scope="module")
def cache(client):
    return RedisCache(client)


def request(headers=None, path="/system/user/list", client_addr=("127.0.0.1", 40000)):
    return SimpleNamespace(
        headers=headers or {},
        scope={"raw_path": path.encode()},
        cookies={},
        client=SimpleNamespace(host=client_addr[0]),
    )


def admin():
    return LoginUser(
        userId=1,
        deptId=103,
        user=SysUser(userId=1, userName="admin", password=KNOWN),
        permissions=HashSet(["system:user:list", "iot:device:*"]),
    )


# ---------------------------------------------------------------- tokens and sessions


def test_create_token_stores_the_session_under_both_keys(client, cache):
    service = TokenService(cache, "Authorization", SECRET, 1440)
    login = admin()
    with context.request_scope(request()):  # setUserAgent reads the request
        token = service.createToken(login)
    uuid.UUID(login.token)
    assert login.expireTime - login.loginTime == DAY_MS
    assert login.needChangePwd is True  # the hash is admin123's: the account must change it
    raw = client.get("login_tokens:" + login.token)
    assert raw == fastjson.dumps(login).encode()
    assert client.get("login_userId:1") == raw
    assert abs(client.ttl("login_tokens:" + login.token) - 86400) <= 2
    assert jwt.parse_token(token, SECRET) == {"login_user_key": login.token, "sub": "admin"}


def test_never_expiring_session_has_no_ttl(client, cache):
    service = TokenService(cache, "Authorization", SECRET, 1440)
    login = admin()
    login.neverExpire = True
    login.user.password = "not-a-bcrypt-hash"
    with context.request_scope(request()):
        service.createToken(login)
    assert client.ttl("login_tokens:" + login.token) == -1 and client.ttl("login_userId:1") == -1
    assert login.needChangePwd is False  # a hash that is neither default's is not one to change


def test_requires_change_is_decided_from_the_hash():
    changed = LoginUser(
        user=SysUser(password=KNOWN[:-1] + "u3")
    )  # well-formed, but not admin123's or 123456's
    assert password_policy.requiresChange(changed) is False and changed.needChangePwd is False
    changed.user.password = KNOWN
    assert password_policy.requiresChange(changed) is False  # decided once, never again
    assert password_policy.requiresChange(LoginUser(user=SysUser(password=None))) is True
    assert password_policy.requiresChange(LoginUser()) is True


def test_demo_account_never_has_to_change():
    demo = LoginUser(user=SysUser(userId=2, userName="fastbee", password=KNOWN))
    assert (
        password_policy.isDemoAccount(demo)
        and password_policy.requiresChange(demo) is False
        and demo.needChangePwd is False
    )
    same_name_admin = LoginUser(user=SysUser(userId=1, userName="fastbee", password=KNOWN))
    assert (
        not password_policy.isDemoAccount(same_name_admin)
        and password_policy.requiresChange(same_name_admin) is True
    )
    assert (
        password_policy.isDefault("admin123")
        and password_policy.isDefault("123456")
        and not password_policy.isDefault("Admin@12345")
    )


def test_allowed_while_changing():
    allowed = [
        ("GET", "/getInfo"),
        ("GET", "/getRouters"),
        ("GET", "/system/user/profile"),
        ("PUT", "/system/user/profile/updatePwd"),
        ("POST", "/logout"),
    ]
    for method, path in allowed:
        assert password_policy.allowedWhileChanging(method, path)
    for method, path in [
        ("POST", "/getInfo"),
        ("PUT", "/system/user/profile"),
        ("GET", "/system/user/list"),
        ("POST", "/logout/"),
        ("DELETE", "/logout"),
    ]:
        assert not password_policy.allowedWhileChanging(method, path)


def test_get_login_user_reads_the_request(client, cache):
    service = TokenService(cache, "Authorization", SECRET, 1440)
    login = admin()
    with context.request_scope(request()):
        token = service.createToken(login)
    with context.request_scope(request()):
        loaded = service.getLoginUser(request({"Authorization": "Bearer " + token}))
        assert (
            loaded.username == "admin"
            and loaded.userId == 1
            and loaded.deptId == 103
            and loaded.requestToken == token
        )
        assert loaded.password == KNOWN
        assert service.getLoginUser(request()) is None  # no header
        assert (
            service.getLoginUser(request({"Authorization": "Bearer x" + token[1:]})) is None
        )  # forged signature
        assert service.getLoginUser(request({"Authorization": token[:60]})) is None  # cut short
        unknown = LoginUser(userId=9, user=SysUser(userId=9, userName="nobody", password=KNOWN))
        stray = service.createToken(unknown)
        service.delLoginUser(unknown.token)
        assert service.getLoginUser(request({"Authorization": "Bearer " + stray})) is None  # session gone
        assert service.delLoginUser("") is None and service.delLoginUser(None) is None
        # the header value is used as it is when it has no Bearer prefix; every Bearer is removed
        assert service.getToken(request({"Authorization": "abc"})) == "abc"
        assert service.getToken(request({"Authorization": "Bearer Bearer x"})) == "x"
        assert service.getToken(request({"Cookie": "Admin-Token=t1"}, path="/v2/api-docs")) is None
        api_docs = SimpleNamespace(
            headers={},
            scope={"raw_path": b"/v3/api-docs"},
            cookies={"Admin-Token": "t1", "other": "t2"},
            client=None,
        )
        assert service.getToken(api_docs) == "t1"
        assert service.getLoginUserByToken("no-such-token") is None
        assert (
            service.getLoginUserByUserId(12345) is None
        )  # delLoginUser leaves login_userId:<id> alone, as in Java
        assert service.getUsernameFromToken(token) == "admin"


def test_verify_token_refreshes_only_near_expiry(client, cache):
    service = TokenService(cache, "Authorization", SECRET, 1440)
    login = admin()
    with context.request_scope(request()):
        service.createToken(login)
    key = "login_tokens:" + login.token
    stored = client.get(key)
    service.verifyToken(login)
    assert client.get(key) == stored
    login.expireTime = token_service_now() + 10 * 60 * 1000
    service.verifyToken(login)
    assert login.expireTime - login.loginTime == DAY_MS and client.get(key) == fastjson.dumps(login).encode()
    assert abs(client.ttl(key) - 86400) <= 2


def token_service_now():
    return time.time_ns() // 1_000_000


# ---------------------------------------------------------------- permissions and the login user


def test_security_utils_without_a_login():
    assert context.current() is None and security_utils.getAuthentication() is None
    for call, text in [
        (security_utils.getLoginUser, "获取用户信息异常"),
        (security_utils.getUserId, "获取用户ID异常"),
        (security_utils.getDeptId, "获取部门ID异常"),
        (security_utils.getUsername, "获取用户账户异常"),
    ]:
        with pytest.raises(ServiceException) as raised:
            call()
        assert (raised.value.message, raised.value.code) == (text, 401)
    assert security_utils.getLanguage() == "en-US"


def test_permission_service(cache):
    ss = permission_service.ss
    login = admin()
    login.language = "zh-CN"
    with context.request_scope(request()) as ctx:
        ctx.login_user = login
        assert (
            security_utils.getUserId() == 1
            and security_utils.getDeptId() == 103
            and security_utils.getUsername() == "admin"
        )
        assert (
            security_utils.getLanguage() == "zh-CN"
            and security_utils.isAdmin(1)
            and not security_utils.isAdmin(2)
        )
        login.language = "   "
        assert security_utils.getLanguage() == "en-US"
        assert ss.hasPermi("system:user:list") and ss.hasPermi(" system:user:list ")
        assert ctx.permission == " system:user:list "  # recorded before the verdict, for the operation log
        assert (
            not ss.hasPermi("iot:device:edit") and ctx.permission == "iot:device:edit"
        )  # "ss" compares whole strings
        assert not ss.hasPermi("system:user:add") and not ss.hasPermi("") and not ss.hasPermi(None)
        assert (
            ss.hasAnyPermi("a:b,c:d,system:user:list")
            and not ss.hasAnyPermi("a:b,c:d")
            and not ss.hasAnyPermi(",")
            and not ss.hasAnyPermi(None)
        )
        login.permissions = HashSet(["*:*:*"])
        assert ss.hasPermi("anything:at:all")
        login.permissions = HashSet([])
        ctx.permission = None
        assert not ss.hasPermi("system:user:list") and ctx.permission is None
        login.permissions = None
        assert not ss.hasAnyPermi("system:user:list")
        login.permissions = HashSet(["system:user:list"])
        assert ss.lacksPermi("x:y") and not ss.lacksPermi("system:user:list")
        assert permission_service.preauthorize("@ss.hasPermi('system:user:list')")()
        assert not permission_service.preauthorize("@ss.hasAnyPermi('a:b,system:zzz')")()
        for bad in [
            "@ss.hasRole('admin')",
            "@ss.hasPermi('a') or true",
            "hasPermi('a')",
            '@ss.hasPermi("a")',
            "@ss.hasPermi('a', 'b')",
        ]:
            with pytest.raises(ValueError):
                permission_service.preauthorize(bad)
        quoted = permission_service.preauthorize(" @ss.hasAnyPermi('it''s:here,a:b') ")
        assert (quoted.method, quoted.value) == ("hasAnyPermi", "it's:here,a:b") and quoted() is False


def test_roles():
    ss = permission_service.ss
    login = admin()
    with context.request_scope(request()):
        ctx = context.require()
        ctx.login_user = login
        assert not ss.hasRole("common")  # no roles at all
        login.user.roles = [SysRole(roleKey="common")]
        assert ss.hasRole(" common ") and not ss.hasRole("admin") and not ss.hasRole("")
        assert ss.hasAnyRoles("x,common") and not ss.hasAnyRoles("x,y") and ss.lacksRole("x")
        login.user.roles = [SysRole(roleKey="admin")]
        assert ss.hasRole("anything")  # SUPER_ADMIN role key passes every role check
        assert security_utils.hasRole("anything") and security_utils.hasPermi(
            "system:user:list"
        )  # SecurityUtils' own matchers
        assert security_utils.hasPermiIn(["system:*"], "system:user:list") and not security_utils.hasPermiIn(
            ["system:*"], "iot:x"
        )
        assert (
            simple_match("*", "anything")
            and simple_match("a*b*c", "aXbYc")
            and simple_match("a*b*c", "abc")
            and not simple_match("a*b*c", "ac")
        )
        assert (
            simple_match("abc", "abc")
            and not simple_match("abc", "abd")
            and not simple_match(None, "x")
            and not simple_match("x", None)
        )


# ---------------------------------------------------------------- password retries


def test_retry_counter_locks_the_account(client, cache):
    recorded = []
    service = SysPasswordService(cache, 5, 10, lambda *args: recorded.append(args))
    user = SysUser(userName="admin", password=KNOWN)
    with context.request_scope(request()) as ctx:
        ctx.locale = "zh-CN"
        ctx.auth_context = UsernamePasswordAuthenticationToken("admin", "wrong")
        for count in range(1, 6):
            with pytest.raises(UserPasswordNotMatchException):
                service.validate(user)
            assert cache.getCacheObject("pwd_err_cnt:admin") == count
            assert abs(client.ttl("pwd_err_cnt:admin") - 600) <= 2
        assert recorded == [("admin", "Error", f"密码输入错误{n}次") for n in range(1, 6)]
        with pytest.raises(UserPasswordRetryLimitExceedException) as raised:
            service.validate(user)
        assert raised.value.message == "密码输入错误5次，帐户锁定10分钟" and recorded[-1] == (
            "admin",
            "Error",
            "密码输入错误5次，帐户锁定10分钟",
        )
        assert handle(raised.value) == '{"msg":"密码输入错误5次，帐户锁定10分钟","code":500}'
        assert handle(UserPasswordNotMatchException()) == '{"msg":"用户不存在/密码错误","code":500}'
        ctx.locale = "en-US"
        assert (
            raised.value.message
            == "The password was entered incorrectly 5 times and the account was locked for 10 minutes"
        )
        ctx.locale = "zh-CN"
        service.clearLoginRecordCache("admin")
        assert not cache.hasKey("pwd_err_cnt:admin")
        for _ in range(4):
            with pytest.raises(UserPasswordNotMatchException):
                service.validate(user)
        ctx.auth_context = UsernamePasswordAuthenticationToken("admin", "admin123")
        service.validate(user)  # the right password still passes before the limit and clears the count
        assert not cache.hasKey("pwd_err_cnt:admin") and cache.getCacheObject("pwd_err_cnt:admin") is None
        assert service.matches(user, "admin123") and not service.matches(user, "x")


def test_social_validate(client, cache):
    service = SysPasswordService(cache, 5, 10)
    user = SysUser(userName="social", password="plain")
    with context.request_scope(request()) as ctx:
        ctx.locale = "en-US"
        with pytest.raises(UserPasswordNotMatchException):
            service.socialValidate(user, "other")
        assert cache.getCacheObject("pwd_err_cnt:social") == 1
        service.socialValidate(user, "plain")
        assert not cache.hasKey("pwd_err_cnt:social")
        assert AuthenticationContextHolder.getContext() is None
        AuthenticationContextHolder.setContext(UsernamePasswordAuthenticationToken("u", "p"))
        assert (
            AuthenticationContextHolder.getContext().getName() == "u"
            and AuthenticationContextHolder.getContext().getCredentials() == "p"
        )
        assert not AuthenticationContextHolder.getContext().isAuthenticated()
        AuthenticationContextHolder.clearContext()
        assert ctx.auth_context is None and UsernamePasswordAuthenticationToken(None).getName() == ""


# ---------------------------------------------------------------- client address


def test_get_ip_addr_header_order():
    assert ip_utils.getIpAddr(None) == "unknown"
    assert ip_utils.getIpAddr(request()) == "127.0.0.1"
    assert ip_utils.getIpAddr(request({"x-forwarded-for": "1.1.1.1"})) == "1.1.1.1"
    assert (
        ip_utils.getIpAddr(request({"x-forwarded-for": "unknown", "Proxy-Client-IP": "2.2.2.2"})) == "2.2.2.2"
    )
    assert (
        ip_utils.getIpAddr(
            request({"x-forwarded-for": "", "Proxy-Client-IP": "UNKNOWN", "X-Forwarded-For": "3.3.3.3"})
        )
        == "3.3.3.3"
    )
    assert ip_utils.getIpAddr(request({"WL-Proxy-Client-IP": "unknown", "X-Real-IP": "4.4.4.4"})) == "4.4.4.4"
    assert ip_utils.getIpAddr(request({"X-Real-IP": "unknown"})) == "127.0.0.1"
    assert ip_utils.getIpAddr(request(client_addr=("::1", 1))) == "127.0.0.1"
    assert ip_utils.getIpAddr(request({"x-forwarded-for": "0:0:0:0:0:0:0:1"})) == "127.0.0.1"
    assert ip_utils.getIpAddr(request({"x-forwarded-for": "5.5.5.5, 6.6.6.6"})) == "5.5.5.5"
    assert (
        ip_utils.getIpAddr(request({"x-forwarded-for": "unknown, 5.5.5.5"})) == " 5.5.5.5"
    )  # only the whole list is trimmed
    assert ip_utils.getIpAddr(request({"x-forwarded-for": "a" * 300})) == "a" * 255
    assert ip_utils.getIpAddr(request({"x-forwarded-for": "unknown,unknown"})) == "unknown,unknown"
    assert (
        ip_utils.java_inet_address_text("2001:db8::1") == "2001:db8:0:0:0:0:0:1"
        and ip_utils.java_inet_address_text("::ffff:1.2.3.4") == "1.2.3.4"
    )


def test_internal_ip():
    for ip in (
        "192.168.1.1",
        "172.16.0.1",
        "172.31.255.255",
        "172.168.5.5",
        "10.1.1.1",
        "127.0.0.1",
        "::1",
        "localhost",
        "",
    ):
        assert ip_utils.internalIp(ip), ip
    for ip in ("172.32.0.1", "172.15.0.1", "8.8.8.8", "192.169.0.1"):
        assert not ip_utils.internalIp(ip), ip
    with pytest.raises(JavaError):
        ip_utils.internalIp(None)
    assert ip_utils.textToNumericFormatV4("1.2.3.4") == [1, 2, 3, 4]
    assert ip_utils.textToNumericFormatV4("16909060") == [1, 2, 3, 4]
    assert ip_utils.textToNumericFormatV4("1.16777215") == [1, 255, 255, 255]
    assert ip_utils.textToNumericFormatV4("1.2.65535") == [1, 2, 255, 255]
    assert ip_utils.textToNumericFormatV4("200.1.1.1") == [200, 1, 1, 1]
    for text in ("", "1.2.3.256", "1.2.3.4.5", "a.b.c.d", "1..2.3", " 1.2.3.4", "4294967296", "1.2.-3"):
        assert ip_utils.textToNumericFormatV4(text) is None, text
    assert ip_utils.isMatchedIp("192.168.1.1;10.*.*.*;192.168.2.1-192.168.2.9", "10.9.9.9")
    assert ip_utils.isMatchedIp("192.168.2.1-192.168.2.9", "192.168.2.5") and not ip_utils.isMatchedIp(
        "192.168.2.1-192.168.2.9", "192.168.2.10"
    )
    assert not ip_utils.isMatchedIp("", "1.1.1.1") and not ip_utils.isMatchedIp("1.1.1.1", None)


def test_real_address(monkeypatch):
    assert (
        address_utils.getRealAddressByIP("192.168.1.1") == "内网IP"
        and address_utils.getRealAddressByIP("127.0.0.1") == "内网IP"
    )
    sent = []
    monkeypatch.setattr(
        address_utils.http_utils,
        "sendGet",
        lambda url, param, charset="UTF-8": sent.append((url, param, charset)) or reply[0],
    )
    address_utils.RuoYiConfig.configure({"addressEnabled": False})
    assert address_utils.getRealAddressByIP("8.8.8.8") == "XX XX" and sent == []
    address_utils.RuoYiConfig.configure({"addressEnabled": True})
    for body, expected in [
        ('{"pro":"广东","city":"深圳","ip":"8.8.8.8"}', "广东 深圳"),
        ('{"ip":"8.8.8.8"}', "null null"),
        ("", "XX XX"),
        ("<html>oops</html>", "XX XX"),
        ('{"pro":1,"city":true}', "1 true"),
        ("[1,2]", "XX XX"),
    ]:
        reply = [body]
        assert address_utils.getRealAddressByIP("8.8.8.8") == expected, body
    assert sent[0] == ("http://whois.pconline.com.cn/ipJson.jsp", "ip=8.8.8.8&json=true", "GBK")

    def down(*args):
        raise OSError("down")

    monkeypatch.setattr(address_utils.http_utils, "sendGet", down)
    assert address_utils.getRealAddressByIP("8.8.8.8") == "XX XX"


def test_string_utils():
    assert (
        string_utils.isEmpty("  \t")
        and not string_utils.isEmpty("\u00a0")
        and string_utils.isEmpty([])
        and string_utils.isEmpty(None)
    )
    assert (
        string_utils.trim(None) == ""
        and string_utils.trim("\u3000a\u00a0") == "\u3000a\u00a0"
        and string_utils.trim(" a\u0000 ") == "a"
    )
    assert (
        string_utils.hasText("a")
        and string_utils.hasText("\u00a0")
        and not string_utils.hasText(" \t\n")
        and not string_utils.hasText("")
    )
    assert (
        string_utils.isBlank(" \t\n") and not string_utils.isBlank("\u00a0") and string_utils.isNotBlank("a")
    )
    assert (
        string_utils.substring("abcdef", 2, 4) == "cd"
        and string_utils.substring("abcdef", -3, -1) == "de"
        and string_utils.substring("abc", 2, 1) == ""
    )
    assert string_utils.substring(None, 0, 1) == "" and string_utils.substring("abc", -10, 10) == "abc"
    assert (
        string_utils.format("{}-{}", "a", "b") == "a-b"
        and string_utils.format("{}") == "{}"
        and string_utils.nvl(None, 5) == 5
    )


def test_current_ip_is_the_requests_ip_and_unknown_outside_a_request():
    assert ip_utils.current_ip() == "unknown"
    with context.request_scope(request({"x-forwarded-for": "9.9.9.9"})):
        assert ip_utils.current_ip() == "9.9.9.9"
    assert ip_utils.current_ip() == "unknown"
