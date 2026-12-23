"""com.fastbee.iot.service.impl.CategoryServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/CategoryServiceImpl.java):
the product categories: a tenant sees its own, and a category a product still sits in is not deleted."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.iot.domain.category import Category
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult

TENANT = "tenant"
GENERAL = "general"


def has_role(roles: Any, *keys: str) -> bool:
    """roles.stream().anyMatch(a -> a.getRoleKey().equals(key)): the first role whose key is one
    of ``keys``; a role without a key is the null dereference it is in Java."""
    if roles is None:  # a stream over a null collection
        raise NullPointerException(None)
    for role in roles:
        if role.roleKey is None:
            raise NullPointerException(None)
        if role.roleKey in keys:
            return True
    return False


class CategoryServiceImpl:
    def __init__(self) -> None:
        self.categoryMapper = container.bean("com.fastbee.iot.mapper.CategoryMapper")

    def selectCategoryByCategoryId(self, categoryId: int | None) -> Any:  # noqa: N802
        return self.categoryMapper.selectCategoryByCategoryId(categoryId)

    def selectCategoryList(self, category: Any) -> list:
        user = security_utils.getLoginUser().user
        if has_role(user.roles, TENANT):  # 租户
            category.tenantId = user.userId
        return self.categoryMapper.selectCategoryList(category)

    def selectCategoryShortList(self) -> list:  # noqa: N802
        category = Category()
        user = security_utils.getLoginUser().user
        if has_role(user.roles, TENANT):  # 租户
            category.tenantId = user.userId
        return self.categoryMapper.selectCategoryShortList(category)

    def insertCategory(self, category: Any) -> int:
        category.isSys = 1  # 判断是否为管理员
        user = security_utils.getLoginUser().user
        if has_role(user.roles, TENANT, GENERAL):
            category.isSys = 0
        category.tenantId = user.userId
        category.tenantName = user.userName
        category.createTime = date_utils.getNowDate()
        return self.categoryMapper.insertCategory(category)

    def updateCategory(self, category: Any) -> int:
        category.updateTime = date_utils.getNowDate()
        return self.categoryMapper.updateCategory(category)

    def deleteCategoryByCategoryIds(self, categoryIds: list) -> AjaxResult:  # noqa: N802
        productCount = self.categoryMapper.productCountInCategorys(categoryIds)
        if productCount > 0:
            return AjaxResult.error(message("delete.fail.please.delete.category.product"))
        if self.categoryMapper.deleteCategoryByCategoryIds(categoryIds) > 0:
            return AjaxResult.success(message("delete.success"))
        return AjaxResult.error(message("delete.fail"))

    def deleteCategoryByCategoryId(self, categoryId: int | None) -> int:  # noqa: N802
        return self.categoryMapper.deleteCategoryByCategoryId(categoryId)
