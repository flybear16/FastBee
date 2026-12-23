"""com.fastbee.data.controller.ProductAuthorizeController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ProductAuthorizeController.java):
产品授权码, a CRUD list behind @PreAuthorize with an Excel export and a batch insert."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.product_authorize import ProductAuthorize
from fastbee.app.iot.model.product_authorize_vo import ProductAuthorizeVO
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class ProductAuthorizeController(BaseController):
    def __init__(self) -> None:
        self.productAuthorizeService = container.bean("com.fastbee.iot.service.IProductAuthorizeService")

    def list(self, productAuthorize: ProductAuthorize) -> TableDataInfo:  # 查询产品授权码列表
        self.startPage()
        rows = self.productAuthorizeService.selectProductAuthorizeList(productAuthorize)
        return self.getDataTable(rows)

    def export(self, response, productAuthorize: ProductAuthorize) -> None:  # 导出产品授权码列表
        rows = self.productAuthorizeService.selectProductAuthorizeList(productAuthorize)
        ExcelUtil(ProductAuthorize).exportExcel(response, rows, "产品授权码数据")

    def getInfo(self, authorizeId: int) -> AjaxResult:  # noqa: N802  # 获取产品授权码详细信息
        return AjaxResult.success(
            self.productAuthorizeService.selectProductAuthorizeByAuthorizeId(authorizeId)
        )

    def add(self, productAuthorize: ProductAuthorize) -> AjaxResult:  # 新增产品授权码
        return self.toAjax(self.productAuthorizeService.insertProductAuthorize(productAuthorize))

    def addProductAuthorizeByNum(self, productAuthorizeVO: ProductAuthorizeVO) -> AjaxResult:  # noqa: N802
        # 根据数量批量新增产品授权码
        return self.toAjax(self.productAuthorizeService.addProductAuthorizeByNum(productAuthorizeVO))

    def edit(self, productAuthorize: ProductAuthorize) -> AjaxResult:  # 修改产品授权码
        return self.toAjax(self.productAuthorizeService.updateProductAuthorize(productAuthorize))

    def remove(self, authorizeIds: list) -> AjaxResult:  # 删除产品授权码
        return self.toAjax(self.productAuthorizeService.deleteProductAuthorizeByAuthorizeIds(authorizeIds))
