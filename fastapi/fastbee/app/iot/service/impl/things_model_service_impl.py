"""com.fastbee.iot.service.impl.ThingsModelServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ThingsModelServiceImpl.java):
物模型, the thing models of a product.  Every change rewrites the product's JSON cache: a
Redis hash of one JSON document per model, keyed by identifier (and ``#slave`` for a modbus
sub-device), and the same documents grouped by type, written into the product row."""

from __future__ import annotations

import logging
from typing import Any

from fastbee import fastjson
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.common.enums.things_model_type import getName
from fastbee.app.common.utils import date_utils, security_utils, string_utils
from fastbee.app.common.utils.bean.bean_utils import copyProperties
from fastbee.app.iot.domain.product import Product
from fastbee.app.iot.domain.things_model import ThingsModel
from fastbee.app.iot.model.import_things_model_input import ImportThingsModelInput
from fastbee.app.iot.model.ThingsModels.property_dto import PropertyDto
from fastbee.app.iot.model.varTemp.enum_class import EnumClass
from fastbee.web import container
from fastbee.web.errors import JavaError, NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import java_hash_order, java_merge_order
from fastbee.web.text import java_parse_int, java_split, java_str

log = logging.getLogger("fastbee")


class ThingsModelServiceImpl:
    def __init__(self) -> None:
        self.thingsModelMapper = container.bean("com.fastbee.iot.mapper.ThingsModelMapper")
        self.thingsModelTemplateMapper = container.bean("com.fastbee.iot.mapper.ThingsModelTemplateMapper")
        self.productMapper = container.bean("com.fastbee.iot.mapper.ProductMapper")
        self.redisCache: RedisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.modelTemplateService = container.bean("com.fastbee.iot.service.IThingsModelTemplateService")

    # ---- reading

    def selectThingsModelByModelId(self, modelId: int | None) -> Any:  # noqa: N802
        return self.thingsModelMapper.selectThingsModelByModelId(modelId)

    def selectSingleThingsModel(self, model: Any) -> Any:
        return self.thingsModelMapper.selectSingleThingsModel(model)

    def selectThingsModelList(self, thingsModel: Any) -> list:
        return self.thingsModelMapper.selectThingsModelList(thingsModel)

    def selectThingsModelPermList(self, productId: int | None) -> list:  # noqa: N802
        return self.thingsModelMapper.selectThingsModelPermList(productId)

    def selectThingsModelListCache(self, thingsModel: Any) -> dict:  # 查询物模型列表-轮询使用
        cacheThingsModel = self.getCacheThingsModelByProductId(thingsModel.productId)
        if string_utils.isEmpty(cacheThingsModel):
            results = self.thingsModelMapper.selectThingsModelListCache(thingsModel)
            return _groupBy(results, lambda item: item.tempSlaveId)
        cacheMap = self.redisCache.getCacheMap(RedisKeyBuilder.buildTSLCacheKey(thingsModel.productId))
        items = [fastjson.loads(java_str(v), PropertyDto) for v in cacheMap.values()]
        items = [item for item in items if string_utils.isNotEmpty(item.id)]
        items.sort(key=lambda item: java_parse_int(item.id))  # Integer.parseInt, then compareTo
        return _groupBy(items, lambda item: item.tempSlaveId)

    def getCacheThingsModelByProductId(self, productId: int | None) -> str:  # noqa: N802
        """根据产品ID获取JSON物模型: the cached documents grouped by type, rebuilt when the cache is empty."""
        if productId is None:
            raise ServiceException("产品id为空")
        cacheMap = self.redisCache.getCacheMap(RedisKeyBuilder.buildTSLCacheKey(productId))
        if cacheMap:
            listMap = _groupBy(
                [fastjson.loads(java_str(v), PropertyDto) for v in cacheMap.values()],
                lambda dto: getName(_unbox(dto.type)),
            )
            return fastjson.dumps(listMap, class_names=False)
        return self._setCacheThingsModelByProductId(productId)

    def getSingleThingModels(self, productId: int | None, identify: str) -> PropertyDto:  # 获取单个物模型
        dto = PropertyDto()
        cacheKey = RedisKeyBuilder.buildTSLCacheKey(productId)
        value = self.redisCache.getCacheMapValue(cacheKey, identify)
        if string_utils.isEmpty(value):  # 缓存没有则先查询数据库
            thingsModel = ThingsModel()
            if "#" in identify:
                split = java_split(identify, "#")
                identify = split[0]
                thingsModel.tempSlaveId = java_parse_int(_element(split, 1))
            thingsModel.identifier = identify
            thingsModel.productId = productId
            selectModel = self.selectSingleThingsModel(thingsModel)
            # redis和数据库都没有则是对象或数组类型。 兼容对象类型和数组类型
            if dto.id is None and "_" in identify:
                split = identify.split("_")
                thingsM = self.redisCache.getCacheMapValue(cacheKey, split[0])
                subDto = fastjson.loads(java_str(thingsM), PropertyDto)
                array = fastjson.dumps(subDto.datatype.get("params"), class_names=False)  # String.valueOf
                members = [
                    fastjson.loads(fastjson.dumps(x, class_names=False), PropertyDto)
                    for x in fastjson.loads(array)
                ]  # parseArray(...).toJavaList(PropertyDto.class)
                finalIdentify = identify
                propertyDto = next((x for x in members if _equals(x.id, finalIdentify)), None)  # findFirst()
                if propertyDto is None:
                    raise JavaError("No value present", "java.util.NoSuchElementException")  # .get()
                propertyDto.type = subDto.type
                return propertyDto
            if selectModel is None:
                return dto
            copyProperties(selectModel, dto)
            dto.id = selectModel.identifier
            dto.name = selectModel.modelName
            dto.isParams = selectModel.isParams
            dto.datatype = _parseObject(selectModel.specs)
            dto.order = selectModel.modelOrder
            dto.formula = selectModel.formula
            dto.tempSlaveId = selectModel.tempSlaveId
            self._setCacheThingsModelByProductId(productId)
        else:
            dto = fastjson.loads(java_str(value), PropertyDto)
        return dto

    def getBatchCacheThingsModelByProductIds(self, productIds: list) -> dict:  # 方法未使用
        keys = []
        for productId in productIds:
            key = RedisKeyBuilder.buildTSLCacheKey(productId)
            if key not in keys:
                keys.append(key)
        map_ = self.redisCache.getStringAllByKeys(keys)
        if len(map_) != len(productIds):
            for productId in productIds:
                key = RedisKeyBuilder.buildTSLCacheKey(productId)
                if map_.get(key) is not None:
                    continue
                map_[key] = self._setCacheThingsModelByProductId(productId)
        return map_

    # ---- writing

    def insertThingsModel(self, thingsModel: Any) -> int:
        input_ = ThingsModel()  # 物模型标识符不能重复 TODO 重复查询待优化
        input_.productId = thingsModel.productId
        list_ = self.thingsModelMapper.selectThingsModelList(input_)
        isRepeat = any(_equals(x.identifier, thingsModel.identifier) for x in list_)
        if not isRepeat:
            user = security_utils.getLoginUser().user
            thingsModel.tenantId = user.userId
            thingsModel.tenantName = user.userName
            thingsModel.createTime = date_utils.getNowDate()
            result = self.thingsModelMapper.insertThingsModel(thingsModel)
            self._setCacheThingsModelByProductId(thingsModel.productId)  # 更新redis缓存
            return result
        return 2

    def importByTemplateIds(self, input: ImportThingsModelInput) -> int:  # 导入通用物模型
        inputParameter = ThingsModel()
        inputParameter.productId = input.productId
        dbList = self.thingsModelMapper.selectThingsModelList(inputParameter)

        user = security_utils.getLoginUser().user
        # 根据ID集合获取通用物模型列表
        templateList = self.thingsModelTemplateMapper.selectThingsModelTemplateByTemplateIds(
            input.templateIds
        )
        # 转换为产品物模型，并批量插入
        list_ = []
        repeatCount = 0
        for template in templateList:
            thingsModel = ThingsModel()
            copyProperties(template, thingsModel)
            thingsModel.tenantId = user.userId
            thingsModel.tenantName = user.userName
            thingsModel.createTime = date_utils.getNowDate()
            thingsModel.productId = input.productId
            thingsModel.productName = input.ProductName
            thingsModel.modelId = template.templateId
            thingsModel.modelName = template.templateName
            thingsModel.isReadonly = template.isReadonly
            thingsModel.isMonitor = template.isMonitor
            thingsModel.isChart = template.isChart
            thingsModel.isSharePerm = template.isSharePerm
            thingsModel.isHistory = template.isHistory
            thingsModel.modelOrder = template.modelOrder
            if string_utils.isNotEmpty(template.tempSlaveId):  # 兼容modbsu
                thingsModel.tempSlaveId = java_parse_int(java_split(template.tempSlaveId, "#")[1])
            isRepeat = any(_equals(x.identifier, thingsModel.identifier) for x in dbList)
            if isRepeat:
                repeatCount += 1
            else:
                list_.append(thingsModel)
        if list_:
            self.thingsModelMapper.insertBatchThingsModel(list_)
            self._setCacheThingsModelByProductId(input.productId)  # 更新redis缓存
        return repeatCount

    def updateThingsModel(self, thingsModel: Any) -> int:
        input_ = ThingsModel()  # 物模型标识符不能重复 TODO 重复查询待优化
        input_.productId = thingsModel.productId
        list_ = self.thingsModelMapper.selectThingsModelList(input_)
        # the second comparison unboxes both ids, but only for a row whose identifier is the same
        isRepeat = any(
            _equals(x.identifier, thingsModel.identifier) and _unbox(x.modelId) != _unbox(thingsModel.modelId)
            for x in list_
        )
        if not isRepeat:
            thingsModel.updateTime = date_utils.getNowDate()
            result = self.thingsModelMapper.updateThingsModel(thingsModel)
            self._setCacheThingsModelByProductId(thingsModel.productId)  # 更新redis缓存
            return result
        return 2

    def deleteThingsModelByModelIds(self, modelIds: list) -> int:  # noqa: N802
        thingsModel = self.thingsModelMapper.selectThingsModelByModelId(modelIds[0])
        result = self.thingsModelMapper.deleteThingsModelByModelIds(modelIds)
        self._setCacheThingsModelByProductId(_deref(thingsModel).productId)  # 更新redis缓存
        return result

    def deleteThingsModelByModelId(self, modelId: int | None) -> int:  # noqa: N802
        thingsModel = self.thingsModelMapper.selectThingsModelByModelId(modelId)
        result = self.thingsModelMapper.deleteThingsModelByModelId(modelId)
        self._setCacheThingsModelByProductId(_deref(thingsModel).productId)  # 更新redis缓存
        return result

    def importData(self, lists: list, tempSlaveId: int | None) -> str:  # 导入采集点数据
        if tempSlaveId is None or not lists:
            raise ServiceException(message("things.model.import.data.exception"))
        success = 0
        failure = 0
        succSb = ""
        failSb = ""
        for model in lists:
            try:
                if (
                    model.identifier is None or model.identifier == ""
                ):  # 如果标识符为空，使用寄存器地址作为标识符
                    model.identifier = model.regStr
                reg = model.regStr
                if reg is not None and reg.endswith("H"):  # 16进制
                    hex_ = reg.replace("H", "")
                    model.regAddr = java_parse_int(hex_, 16)
                model.tempSlaveId = tempSlaveId
                _parseSpecs(model)  # 处理数据定义
                self.insertThingsModel(model)
                success += 1
                succSb += "<br/>" + str(success) + ",采集点: " + java_str(model.modelName)
            except Exception as e:
                log.error("导入错误：", exc_info=e)
                failure += 1
                failSb += "<br/>" + str(failure) + ",采集点: " + java_str(model.modelName) + "导入失败"
        if failure > 0:
            raise ServiceException(failSb)
        return succSb

    def selectAllByTemplateId(self, templateId: int | None) -> list:  # noqa: N802
        return self.thingsModelMapper.selectAllByTemplateId(templateId)

    def deleteProductThingsModelAndCacheByProductId(self, productId: int | None) -> None:  # noqa: N802
        self.thingsModelMapper.deleteThingsModelByProductId(productId)
        self.redisCache.deleteObject(RedisKeyBuilder.buildTSLCacheKey(productId))

    def synchronizeVarTempToProduct(self, productIds: list, templateId: int | None) -> None:
        """同步采集点模板: replace the thing models of each product by the template's points."""
        for productId in productIds:
            product = self.productMapper.selectProductByProductId(productId)
            # 删除产品的物模型以及物模型缓存
            self.deleteProductThingsModelAndCacheByProductId(productId)
            # 获取最新的采集点模板数据，并更新到产品以及产品缓存
            thingsModelTemplates = self.modelTemplateService.selectAllByTemplateId(templateId)
            input_ = ImportThingsModelInput()
            input_.templateIds = [template.templateId for template in thingsModelTemplates]
            input_.productId = product.productId
            input_.ProductName = product.productName
            self.importByTemplateIds(input_)
            self._setCacheThingsModelByProductId(productId)  # 更新到产品缓存
            self.redisCache.deleteObject(RedisKeyBuilder.buildModbusCacheKey(productId))  # 清除缓存轮询指令

    def _setCacheThingsModelByProductId(self, productId: int | None) -> str:
        """根据产品ID更新JSON物模型: the Redis hash, the grouped document and the product row."""
        model = ThingsModel()
        model.productId = productId
        thingsModels = self.thingsModelMapper.selectThingsModelList(model)
        # 这里key 1.非modbus为 identify  2. 是modbus设备时使用 identify#设备编号
        pairs: list[tuple[str, str]] = []
        for value in thingsModels:
            key = java_str(value.identifier) + (
                "" if value.tempSlaveId is None else "#" + java_str(value.tempSlaveId)
            )
            # 转换数据，减少不必要数据
            dto = PropertyDto()
            copyProperties(value, dto)
            dto.datatype = _parseObject(value.specs)
            dto.id = value.identifier
            dto.regId = java_str(value.identifier) + (
                "" if value.tempSlaveId is None else "#" + java_str(value.tempSlaveId)
            )
            dto.name = value.modelName
            dto.order = value.modelOrder
            dto.quantity = value.quantity
            dto.code = value.code
            pairs.append((key, fastjson.dumps(dto, class_names=False)))
        things = _toMap(pairs)  # Collectors.toMap: a HashMap

        # 缓存到redis; 先删除缓存
        cacheKey = RedisKeyBuilder.buildTSLCacheKey(productId)
        if self.redisCache.containsKey(cacheKey):
            self.redisCache.deleteObject(cacheKey)
        self.redisCache.hashPutAll(cacheKey, things)
        # 组装成原格式数据
        result = _groupBy(
            [fastjson.loads(x, PropertyDto) for x in things.values()],
            lambda dto: getName(_unbox(dto.type)),
        )
        jsonString = fastjson.dumps(result, class_names=False)
        product = Product()
        product.productId = productId
        product.thingsModelsJson = jsonString
        self.productMapper.updateThingsModelJson(product)
        return jsonString


def _parseObject(text: str | None) -> Any:
    """JSONObject.parseObject(text): null for null, else the object in the text's own order."""
    return None if text is None else fastjson.loads(text)


def _element(array: list, index: int):
    """array[index] with the ArrayIndexOutOfBoundsException of Java."""
    try:
        return array[index]
    except IndexError:
        raise JavaError(str(index), "java.lang.ArrayIndexOutOfBoundsException") from None


def _toMap(pairs: list[tuple[str, str]]) -> dict:
    """Collectors.toMap(keyMapper, valueMapper): a HashMap fed through merge, so its iteration
    order is java_merge_order's; a repeated key is the IllegalStateException of the throwing merger."""
    things: dict[str, str] = {}
    for key, value in pairs:
        if key in things:
            raise JavaError("Duplicate key " + things[key], "java.lang.IllegalStateException")
        things[key] = value
    return {key: things[key] for key in java_merge_order(list(things))}


def _groupBy(items: list, keyer) -> dict:
    """Collectors.groupingBy: a HashMap of lists, in the iteration order of a HashMap."""
    groups: dict[str, list] = {}
    for item in items:
        groups.setdefault(keyer(item), []).append(item)
    return {key: groups[key] for key in java_hash_order(list(groups))}


def _parseSpecs(model: Any) -> None:
    specs: dict[str, Any] = {}  # a JSONObject: insertion order
    datatype = model.datatype
    limitValue = model.limitValue
    if limitValue is not None and limitValue != "":
        values = java_split(limitValue, "/")
        if datatype is None:  # switch over a null string
            raise NullPointerException(None)
        if datatype == "integer":
            specs["max"] = values[1]
            specs["min"] = values[0]
            specs["type"] = datatype
            specs["unit"] = model.unit
            specs["step"] = 0
        elif datatype == "bool":
            specs["type"] = datatype
            specs["trueText"] = values[1]
            specs["falseText"] = values[0]
        elif datatype == "enum":
            list_ = []
            for value in values:
                params = java_split(value, ":")
                enumCls = EnumClass()
                enumCls.text = params[1]
                enumCls.value = params[0]
                list_.append(enumCls)
            specs["type"] = datatype
            specs["enumList"] = list_
        model.specs = fastjson.dumps(specs, class_names=False)


def _unbox(value):
    """A wrapper read as an int or a long: null is a NullPointerException."""
    if value is None:
        raise NullPointerException(None)
    return value


def _deref(value):
    if value is None:  # a field read through a null reference
        raise NullPointerException(None)
    return value


def _equals(value: Any, other: Any) -> bool:
    """value.equals(other): null on the left is a NullPointerException, null on the right is false."""
    return _deref(value) == other
