"""com.fastbee.generator.service.impl.GenTableColumnServiceImpl (springboot/fastbee-plugs/fastbee-generator/src/main/java/com/fastbee/generator/service/GenTableColumnServiceImpl.java):
业务字段 服务层实现."""

from __future__ import annotations

from fastbee.app.common.utils.convert import to_long_array
from fastbee.app.generator.domain.gen_table_column import GenTableColumn
from fastbee.web import container


class GenTableColumnServiceImpl:
    def __init__(self) -> None:
        self.genTableColumnMapper = container.bean("com.fastbee.generator.mapper.GenTableColumnMapper")

    def selectGenTableColumnListByTableId(self, tableId: int | None) -> list:  # noqa: N802
        """查询业务字段列表"""
        return self.genTableColumnMapper.selectGenTableColumnListByTableId(tableId)

    def insertGenTableColumn(self, genTableColumn: GenTableColumn) -> int:  # noqa: N802
        """新增业务字段"""
        return self.genTableColumnMapper.insertGenTableColumn(genTableColumn)

    def updateGenTableColumn(self, genTableColumn: GenTableColumn) -> int:  # noqa: N802
        """修改业务字段"""
        return self.genTableColumnMapper.updateGenTableColumn(genTableColumn)

    def deleteGenTableColumnByIds(self, ids: str) -> int:  # noqa: N802
        """删除业务字段对象"""
        return self.genTableColumnMapper.deleteGenTableColumnByIds(to_long_array(ids))
