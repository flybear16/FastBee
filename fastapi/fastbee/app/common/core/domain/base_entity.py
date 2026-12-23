"""com.fastbee.common.core.domain.BaseEntity (springboot/fastbee-common)."""

from __future__ import annotations

from typing import Any

from fastbee.web.jackson import JAVA_MAX_INT, Field, HashMap, JavaBean


class BaseEntity(JavaBean):
    __java_name__ = "com.fastbee.common.core.domain.BaseEntity"
    __fields__ = (
        Field("searchValue"),  # @JsonIgnore
        Field("createBy", default=None, json_name="createBy"),
        Field("createTime", "Date", None, "createTime", "yyyy-MM-dd HH:mm:ss"),
        Field("updateBy", default=None, json_name="updateBy"),
        Field("updateTime", "Date", None, "updateTime", "yyyy-MM-dd HH:mm:ss"),
        Field("remark", default=None, json_name="remark"),
        Field("pageNum", "Integer", derived=True, json_name="pageNum"),
        Field("pageSize", "Integer", derived=True, json_name="pageSize"),
        Field(
            "params", "Map<String,Object>", HashMap, "params", include="non_empty"
        ),  # a HashMap: Java hash order
    )

    DEFAULT_PAGE_NUM = 1
    DEFAULT_PAGE_SIZE = JAVA_MAX_INT

    def __init__(self, **values: Any):
        self._pageNum: int | None = None
        self._pageSize: int | None = None
        super().__init__(**values)

    # getPageNum()/getPageSize() return the defaults when unset, and Jackson writes getter values.
    @property
    def pageNum(self) -> int:
        return self._pageNum if self._pageNum is not None else self.DEFAULT_PAGE_NUM

    @pageNum.setter
    def pageNum(self, value: int | None) -> None:
        self._pageNum = value

    @property
    def pageSize(self) -> int:
        return self._pageSize if self._pageSize is not None else self.DEFAULT_PAGE_SIZE

    @pageSize.setter
    def pageSize(self, value: int | None) -> None:
        self._pageSize = value

    def getParams(self) -> dict:
        if self.params is None:
            self.params = HashMap()
        return self.params
