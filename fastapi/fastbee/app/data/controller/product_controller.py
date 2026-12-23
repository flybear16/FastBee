"""com.fastbee.data.controller.ProductController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ProductController.java):
产品, behind @PreAuthorize and a tenant check on every id it takes."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.product import Product
from fastbee.app.iot.model.change_product_status_model import ChangeProductStatusModel
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class ProductController(BaseController):
    def __init__(self) -> None:
        self.productService = container.bean("com.fastbee.iot.service.IProductService")
        self.accessGuard = container.bean("com.fastbee.data.acl.IotDataAccessGuard")

    def list(self, product: Product) -> TableDataInfo:  # 查询产品列表
        self.startPage()
        return self.getDataTable(self.productService.selectProductList(product))

    def options(self, product: Product) -> TableDataInfo:  # 查询业务可选产品
        self.startPage()
        return self.getDataTable(self.productService.selectAvailableProductList(product))

    def shortList(self, product: Product) -> AjaxResult:  # noqa: N802  # 查询产品简短列表
        rows = self.productService.selectProductShortList()
        return AjaxResult.success(rows)

    def export(self, response, product: Product) -> None:  # 导出产品列表
        rows = self.productService.selectProductList(product)
        ExcelUtil(Product).exportExcel(response, rows, "产品数据")

    def getInfo(self, productId: int) -> AjaxResult:  # noqa: N802  # 获取产品详细信息
        product = self.productService.selectProductByProductId(productId)
        self.accessGuard.assertProductAccessible(product)
        return AjaxResult.success(product)

    def add(self, product: Product) -> AjaxResult:  # 新增产品
        return AjaxResult.success(self.productService.insertProduct(product))

    def edit(self, product: Product) -> AjaxResult:  # 修改产品
        self.accessGuard.assertProductAccessible(product.productId)
        return self.toAjax(self.productService.updateProduct(product))

    def deviceCount(self, productId: int) -> AjaxResult:  # noqa: N802  # 获取产品下面的设备数量
        self.accessGuard.assertProductAccessible(productId)
        return AjaxResult.success(self.productService.selectDeviceCountByProductId(productId))

    def changeProductStatus(self, model: ChangeProductStatusModel) -> AjaxResult:  # 发布产品
        self.accessGuard.assertProductAccessible(model.productId)
        return self.productService.changeProductStatus(model)

    def remove(self, productIds: list) -> AjaxResult:  # 删除产品
        for productId in productIds:
            self.accessGuard.assertProductAccessible(productId)
        return self.productService.deleteProductByProductIds(productIds)

    def queryByTemplateId(self, templateId: int) -> AjaxResult:  # noqa: N802  # 查询采集点模板关联的所有产品
        return AjaxResult.success(self.productService.selectByTempleId(templateId))
