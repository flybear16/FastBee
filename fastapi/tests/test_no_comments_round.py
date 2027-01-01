"""The behavior fixes of the 2027-01-01 no-comments round, pinned as tests.

Each test pins one upstream-parity fix so a future cleanup cannot silently
revert it: the comment that justified the old behavior is gone, the test is
the guard now."""

from __future__ import annotations

import pytest


def test_snowflake_raises_on_clock_drift_like_hutool():
    from fastbee.app.iot.service.impl.scene_service_impl import _HutoolSnowflake
    from fastbee.web.errors import JavaError

    s = _HutoolSnowflake()
    assert s.nextId() > 0
    s.last_timestamp += 10**6
    with pytest.raises(JavaError):
        s.nextId()


def test_script_format_throws_like_java_string_format():
    from fastbee.app.ruleEngine.security.script_console import _java_format

    assert _java_format("%s-%d", ("a", 1)) == "a-1"
    with pytest.raises((TypeError, ValueError)):
        _java_format("%z", (1,))


def test_auth_state_timeout_is_justauth_3_minutes():
    from fastbee.app.iot.service.impl import auth_state_redis_cache as m

    assert m._TIMEOUT_MILLIS == 180000


def test_user_status_constants_match_upstream_userstatus():
    from fastbee.app.common.constant.user_constants import USER_DELETE, USER_DISABLE

    assert (USER_DISABLE, USER_DELETE) == ("1", "2")


def test_text_limit_takes_the_tighter_bound():
    from fastbee.owasp.encoding import _text_limit

    assert _text_limit(-1, 5) == 5
    assert _text_limit(7, 3) == 3
    assert _text_limit(-1, -1) == -1


def test_report_service_has_the_python_only_alert_seam():
    from fastbee.app.mqtt.service.impl.device_report_message_service_impl import (
        DeviceReportMessageServiceImpl,
    )

    assert callable(DeviceReportMessageServiceImpl.pythonOnlyAlertCheck)


def test_kaptcha_text_creator_needs_no_args():
    from fastbee.app.framework.config.captcha_config import KaptchaTextCreator

    text = KaptchaTextCreator().getText()
    assert isinstance(text, str) and text


def test_alarm_type_fast_map_is_a_declared_class_attribute():
    from fastbee.app.sip.enums.alarm_method import AlarmMethod
    from fastbee.app.sip.enums.alarm_type import AlarmType, of

    assert of(AlarmMethod.videoAlarm, "6") is AlarmType.intrusion
    assert AlarmType.fast_map[AlarmMethod.devAlarm]["1"] is AlarmType.videoLost
