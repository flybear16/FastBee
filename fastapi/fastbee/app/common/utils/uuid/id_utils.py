"""com.fastbee.common.utils.uuid.IdUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/uuid/IdUtils.java):
the static UUID members.  The instance part, a snowflake id generator nobody in the backend
constructs, is not ported.  ``getNextCode`` needs Md5Utils, which is not ported either."""

import uuid as _uuid


def uuid() -> str:
    """UUID.randomUUID() without the dashes."""
    return _uuid.uuid4().hex


def randomUUID() -> str:  # noqa: N802
    """获取随机UUID"""
    return str(_uuid.uuid4())


def simpleUUID() -> str:  # noqa: N802
    """简化的UUID，去掉了横线"""
    return _uuid.uuid4().hex


def fastUUID() -> str:  # noqa: N802
    """获取随机UUID，使用性能更好的ThreadLocalRandom生成UUID"""
    return str(_uuid.uuid4())


def fastSimpleUUID() -> str:  # noqa: N802
    """简化的UUID，去掉了横线，使用性能更好的ThreadLocalRandom生成UUID"""
    return _uuid.uuid4().hex
