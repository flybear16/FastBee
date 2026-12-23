"""Bean Validation as Hibernate Validator 6.2.5 applies it to a @Validated handler argument:
which values fail, the message answered, and in which order the constraints are read."""

from __future__ import annotations

import pytest

from fastbee.app.system.domain.sys_notice import SysNotice
from fastbee.app.system.domain.sys_post import SysPost
from fastbee.web import validation
from fastbee.web.validation import ValidationFailure, violations


def test_xss_finds_markup_the_way_the_java_pattern_does():
    assert validation.containsHtml("<b>x</b>")
    assert validation.containsHtml("a<br/>b")
    assert validation.containsHtml('<img src="x" onerror="y()">')
    assert validation.containsHtml("a < b > c")
    assert validation.containsHtml("a < b and c > d")  # anything between < and > is markup to the pattern
    assert not validation.containsHtml("2 < 3")
    assert validation.containsHtml("<\n>")


def test_notice_title_rules_and_their_order():
    assert violations(SysNotice()) == [("noticeTitle", "公告标题不能为空")]
    assert violations(SysNotice(noticeTitle="   ")) == [("noticeTitle", "公告标题不能为空")]
    assert violations(SysNotice(noticeTitle="<b>x</b>" + "a" * 60)) == [
        ("noticeTitle", "公告标题不能包含脚本字符"),
        ("noticeTitle", "公告标题不能超过50个字符"),
    ]
    assert violations(SysNotice(noticeTitle="a" * 51)) == [("noticeTitle", "公告标题不能超过50个字符")]
    assert violations(SysNotice(noticeTitle="a" * 50, noticeContent=None, status=None)) == []


def test_the_answered_message_is_the_first_constraint_in_declaration_order():
    assert violations(SysPost()) == [
        ("postCode", "岗位编码不能为空"),
        ("postName", "岗位名称不能为空"),
        ("postSort", "显示顺序不能为空"),
    ]
    with pytest.raises(ValidationFailure, match="岗位编码不能为空"):
        validation.validate(SysPost())
    assert violations(SysPost(postCode="a", postName="b", postSort=0)) == []


def test_null_passes_the_constraints_that_java_lets_through():
    assert validation._size(None, {"min": 1, "max": 5})
    assert validation._min(None, {"value": 1}) and validation._max(None, {"value": 1})
    assert validation._email(None, {}) and validation._email("", {})
    assert not validation._email(
        "not an address", {}
    )  # Hibernate Validator's own rule, tests/test_email_validator_oracle.py
    assert not validation._not_empty("", {})
    assert validation._min(1.9, {"value": 2}) is False and validation._min(
        2.9, {"value": 2}
    )  # the long value
    assert not validation._size("abc", {"min": 0, "max": 2}) and validation._size(
        [1, 2], {"min": 2, "max": 2}
    )


def test_a_constraint_without_a_message_takes_the_validators_bundle():
    assert validation.message_of("NotNull", {}, "zh") == "不能为null"
    assert validation.message_of("NotNull", {}, "en") == "must not be null"
    assert validation.message_of("Size", {"min": 1, "max": 5}, "en") == "size must be between 1 and 5"
    assert validation.message_of("Size", {"min": 1, "max": 5}, "zh") == "个数必须在1和5之间"
