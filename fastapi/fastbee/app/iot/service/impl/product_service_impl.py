"""com.fastbee.iot.service.impl.ProductServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ProductServiceImpl.java):
products.  A new product gets its MQTT credentials, and a product made from a template the
template's thing models; publishing it refreshes the cached models of its devices on a pool
thread; deleting it takes its thing models and authorization codes along."""

from __future__ import annotations

import concurrent.futures
import logging
from typing import Any

from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.iot.domain.product import Product
from fastbee.app.iot.model.change_product_status_model import ChangeProductStatusModel
from fastbee.app.iot.model.import_things_model_input import ImportThingsModelInput
from fastbee.app.iot.security.iot_credential_access import IotCredentialAccess
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult

log = logging.getLogger("fastbee")

# the default @Async executor: a pool thread, and the caller goes on without waiting for it
_async_pool = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="task-")


def _log_async_failure(done: concurrent.futures.Future) -> None:
    """What Spring's SimpleAsyncUncaughtExceptionHandler does with a void @Async method that
    throws: an error line naming the method, and nothing back to the caller."""
    error = done.exception()
    if error is not None:
        log.error(
            "Unexpected exception occurred invoking async method: "
            "[public void com.fastbee.iot.service.impl.ProductServiceImpl"
            ".updateDeviceStatusByProductIdAsync(java.lang.Integer)]",
            exc_info=error,
        )


class ProductServiceImpl:
    def __init__(self) -> None:
        self.thingsModelService = container.bean("com.fastbee.iot.service.impl.ThingsModelServiceImpl")
        self.productMapper = container.bean("com.fastbee.iot.mapper.ProductMapper")
        self.productAuthorizeMapper = container.bean("com.fastbee.iot.mapper.ProductAuthorizeMapper")
        self.redisCache: RedisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.toolService = container.bean("com.fastbee.iot.service.impl.ToolServiceImpl")
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")
        self.modelTemplateService = container.bean("com.fastbee.iot.service.IThingsModelTemplateService")

    def selectProductByProductId(self, productId: int | None) -> Any:  # noqa: N802
        return self.productMapper.selectProductByProductId(productId)

    def selectProductList(self, product: Any) -> list:
        ownerId = IotCredentialAccess.managedTenantId(security_utils.getLoginUser().user)
        return self.productMapper.selectProductList(product, ownerId, False)

    def selectAvailableProductList(self, product: Any) -> list:
        ownerId = IotCredentialAccess.managedTenantId(security_utils.getLoginUser().user)
        return self.productMapper.selectProductList(product, ownerId, True)

    def selectProductShortList(self) -> list:  # noqa: N802
        product = Product()
        product.tenantId = IotCredentialAccess.managedTenantId(security_utils.getLoginUser().user)
        return self.productMapper.selectProductShortList(product)

    @transactional
    def insertProduct(self, product: Any) -> Product:
        user = security_utils.getLoginUser().user
        product.isSys = 1 if IotCredentialAccess.isPlatformManager(user) else 0
        # mqtt账号密码
        if product.mqttAccount is None or product.mqttAccount == "":
            product.mqttAccount = "FastBee"
        if product.mqttPassword is None or product.mqttPassword == "":
            product.mqttPassword = "P" + self.toolService.getStringRandom(15)
        if product.mqttSecret is None or product.mqttSecret == "":
            product.mqttSecret = "K" + self.toolService.getStringRandom(15)
        product.status = 1 if product.status is None else product.status
        product.tenantId = user.userId
        product.tenantName = user.userName
        product.createTime = date_utils.getNowDate()
        self.productMapper.insertProduct(product)
        # 如果产品属于modbus协议（云端轮询）需要记录变量模板与产品关系
        if product.templateId is not None:
            # 将模板物模型导入到物模型表
            thingsModelTemplates = self.modelTemplateService.selectAllByTemplateId(product.templateId)
            input_ = ImportThingsModelInput()
            input_.templateIds = [template.templateId for template in thingsModelTemplates]
            input_.productId = product.productId
            input_.ProductName = product.productName
            self.thingsModelService.importByTemplateIds(input_)
        return product

    def updateProduct(self, product: Any) -> int:
        if not IotCredentialAccess.isPlatformManager(security_utils.getLoginUser().user):
            product.tenantId = None
            product.tenantName = None
            product.isSys = None
        product.updateTime = date_utils.getNowDate()
        return self.productMapper.updateProduct(product)

    def selectDeviceCountByProductId(self, productId: int | None) -> int:  # noqa: N802
        return self.deviceMapper.selectDeviceCountByProductId(productId)

    @transactional
    def changeProductStatus(self, model: ChangeProductStatusModel) -> AjaxResult:
        """更新产品状态,1-未发布，2-已发布"""
        status = _unbox(model.status)
        if status != 1 and status != 2:
            return AjaxResult.error(message("product.status.update.fail.value.fail"))
        if status == 2:
            # 产品下必须包含物模型
            thingsCount = self.productMapper.thingsCountInProduct(model.productId)
            if thingsCount == 0 and _unbox(model.deviceType) != 3:
                return AjaxResult.error("发布失败，请先添加产品的物模型")
            elif thingsCount > 0:
                self.updateDeviceStatusByProductIdAsync(model.productId)  # 批量更新产品下所有设备的物模型值
        if self.productMapper.changeProductStatus(model) > 0:
            return AjaxResult.success(message("operate.success"))
        return AjaxResult.error(message("product.status.update.fail"))

    def updateDeviceStatusByProductIdAsync(self, productId: int | None) -> None:  # @Async
        """更新产品下所有设备的物模型值"""
        _async_pool.submit(self._cacheDeviceStatusOf, productId).add_done_callback(_log_async_failure)

    def _cacheDeviceStatusOf(self, productId: int | None) -> None:
        deviceNumbers = self.deviceMapper.selectSerialNumberByProductId(productId)
        deviceService = container.bean("com.fastbee.iot.service.impl.DeviceServiceImpl")  # @Lazy
        for x in deviceNumbers:
            deviceService.cacheDeviceStatus(productId, x)  # 缓存新的物模型值

    @transactional
    def deleteProductByProductIds(self, productIds: list) -> AjaxResult:  # noqa: N802
        # 删除物模型JSON缓存
        for productId in productIds:
            self.redisCache.deleteObject(RedisKeyBuilder.buildTSLCacheKey(productId))
        # 产品下不能有设备
        deviceCount = self.productMapper.deviceCountInProducts(productIds)
        if deviceCount > 0:
            return AjaxResult.error(message("delete.fail.please.delete.product.device"))
        # 删除产品物模型
        self.productMapper.deleteProductThingsModelByProductIds(productIds)
        # 删除产品的授权码
        self.productAuthorizeMapper.deleteProductAuthorizeByProductIds(productIds)
        # 删除产品
        if self.productMapper.deleteProductByProductIds(productIds) > 0:
            return AjaxResult.success(message("delete.success"))
        return AjaxResult.error(message("delete.fail"))

    def deleteProductByProductId(self, productId: int | None) -> int:  # noqa: N802
        self.redisCache.deleteObject(RedisKeyBuilder.buildTSLCacheKey(productId))  # 删除物模型JSON缓存
        return self.productMapper.deleteProductByProductId(productId)

    def getProductBySerialNumber(self, serialNumber: str | None) -> Any:
        return self.productMapper.getProductBySerialNumber(serialNumber)

    def getProtocolBySerialNumber(self, serialNumber: str | None) -> Any:
        return self.productMapper.getProtocolBySerialNumber(serialNumber)

    def getProtocolByProductId(self, productId: int | None) -> str | None:  # noqa: N802
        return self.productMapper.getProtocolByProductId(productId)

    def selectByTempleId(self, templeId: int | None) -> list:
        return self.productMapper.selectByTempleId(templeId)


def _unbox(value):
    """A wrapper read as an int: null is a NullPointerException."""
    if value is None:
        raise NullPointerException(None)
    return value
