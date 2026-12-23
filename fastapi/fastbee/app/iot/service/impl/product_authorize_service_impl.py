"""com.fastbee.iot.service.impl.ProductAuthorizeServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ProductAuthorizeServiceImpl.java):
the product authorization codes, one of them or a batch of them."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.common.utils.uuid import id_utils
from fastbee.app.iot.domain.product_authorize import ProductAuthorize
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import NullPointerException


class ProductAuthorizeServiceImpl:
    def __init__(self) -> None:
        self.productAuthorizeMapper = container.bean("com.fastbee.iot.mapper.ProductAuthorizeMapper")

    def selectProductAuthorizeByAuthorizeId(self, authorizeId: int | None) -> Any:  # noqa: N802
        return self.productAuthorizeMapper.selectProductAuthorizeByAuthorizeId(authorizeId)

    def selectProductAuthorizeList(self, productAuthorize: Any) -> list:
        return self.productAuthorizeMapper.selectProductAuthorizeList(productAuthorize)

    def listByProductId(self, productId: int | None) -> list:  # noqa: N802
        return self.productAuthorizeMapper.selectProductAuthorizeListByProductId(productId)

    def insertProductAuthorize(self, productAuthorize: Any) -> int:
        productAuthorize.status = 1  # 1=未使用，2=使用中
        productAuthorize.createTime = date_utils.getNowDate()
        return self.productAuthorizeMapper.insertProductAuthorize(productAuthorize)

    def updateProductAuthorize(self, productAuthorize: Any) -> int:
        if productAuthorize.deviceId is not None and productAuthorize.deviceId != 0:
            productAuthorize.status = 2  # 1=未使用，2=使用中
            productAuthorize.updateTime = date_utils.getNowDate()
        return self.productAuthorizeMapper.updateProductAuthorize(productAuthorize)

    def deleteProductAuthorizeByAuthorizeIds(self, authorizeIds: list) -> int:  # noqa: N802
        return self.productAuthorizeMapper.deleteProductAuthorizeByAuthorizeIds(authorizeIds)

    def deleteProductAuthorizeByAuthorizeId(self, authorizeId: int | None) -> int:  # noqa: N802
        return self.productAuthorizeMapper.deleteProductAuthorizeByAuthorizeId(authorizeId)

    @transactional
    def addProductAuthorizeByNum(self, productAuthorizeVO: Any) -> int:  # noqa: N802
        productId = productAuthorizeVO.productId
        createNum = productAuthorizeVO.createNum
        if createNum is None:  # unboxed into an int: null is a NullPointerException
            raise NullPointerException(None)
        list_ = []
        user = security_utils.getLoginUser().user
        for _ in range(createNum):
            authorize = ProductAuthorize()
            authorize.status = 1  # 1=未使用，2=使用中
            authorize.productId = productId
            authorize.createBy = user.userName
            authorize.createTime = date_utils.getNowDate()
            authorize.authorizeCode = id_utils.fastSimpleUUID().upper()
            list_.append(authorize)
        return self.productAuthorizeMapper.insertBatchAuthorize(list_)
