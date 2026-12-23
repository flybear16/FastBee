"""com.fastbee.common.utils.json.JsonUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/json/JsonUtils.java):
so far the one-look test for a JSON text."""

from __future__ import annotations

from fastbee.app.common.utils.convert import _is_blank, _trim


def isJson(text: str | None) -> bool:  # noqa: N802
    """JsonUtils.isJson: Hutool's JSONUtil.isTypeJSON, an object or an array by its wrapping
    brackets; blank characters at both ends do not count."""
    if _is_blank(text):
        return False
    value = _trim(text)
    return value.startswith("{") and value.endswith("}") or value.startswith("[") and value.endswith("]")
