"""com.fastbee.iot.service.impl.DeviceServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/DeviceServiceImpl.java):
设备: the devices, their thing model values cached in Redis, their users and sub-devices.  The
methods the MQTT runtime alone calls (reporting values, changing status) are ported as far as
they do not need the broker."""

from __future__ import annotations

import logging
import random
from decimal import Decimal
from typing import Any

from fastbee import fastjson
from fastbee.app.common.constant.http_status import FORBIDDEN
from fastbee.app.common.constant.product_auth_constant import AUTHORIZE, CLIENT_ID_AUTH_TYPE_SIMPLE
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.common.enums.data_enum import DataEnum, convert
from fastbee.app.common.enums.things_model_type import ThingsModelType, getType
from fastbee.app.common.utils import date_utils, security_utils, string_utils
from fastbee.app.common.utils.bean.bean_utils import copyProperties
from fastbee.app.iot.domain.device import Device
from fastbee.app.iot.domain.device_log import DeviceLog
from fastbee.app.iot.domain.device_user import DeviceUser
from fastbee.app.iot.domain.function_log import FunctionLog
from fastbee.app.iot.domain.product import Product
from fastbee.app.iot.model.device_mqtt_connect_vo import DeviceMqttConnectVO
from fastbee.app.iot.model.device_relate_user_input import DeviceRelateUserInput
from fastbee.app.iot.model.ThingsModelItem.datatype import Datatype
from fastbee.app.iot.model.ThingsModelItem.things_model import ThingsModel
from fastbee.app.iot.model.ThingsModels.things_model_value_item import ThingsModelValueItem
from fastbee.app.iot.model.ThingsModels.value_item import ValueItem
from fastbee.app.iot.model.user_id_device_id_model import UserIdDeviceIdModel
from fastbee.app.iot.security.iot_credential_access import IotCredentialAccess
from fastbee.app.iot.tsdb.service.impl.my_sql_log_service_impl import MySqlLogServiceImpl
from fastbee.mybatis.tx import transactional
from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, java_hash_order
from fastbee.web.jdtoa import java_double
from fastbee.web.text import java_split, java_str

log = logging.getLogger("fastbee")

TENANT = "tenant"
GENERAL = "general"
ENUM_ITEM = "com.fastbee.iot.model.ThingsModelItem.EnumItem"


def _npe(value: Any) -> None:
    """A getter the Java code unboxes or dereferences without a null check."""
    if value is None:
        raise NullPointerException(None)


def _role_key(role: Any) -> str:
    if role.roleKey is None:  # getRoleKey().equals(..)
        raise NullPointerException(None)
    return role.roleKey


class DeviceServiceImpl:
    def __init__(self) -> None:
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")
        self.deviceUserMapper = container.bean("com.fastbee.iot.mapper.DeviceUserMapper")
        self.thingsModelService = container.bean("com.fastbee.iot.service.impl.ThingsModelServiceImpl")
        self.toolService = container.bean("com.fastbee.iot.service.IToolService")
        self.productService = container.bean("com.fastbee.iot.service.IProductService")
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.logService: MySqlLogServiceImpl = container.bean(
            "com.fastbee.iot.tsdb.service.impl.MySqlLogServiceImpl"
        )
        self.redisCache: RedisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.eventLogMapper = container.bean("com.fastbee.iot.mapper.EventLogMapper")
        self.functionLogService = container.bean("com.fastbee.iot.service.IFunctionLogService")
        self.eventLogService = container.bean("com.fastbee.iot.service.IEventLogService")
        self.productAuthorizeService = container.bean("com.fastbee.iot.service.IProductAuthorizeService")
        self.brokerPort: int | None = settings.get("server.broker.port")  # @Value("${server.broker.port}")

    # ---- reading

    def selectDeviceByDeviceId(self, deviceId: int | None) -> Device:  # noqa: N802
        device = self.deviceMapper.selectDeviceByDeviceId(deviceId)
        _npe(device)  # getProductId() is asked before the null check
        list_ = self.getCacheDeviceStatus(device.productId, device.serialNumber)
        if list_ is not None and len(list_) > 0:
            device.thingsModelValue = fastjson.dumps(
                list_, class_names=False
            )  # redis中获取设备状态（物模型值）
        # 查询子设备
        subBo = Device()
        subBo.gwDevCode = device.serialNumber
        subDeviceList = self.deviceMapper.selectDeviceList(subBo)
        if subDeviceList:  # 获取子设备的首地址
            device.slaveId = subDeviceList[0].slaveId
        device.subDeviceList = subDeviceList
        return device

    def selectDeviceStatistic(self) -> Any:  # noqa: N802
        from fastbee.app.iot.model.device_statistic import DeviceStatistic

        device = Device()
        user = security_utils.getLoginUser().user
        roles = user.roles
        _npe(roles)  # roles.size()
        for i in range(len(roles)):
            if _role_key(roles[i]) == TENANT:
                device.tenantId = user.userId  # 租户查看产品下所有设备
            elif _role_key(roles[i]) == GENERAL:
                device.userId = user.userId  # 用户查看自己设备
        # 获取设备、产品和告警数量
        statistic = self.deviceMapper.selectDeviceProductAlertCount(device)
        if statistic is None:
            return DeviceStatistic()
        # 获取属性、功能和事件
        thingsCount = self.logService.selectCategoryLogCount(device)
        if thingsCount is None:
            return statistic
        # 组合属性、功能、事件和监测数据
        statistic.propertyCount = thingsCount.propertyCount
        statistic.functionCount = thingsCount.functionCount
        statistic.eventCount = thingsCount.eventCount
        statistic.monitorCount = thingsCount.monitorCount
        return statistic

    def _with_status(self, device: Device | None) -> Device | None:
        """The body of the two by-number queries: the cached thing model values set on the device."""
        if device is not None:
            list_ = self.getCacheDeviceStatus(device.productId, device.serialNumber)
            if list_ is not None and len(list_) > 0:
                device.thingsModelValue = fastjson.dumps(
                    list_, class_names=False
                )  # redis中获取设备状态（物模型值）
        return device

    def selectDeviceBySerialNumber(self, serialNumber: str | None) -> Device | None:  # noqa: N802
        return self._with_status(self.deviceMapper.selectDeviceBySerialNumber(serialNumber))

    def selectShortDeviceBySerialNumber(self, serialNumber: str | None) -> Device | None:  # noqa: N802
        return self._with_status(self.deviceMapper.selectShortDeviceBySerialNumber(serialNumber))

    def selectProductAuthenticate(self, model: Any) -> Any:  # noqa: N802
        return self.deviceMapper.selectProductAuthenticate(model)

    def _scope_of(self, device: Device, break_on_first: bool) -> None:
        """The role loop of the list queries: a tenant sees its tenant's devices, a general user
        their own.  The list queries walk every role; the short lists stop at the first that fit."""
        user = security_utils.getLoginUser().user
        roles = user.roles
        _npe(roles)  # roles.size()
        for role in roles:
            key = _role_key(role)
            if key == TENANT:
                device.tenantId = user.userId  # 租户查看产品下所有设备
            elif key == GENERAL:
                device.userId = user.userId  # 用户查看自己设备
            else:
                continue
            if break_on_first:
                break

    def selectDeviceList(self, device: Device) -> list:  # noqa: N802
        self._scope_of(device, break_on_first=False)
        return self.deviceMapper.selectDeviceList(device)

    def selectUnAuthDeviceList(self, device: Device) -> list:  # noqa: N802
        self._scope_of(device, break_on_first=False)
        return self.deviceMapper.selectUnAuthDeviceList(device)

    def selectDeviceListByGroup(self, device: Device) -> list:  # noqa: N802
        self._scope_of(device, break_on_first=False)
        return self.deviceMapper.selectDeviceListByGroup(device)

    def selectAllDeviceShortList(self) -> list:  # noqa: N802
        device = Device()
        self._scope_of(device, break_on_first=True)
        return self.deviceMapper.selectAllDeviceShortList(device)

    def selectDeviceShortList(self, device: Device) -> list:  # noqa: N802
        self._scope_of(device, break_on_first=True)
        return self.deviceMapper.selectDeviceShortList(device)

    def selectDeviceRunningStatusByDeviceId(self, deviceId: int | None, slaveId: int | None) -> Any:  # noqa: N802
        device = self.deviceMapper.selectDeviceRunningStatusByDeviceId(deviceId)
        _npe(device)  # getProductId()
        thingsModelObject = fastjson.loads(
            self.thingsModelService.getCacheThingsModelByProductId(device.productId)
        )
        properties = fastjson.get_json_array(thingsModelObject, "properties")
        functions = fastjson.get_json_array(thingsModelObject, "functions")
        thingsModelValueItems = self.getCacheDeviceStatus(device.productId, device.serialNumber)
        thingsList: list[ThingsModel] = []  # 物模型转换赋值
        # 判断一下properties 和 functions是否为空, 否则报空指针
        if properties:
            thingsList += self.convertJsonToThingsList(properties, thingsModelValueItems, 1)
        if functions:
            thingsList += self.convertJsonToThingsList(functions, thingsModelValueItems, 2)

        def of_slave(model: ThingsModel) -> bool:
            if slaveId is not None:
                _npe(model.slaveId)  # getSlaveId().intValue()
                return int(model.slaveId) == slaveId
            return True

        # 排序
        thingsList = sorted((model for model in thingsList if of_slave(model)), key=lambda m: -m.order)
        device.thingsModels = thingsList
        device.thingsModelValue = ""
        return device

    def selectThingsModelValueByDeviceId(self, deviceId: int | None) -> list:  # noqa: N802
        device = self.deviceMapper.selectDeviceRunningStatusByDeviceId(deviceId)
        _npe(device)  # getProductId()
        return self.getCacheDeviceStatus(device.productId, device.serialNumber)

    def listThingsModel(self, deviceId: int | None) -> list:  # noqa: N802
        device = self.deviceMapper.selectDeviceByDeviceId(deviceId)
        _npe(device)  # getProductId()
        thingsModelObject = fastjson.loads(
            self.thingsModelService.getCacheThingsModelByProductId(device.productId)
        )
        properties = fastjson.get_json_array(thingsModelObject, "properties")
        functions = fastjson.get_json_array(thingsModelObject, "functions")
        thingsModelValueItems = self.getCacheDeviceStatus(device.productId, device.serialNumber)
        thingsList: list[ThingsModel] = []  # 物模型转换赋值
        if properties:
            thingsList += self.convertJsonToThingsList(properties, thingsModelValueItems, 1)
        if functions:
            thingsList += self.convertJsonToThingsList(functions, thingsModelValueItems, 2)
        return thingsList

    def convertJsonToThingsList(self, jsonArray: list, thingsModelValues: list, type: int) -> list:  # noqa: N802, A002
        """物模型基本类型转换赋值: the cached models of one kind (1 a property, 2 a function) with
        their values."""
        from fastbee.app.common.utils.json.json_utils import isJson

        thingsModelList: list[ThingsModel] = []
        for i in range(len(jsonArray)):
            thingsModel = ThingsModel()
            thingsJson = jsonArray[i]  # getJSONObject(i)
            datatypeJson = fastjson.get_json_object(thingsJson, "datatype")
            thingsModel.id = fastjson.get_string(thingsJson, "id")
            thingsModel.name = fastjson.get_string(thingsJson, "name")
            thingsModel.isMonitor = self._or_zero(fastjson.get_integer(thingsJson, "isMonitor"))
            thingsModel.isReadonly = self._or_zero(fastjson.get_integer(thingsJson, "isReadonly"))
            thingsModel.isChart = self._or_zero(fastjson.get_integer(thingsJson, "isChart"))
            thingsModel.isSharePerm = self._or_zero(fastjson.get_integer(thingsJson, "isSharePerm"))
            thingsModel.isHistory = self._or_zero(fastjson.get_integer(thingsJson, "isHistory"))
            thingsModel.order = self._or_zero(fastjson.get_integer(thingsJson, "order"))
            thingsModel.type = type
            thingsModel.slaveId = fastjson.get_integer(thingsJson, "tempSlaveId")
            thingsModel.regId = fastjson.get_string(thingsJson, "regId")
            # 获取value
            for valueItem in thingsModelValues:
                _npe(valueItem.id)  # getId().equals(..)
                if valueItem.id == thingsModel.id or valueItem.id == thingsModel.regId:
                    thingsModel.value = valueItem.value
                    thingsModel.shadow = valueItem.shadow
                    thingsModel.ts = valueItem.ts
                    break
            # json转DataType(DataType赋值)
            dataType = self.convertJsonToDataType(
                datatypeJson, thingsModelValues, type, java_str(thingsModel.id) + "_"
            )
            thingsModel.datatype = dataType
            if isJson(thingsModel.value):
                jsonObject = fastjson.loads(thingsModel.value)
                _npe(dataType.enumList)  # the for over the enum list
                for enumItem in dataType.enumList:
                    model = ThingsModel()
                    copyProperties(thingsModel, model)
                    model.value = fastjson.get_string(jsonObject, enumItem.value)
                    model.name = enumItem.value
                    thingsModelList.append(model)
            else:
                thingsModelList.append(thingsModel)  # 物模型项添加到集合
        return thingsModelList

    @staticmethod
    def _or_zero(value: int | None) -> int:
        return 0 if value is None else value

    def convertJsonToDataType(  # noqa: N802
        self, datatypeJson: dict | None, thingsModelValues: list, type: int, parentIdentifier: str
    ) -> Datatype:
        """物模型DataType转换."""
        dataType = Datatype()
        if datatypeJson is None:  # 有些物模型数据定义为空的情况兼容
            return dataType
        dataType.type = fastjson.get_string(datatypeJson, "type")
        if dataType.type in ("decimal", "integer"):
            dataType.max = fastjson.get_big_decimal(datatypeJson, "max")
            dataType.min = fastjson.get_big_decimal(datatypeJson, "min")
            dataType.step = fastjson.get_big_decimal(datatypeJson, "step")
            dataType.unit = fastjson.get_string(datatypeJson, "unit")
        elif dataType.type == "bool":
            dataType.falseText = fastjson.get_string(datatypeJson, "falseText")
            dataType.trueText = fastjson.get_string(datatypeJson, "trueText")
        elif dataType.type == "string":
            dataType.maxLength = fastjson.get_integer(datatypeJson, "maxLength")
        elif dataType.type == "enum":
            dataType.enumList = fastjson.parse_array(fastjson.get_string(datatypeJson, "enumList"), ENUM_ITEM)
            dataType.showWay = fastjson.get_string(datatypeJson, "showWay")
        elif dataType.type == "object":
            jsonArray = fastjson.parse_array(fastjson.get_string(datatypeJson, "params"), "Object")
            # 物模型值过滤（parentId_开头）
            thingsModelValues = [
                x for x in thingsModelValues if _npe(x.id) or x.id.startswith(parentIdentifier)
            ]
            thingsList = self.convertJsonToThingsList(jsonArray, thingsModelValues, type)
            # 排序
            thingsList = sorted(thingsList, key=lambda m: -m.order)
            dataType.params = thingsList
        elif dataType.type == "array":
            dataType.arrayType = fastjson.get_string(datatypeJson, "arrayType")
            dataType.arrayCount = fastjson.get_integer(datatypeJson, "arrayCount")
            if "object" == dataType.arrayType:
                # 对象数组
                jsonArray = fastjson.get_json_array(datatypeJson, "params")
                # 物模型值过滤（parentId_开头）
                thingsModelValues = [
                    x for x in thingsModelValues if _npe(x.id) or x.id.startswith(parentIdentifier)
                ]
                thingsList = self.convertJsonToThingsList(jsonArray, thingsModelValues, type)
                # 排序
                thingsList = sorted(thingsList, key=lambda m: -m.order)
                # 数组类型物模型里面对象赋值
                _npe(dataType.arrayCount)  # new List[arrayCount]
                arrayParams = []
                for i in range(dataType.arrayCount):
                    thingsModels = []
                    for j in range(len(thingsList)):
                        thingsModel = ThingsModel()
                        copyProperties(thingsList[j], thingsModel)
                        shadow = thingsList[j].shadow
                        if string_utils.isNotEmpty(shadow):
                            shadows = java_split(shadow, ",")
                            if i + 1 > len(shadows):
                                # 解决产品取消发布，增加数组长度导致设备影子和值赋值失败
                                thingsModel.shadow = " "
                            else:
                                thingsModel.shadow = shadows[i]
                        value = thingsList[j].value
                        if string_utils.isNotEmpty(value):
                            values = java_split(value, ",")
                            if i + 1 > len(values):
                                thingsModel.value = " "
                            else:
                                thingsModel.value = values[i]
                        thingsModels.append(thingsModel)
                    arrayParams.append(thingsModels)
                dataType.arrayParams = arrayParams
        return dataType

    # ---- writing

    @transactional
    def insertDevice(self, device: Device) -> Device:  # noqa: N802
        # 设备编号唯一检查
        existDevice = self.deviceMapper.selectDeviceBySerialNumber(device.serialNumber)
        if existDevice is not None:
            raise ServiceException(
                message("device.insert.fail.device.number.already.exist", device.serialNumber)
            )
        sysUser = security_utils.getLoginUser().user
        # 添加设备
        device.createTime = date_utils.getNowDate()
        device.userId = sysUser.userId
        device.userName = sysUser.userName
        device.rssi = 0
        # 设置租户
        product = self.requireAvailableProduct(device.productId, sysUser)
        device.tenantId = product.tenantId
        device.tenantName = product.tenantName
        device.productName = product.productName
        device.imgUrl = product.imgUrl
        # 随机经纬度和地址
        user = security_utils.getLoginUser().user
        device.networkIp = user.loginIp

        self.deviceMapper.insertDevice(device)
        # 添加设备用户
        deviceUser = DeviceUser()
        deviceUser.userId = sysUser.userId
        deviceUser.userName = sysUser.userName
        deviceUser.phonenumber = sysUser.phonenumber
        deviceUser.deviceId = device.deviceId
        deviceUser.deviceName = device.deviceName
        deviceUser.tenantId = product.tenantId
        deviceUser.tenantName = product.tenantName
        deviceUser.isOwner = 1
        deviceUser.createTime = date_utils.getNowDate()
        self.deviceUserMapper.insertDeviceUser(deviceUser)

        # redis缓存设备默认状态（物模型值）
        self.cacheDeviceStatus(device.productId, device.serialNumber)

        # 返回设备信息
        list_ = self.getCacheDeviceStatus(device.productId, device.serialNumber)
        if list_ is not None and len(list_) > 0:
            device.thingsModelValue = fastjson.dumps(list_, class_names=False)
        # 查询子设备
        subBo = Device()
        subBo.gwDevCode = device.serialNumber
        subDeviceList = self.deviceMapper.selectDeviceList(subBo)
        if subDeviceList:  # 获取子设备的首地址
            device.slaveId = subDeviceList[0].slaveId
        device.subDeviceList = subDeviceList
        return device

    @transactional
    def deviceRelateUser(self, deviceRelateUserInput: DeviceRelateUserInput) -> AjaxResult:  # noqa: N802
        """设备关联用户."""
        operator = security_utils.getLoginUser().user
        sysUser = self.userService.selectUserById(deviceRelateUserInput.userId)
        if sysUser is None:
            raise ServiceException(message("device.user.id.null"))
        for item in deviceRelateUserInput.deviceNumberAndProductIds:
            existDevice = self.deviceMapper.selectDeviceBySerialNumber(item.deviceNumber)
            if existDevice is not None:
                if not IotCredentialAccess.canManageDevice(operator, existDevice):
                    raise ServiceException("无权变更其他用户设备的归属")
                _npe(sysUser.userId)  # getUserId().equals(..)
                if sysUser.userId == existDevice.userId:
                    raise ServiceException(
                        message("now.user.belong.device.can.not.repeat.share", existDevice.serialNumber)
                    )
                if (
                    self.deviceMapper.transferDeviceOwner(
                        device=existDevice, userId=sysUser.userId, userName=sysUser.userName
                    )
                    != 1
                ):
                    raise ServiceException("设备归属已变更，请刷新后重试")
                # 归属更新成功后再替换设备用户关系
                self.deviceUserMapper.deleteDeviceUserByDeviceId(
                    UserIdDeviceIdModel(userId=None, deviceId=existDevice.deviceId)
                )
                # 添加新的设备用户
                deviceUser = DeviceUser()
                deviceUser.userId = sysUser.userId
                deviceUser.userName = sysUser.userName
                deviceUser.phonenumber = sysUser.phonenumber
                deviceUser.deviceId = existDevice.deviceId
                deviceUser.deviceName = existDevice.deviceName
                deviceUser.tenantId = existDevice.tenantId
                deviceUser.tenantName = existDevice.tenantName
                deviceUser.isOwner = 1
                deviceUser.createTime = date_utils.getNowDate()
                if self.deviceUserMapper.insertDeviceUser(deviceUser) != 1:
                    raise ServiceException("保存设备用户关系失败")
            else:
                product = self.requireAvailableProduct(item.productId, operator)
                if operator.userId != sysUser.userId and not IotCredentialAccess.canManageProduct(
                    operator, product
                ):
                    raise ServiceException("无权为其他用户添加此产品的设备")
                result = self.insertDeviceAuto(item.deviceNumber, sysUser.userId, product.productId)
                if result == 0:
                    raise ServiceException(
                        message("device.not.exist.add.fail.please.check.product.id.is.correct")
                    )
        return AjaxResult.success(message("device.add.success"))

    @transactional
    def insertDeviceAuto(self, serialNumber: str | None, userId: int | None, productId: int | None) -> int:  # noqa: N802
        """设备认证后自动添加设备."""
        # 设备编号唯一检查
        count = self.deviceMapper.selectDeviceCountBySerialNumber(serialNumber)
        if count != 0:
            log.error("设备编号：" + java_str(serialNumber) + "已经存在了，新增设备失败")
            return 0
        device = Device()
        device.serialNumber = serialNumber
        user = self.userService.selectUserById(userId)
        _npe(user)  # getUserName()
        device.userId = userId
        device.userName = user.userName
        device.firmwareVersion = Decimal("1.0")
        device.status = 3  # 设备状态（1-未激活，2-禁用，3-在线，4-离线）
        device.activeTime = date_utils.getNowDate()
        device.isShadow = 0
        device.rssi = 0
        device.locationWay = 1  # 1-自动定位，2-设备定位，3-自定义位置
        device.createTime = date_utils.getNowDate()
        # 随机位置
        device.longitude = Decimal(java_double(116.23 - random.random() * 15))
        device.latitude = Decimal(java_double(39.54 - random.random() * 15))
        device.networkAddress = "中国"
        device.networkIp = "127.0.0.1"
        # 设置租户
        product = self.productService.selectProductByProductId(productId)
        if product is None:
            log.error("自动添加设备时，根据产品ID查找不到对应产品")
            return 0
        random_num = int(random.random() * 90) + 10
        device.deviceName = java_str(product.productName) + str(random_num)
        device.tenantId = product.tenantId
        device.tenantName = product.tenantName
        device.imgUrl = product.imgUrl
        device.productId = product.productId
        device.productName = product.productName
        self.deviceMapper.insertDevice(device)

        # 缓存设备状态
        self.cacheDeviceStatus(device.productId, device.serialNumber)

        # 添加设备用户
        deviceUser = DeviceUser()
        deviceUser.userId = userId
        deviceUser.userName = user.userName
        deviceUser.phonenumber = user.phonenumber
        deviceUser.deviceId = device.deviceId
        deviceUser.deviceName = device.deviceName
        deviceUser.tenantId = product.tenantId
        deviceUser.tenantName = product.tenantName
        deviceUser.isOwner = 1
        return self.deviceUserMapper.insertDeviceUser(deviceUser)

    def getDeviceShadowThingsModel(self, device: Device) -> Any:  # noqa: N802
        """获取用户操作设备的影子值."""
        from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
        from fastbee.app.iot.model.ThingsModels.things_model_shadow import ThingsModelShadow

        thingsModelValueItems = self.getCacheDeviceStatus(device.productId, device.serialNumber)
        shadow = ThingsModelShadow()
        # 查询出设置的影子值
        for item in thingsModelValueItems:
            _npe(item.value)  # getValue().equals(getShadow())
            _npe(item.shadow)  # getShadow().equals("")
            if item.value == item.shadow or item.shadow == "":
                continue
            id_ = item.id  # 处理id
            if id_ is not None and "#" in id_:  # modbus类型
                id_ = java_split(id_, "#")[0]
                shadow.properties.append(ThingsModelSimpleItem(id_, item.shadow, item.tempSlaveId, ""))
            elif "," in item.shadow:
                shadows = java_split(item.shadow, ",")
                values = java_split(item.value, ",")
                for i in range(len(shadows)):
                    shaVal = shadows[i]
                    if shaVal != values[i]:
                        shadow.properties.append(
                            ThingsModelSimpleItem("array_0" + str(i) + "_" + java_str(id_), shaVal, "")
                        )
            else:
                shadow.properties.append(ThingsModelSimpleItem(id_, item.shadow, ""))
        return shadow

    def updateDevice(self, device: Device) -> AjaxResult:  # noqa: N802
        # 设备编号唯一检查
        oldDevice = self.deviceMapper.selectDeviceByDeviceId(device.deviceId)
        if oldDevice is None:
            raise ServiceException("设备不存在")
        _npe(oldDevice.serialNumber)  # getSerialNumber().equals(..)
        if oldDevice.serialNumber != device.serialNumber:
            existDevice = self.deviceMapper.selectDeviceBySerialNumber(device.serialNumber)
            if existDevice is not None:
                log.error("设备编号：" + java_str(device.serialNumber) + " 已经存在，新增设备失败")
                return AjaxResult.error(
                    "设备编号：" + java_str(device.serialNumber) + " 已经存在，修改失败", 0
                )
        device.updateTime = date_utils.getNowDate()
        # 所有者只能走设备关联流程变更，租户归属只能由产品决定。
        device.userId = None
        device.userName = None
        device.tenantId = None
        device.tenantName = None
        inactive = 1 == device.status
        productId = device.productId
        if inactive and productId is not None and productId != oldDevice.productId:
            user = security_utils.getLoginUser().user
            if not IotCredentialAccess.canManageDevice(user, oldDevice):
                raise ServiceException("无权更换其他用户设备的产品")
            product = self.requireAvailableProduct(productId, user)
            device.productName = product.productName
            device.tenantId = product.tenantId
            device.tenantName = product.tenantName
        else:
            device.productId = None
            device.productName = None
            productId = oldDevice.productId
        if inactive:
            self.cacheDeviceStatus(productId, device.serialNumber)
        self.deviceMapper.updateDevice(device)
        # 更新前设备状态为禁用，启用后状态默认为离线，满足时下发获取设备最新状态指令
        _npe(oldDevice.status)  # getStatus() == 2 unboxed
        if oldDevice.status == 2:
            _npe(device.status)  # device.getStatus() == 4 unboxed
        return AjaxResult.success_total("修改成功", 1)

    def requireAvailableProduct(self, productId: int | None, user: Any) -> Product:  # noqa: N802
        product = None if productId is None else self.productService.selectProductByProductId(productId)
        if product is None or not IotCredentialAccess.canUseProduct(user, product):
            raise ServiceException("产品不存在或无权使用该产品")
        return product

    def generationDeviceNum(self, type: int | None) -> str:  # noqa: N802, A002
        """生成设备唯一编号: D + userId + 10 random letters and digits, or 12 hex digits."""
        _npe(type)  # type == 3 unboxed
        user = security_utils.getLoginUser().user
        if type == 3:  # Hex随机字符串
            number = self.toolService.generateRandomHex(12)
        else:
            # 设备编号：D + userId + 15位随机字母和数字
            number = "D" + java_str(user.userId) + self.toolService.getStringRandom(10)
        count = self.deviceMapper.getDeviceNumCount(number)
        if count == 0:
            return number
        self.generationDeviceNum(type)
        return ""

    @transactional
    def updateDeviceStatusAndLocation(self, device: Device, ipAddress: str | None) -> int:  # noqa: N802
        """设备状态和定位更新."""
        # 设置自动定位和状态
        if string_utils.isNotBlank(ipAddress):
            if device.activeTime is None:
                device.activeTime = date_utils.getNowDate()
            # 定位方式(1=ip自动定位，2=设备定位，3=自定义)
            if 1 == device.locationWay:
                device.networkIp = ipAddress
        result = self.deviceMapper.updateDeviceStatus(device)
        deviceLog = DeviceLog()
        deviceLog.deviceId = device.deviceId
        deviceLog.deviceName = device.deviceName
        deviceLog.serialNumber = device.serialNumber
        deviceLog.isMonitor = 0
        deviceLog.tenantId = device.tenantId
        deviceLog.userId = device.tenantId
        deviceLog.userName = device.tenantName
        deviceLog.tenantName = device.tenantName
        deviceLog.createTime = date_utils.getNowDate()
        deviceLog.createBy = device.createBy
        deviceLog.mode = 3
        _npe(device.status)  # getStatus() == 3 unboxed
        if device.status == 3:
            deviceLog.logValue = "1"
            deviceLog.remark = "设备上线"
            deviceLog.identify = "online"
            deviceLog.logType = 5
            log.info("设备上线,sn：%s", java_str(device.serialNumber))
        elif device.status == 4:
            deviceLog.logValue = "0"
            deviceLog.remark = "设备离线"
            deviceLog.identify = "offline"
            deviceLog.logType = 6
            log.info("设备离线,sn：%s", java_str(device.serialNumber))
        elif device.status == 2:
            deviceLog.logValue = "2"
            deviceLog.remark = "设备禁用"
            deviceLog.identify = "disable"
            deviceLog.logType = 8
            log.info("设备禁用,sn：%s", java_str(device.serialNumber))
        self.logService.saveDeviceLog(deviceLog)
        return result

    def updateDeviceStatus(self, device: Device) -> int:  # noqa: N802
        return self.deviceMapper.updateDeviceStatus(device)

    def updateDeviceFirmwareVersion(self, device: Device) -> int:  # noqa: N802
        return self.deviceMapper.updateDeviceFirmwareVersion(device)

    @transactional
    def reportDevice(self, device: Device, deviceEntity: Device | None) -> int:  # noqa: N802
        """上报设备信息."""
        # 未采用设备定位则清空定位，定位方式(1=ip自动定位，2=设备定位，3=自定义)
        _npe(deviceEntity)  # getLocationWay() before the null check below
        _npe(deviceEntity.locationWay)  # != 2 unboxed
        if deviceEntity.locationWay != 2:
            device.latitude = None
            device.longitude = None
        result = 0
        if device.userId is not None:
            # 通过配网或者扫码关联设备后，设备的用户信息需要变更
            if deviceEntity.userId != device.userId:  # longValue() of both
                # 先删除设备的所有用户
                self.deviceUserMapper.deleteDeviceUserByDeviceId(
                    UserIdDeviceIdModel(userId=None, deviceId=deviceEntity.deviceId)
                )
                # 添加新的设备用户
                sysUser = self.userService.selectUserById(device.userId)
                _npe(sysUser)  # getUserId()
                deviceUser = DeviceUser()
                deviceUser.userId = sysUser.userId
                deviceUser.userName = sysUser.userName
                deviceUser.phonenumber = sysUser.phonenumber
                deviceUser.deviceId = deviceEntity.deviceId
                deviceUser.deviceName = deviceEntity.deviceName
                deviceUser.tenantId = deviceEntity.tenantId
                deviceUser.tenantName = deviceEntity.tenantName
                deviceUser.isOwner = 1
                deviceUser.createTime = date_utils.getNowDate()
                self.deviceUserMapper.insertDeviceUser(deviceUser)
                # 更新设备用户信息
                device.userName = sysUser.userName
            device.updateTime = date_utils.getNowDate()
            if deviceEntity.activeTime is None:
                device.activeTime = date_utils.getNowDate()
            # 不更新物模型
            device.thingsModelValue = None
            result = self.deviceMapper.updateDeviceBySerialNumber(device)
        return result

    def resetDeviceStatus(self, deviceNum: str | None) -> int:  # noqa: N802
        return self.deviceMapper.resetDeviceStatus(deviceNum)

    @transactional
    def deleteDeviceByDeviceId(self, deviceId: int | None) -> int:  # noqa: N802
        user = security_utils.getLoginUser().user
        # 是否为普通用户，普通用户如果不是设备所有者，只能删除设备用户和用户自己的设备关联分组信息
        isGeneralUser = False
        roles = user.roles
        _npe(roles)
        for role in roles:
            if _role_key(role) == GENERAL:
                isGeneralUser = True
                break
        device = self.deviceMapper.selectDeviceByDeviceId(deviceId)
        _npe(device)  # getUserId().longValue()
        if isGeneralUser:
            _npe(device.userId)  # compared before the owner test only a general user makes
        if isGeneralUser and device.userId != user.userId:
            # 删除用户分组中的设备 普通用户，且不是设备所有者。
            self.deviceMapper.deleteDeviceGroupByDeviceId(
                UserIdDeviceIdModel(userId=user.userId, deviceId=deviceId)
            )
            # 删除用户的设备用户信息。
            self.deviceUserMapper.deleteDeviceUserByDeviceId(
                UserIdDeviceIdModel(userId=user.userId, deviceId=deviceId)
            )
        else:
            # 删除设备分组。  租户、管理员和设备所有者
            self.deviceMapper.deleteDeviceGroupByDeviceId(UserIdDeviceIdModel(userId=None, deviceId=deviceId))
            # 删除设备用户。
            self.deviceUserMapper.deleteDeviceUserByDeviceId(
                UserIdDeviceIdModel(userId=None, deviceId=deviceId)
            )
            # 批量删除设备监测日志
            self.logService.deleteDeviceLogByDeviceNumber(device.serialNumber)
            # 批量删除设备事件日志
            self.eventLogService.deleteEventLogByDeviceNumber(device.serialNumber)
            # 批量删除设备功能日志
            self.functionLogService.deleteFunctionLogByDeviceNumber(device.serialNumber)
            # redis中删除设备物模型（状态）
            key = RedisKeyBuilder.buildTSLVCacheKey(device.productId, device.serialNumber)
            self.redisCache.deleteObject(key)
            # 删除设备
            self.deviceMapper.deleteDeviceByDeviceIds([deviceId])
        # 查询是否有子设备
        subDeviceCount = self.getSubDeviceCount(device.serialNumber)
        if subDeviceCount is not None and subDeviceCount > 0:
            self.deleteSubDevice(device.serialNumber)
        return 1

    def deleteSubDevice(self, gwCode: str | None) -> None:  # noqa: N802
        """根据网关编号删除子设备."""
        self.deviceMapper.deleteSubDevice(gwCode)

    def selectProtocolBySerialNumber(self, serialNumber: str | None) -> Any:  # noqa: N802
        return self.deviceMapper.selectProtocolBySerialNumber(serialNumber)

    def selectDevicesByProductId(self, productId: int | None, hasSub: int | None) -> list:  # noqa: N802
        return self.deviceMapper.selectDevicesByProductId(productId, hasSub)

    def selectDeviceActive(self) -> list:  # noqa: N802
        return self.deviceMapper.selectDeviceActive()

    def getSubDeviceCount(self, gwDevCode: str | None) -> int | None:  # noqa: N802
        return self.deviceMapper.getSubDeviceCount(gwDevCode)

    def batchChangeStatus(self, serialNumbers: list, status: Any) -> None:  # noqa: N802
        """批量更新设备状态 (the broker's runtime calls it)."""
        from fastbee.app.common.enums.device_status import DeviceStatus

        if not serialNumbers:
            return
        if DeviceStatus.OFFLINE == status:  # 设备离线
            self.deviceMapper.batchChangeOffline(serialNumbers)
        elif DeviceStatus.ONLINE == status:
            self.deviceMapper.batchChangeOnline(serialNumbers)
        container.bean("com.fastbee.iot.service.cache.IDeviceCache").updateBatchDeviceStatusCache(
            serialNumbers, status
        )

    def selectOnlineModbusDevices(self) -> list:  # noqa: N802
        return self.deviceMapper.selectOnlineModbusDevices()

    def selectDeviceNoModel(self, serialNumber: str | None) -> Device | None:  # noqa: N802
        """根据设备编号查询设备信息 -不带缓存物模型值."""
        return self.deviceMapper.selectDeviceBySerialNumber(serialNumber)

    def getMqttConnectData(self, deviceId: int | None) -> DeviceMqttConnectVO:  # noqa: N802
        """获取设备MQTT连接参数."""
        connectVO = DeviceMqttConnectVO()
        tenantId = IotCredentialAccess.managedTenantId(security_utils.getLoginUser().user)
        deviceMqttVO = self.deviceMapper.selectMqttConnectData(deviceId=deviceId, tenantId=tenantId)
        if deviceMqttVO is None:
            raise ServiceException("设备不存在或无权查看 MQTT 连接参数", FORBIDDEN)
        # 不管认证方式，目前就只返回简单认证方式
        if AUTHORIZE == deviceMqttVO.isAuthorize:
            # 查询产品授权码
            productAuthorizeList = self.productAuthorizeService.listByProductId(deviceMqttVO.productId)
            if not productAuthorizeList:
                raise ServiceException(message("device.get.authorization.fail.please.config"))
            collect = [p for p in productAuthorizeList if p.productId == deviceMqttVO.deviceId]
            productAuthorize = productAuthorizeList[0] if not collect else collect[0]
            password = java_str(deviceMqttVO.mqttPassword) + "&" + java_str(productAuthorize.authorizeCode)
        else:
            password = deviceMqttVO.mqttPassword
        clientId = (
            CLIENT_ID_AUTH_TYPE_SIMPLE
            + "&"
            + java_str(deviceMqttVO.serialNumber)
            + "&"
            + java_str(deviceMqttVO.productId)
            + "&"
            + java_str(deviceMqttVO.userId)
        )
        # 组装返回结果
        connectVO.clientId = clientId
        connectVO.username = deviceMqttVO.mqttAccount
        connectVO.passwd = password
        connectVO.port = self.brokerPort
        connectVO.subscribeTopic = (
            "/"
            + java_str(deviceMqttVO.productId)
            + "/"
            + java_str(deviceMqttVO.serialNumber)
            + "/function/get"
        )
        connectVO.reportTopic = (
            "/"
            + java_str(deviceMqttVO.productId)
            + "/"
            + java_str(deviceMqttVO.serialNumber)
            + "/property/post"
        )
        return connectVO

    # ---- the cache of thing model values

    def cacheDeviceStatus(
        self, productId: int | None, serialNumber: str | None
    ) -> list[ThingsModelValueItem]:  # noqa: N802
        """缓存设备状态到redis: every property and function of the product's cached models,
        empty, in the device's hash of values.  The map is a HashMap, so the hash receives the
        fields in its iteration order."""
        # 获取物模型,设置默认值
        thingsModels = self.thingsModelService.getCacheThingsModelByProductId(productId)
        thingsModelObject = fastjson.loads(thingsModels)
        valueList = []
        for kind in ("properties", "functions"):
            array = fastjson.get_json_array(thingsModelObject, kind)
            if array:
                valueList += [
                    fastjson.loads(fastjson.dumps(x, class_names=False), ThingsModelValueItem) for x in array
                ]
        key = RedisKeyBuilder.buildTSLVCacheKey(productId, serialNumber)
        maps: dict[str, str] = {}
        for item in valueList:
            id_ = item.id if item.tempSlaveId is None else item.id + "#" + str(item.tempSlaveId)
            _npe(item.datatype)  # getParams() is asked of it before the null check
            params = item.datatype.params
            valueItem = ValueItem()
            valueItem.value = ""
            valueItem.id = id_
            valueItem.name = item.name
            valueItem.shadow = ""
            dataEnum = convert(item.datatype.type)
            _npe(dataEnum)  # switch over a null constant
            if dataEnum in (DataEnum.INTEGER, DataEnum.DECIMAL, DataEnum.STRING, DataEnum.ENUM):
                if item.tempSlaveId is not None:
                    valueItem.slaveId = item.tempSlaveId
                    valueItem.regArr = item.id
                maps[id_] = fastjson.dumps(valueItem, class_names=False)
            elif dataEnum == DataEnum.ARRAY:
                # 数组元素赋值（英文逗号分割的字符串,包含简单类型数组和对象类型数组，数组元素ID格式：array_01_humidity）
                defaultValue = " "
                if item.datatype.arrayType is None or item.datatype.arrayCount is None:
                    raise NullPointerException(None)
                for _ in range(item.datatype.arrayCount):
                    defaultValue += ", "  # 默认值需要保留为空格,便于解析字符串为数组
                if item.datatype.arrayType == "object":
                    for param in _list_or_npe(params):
                        valueItem.value = defaultValue
                        valueItem.shadow = defaultValue
                        valueItem.name = param.name
                        valueItem.id = param.id
                        maps[param.id] = fastjson.dumps(valueItem, class_names=False)
                else:
                    valueItem.value = defaultValue
                    valueItem.shadow = defaultValue
                    valueItem.id = item.id
                    maps[item.id] = fastjson.dumps(valueItem, class_names=False)
            elif dataEnum == DataEnum.OBJECT:
                for param in _list_or_npe(params):
                    valueItem.name = param.name
                    valueItem.id = param.id
                    maps[param.id] = fastjson.dumps(valueItem, class_names=False)
        self.redisCache.hashPutAll(key, {name: maps[name] for name in java_hash_order(list(maps))})
        return valueList

    def reportDeviceThingsModelValue(  # noqa: N802
        self,
        input: Any,
        type: int,
        isShadow: bool,  # noqa: A002, N803
    ) -> list:
        """设备上报物模型值: the values into the device's hash of cached items, and, online, the
        history rows the models ask for.  The map is a HashMap, so the hash receives the fields in
        its iteration order."""

        key = RedisKeyBuilder.buildTSLVCacheKey(input.productId, input.deviceNumber)
        maps: dict[str, str] = {}
        list_: list = []
        device_log_list: list[DeviceLog] = []  # 属性存储集合
        function_log_list: list[FunctionLog] = []  # 指令存储集合
        if input.thingsModelValueRemarkItem is None:  # the for over a null list
            raise NullPointerException(None)
        for item in input.thingsModelValueRemarkItem:
            identity = item.id
            slave_id = item.slaveId if input.slaveId is None else input.slaveId
            serial_number = (
                input.deviceNumber if slave_id is None else input.deviceNumber + "_" + str(slave_id)
            )
            if identity.startswith("array_"):
                identity = identity[9:]
            # 查询redis中物模型
            identity = identity + (("#" + str(slave_id)) if slave_id is not None else "")
            dto = self.thingsModelService.getSingleThingModels(input.productId, identity)
            if dto is None:
                continue
            id_, value = item.id, item.value
            # ★★★ 处理数据 - 开始 ★★★
            cache_value = self.redisCache.getCacheMapValue(key, identity)
            value_item = fastjson.loads(java_str(cache_value), ValueItem) if cache_value is not None else None
            if value_item is None:  # JSON.parseObject(null, ..) answers null
                value_item = ValueItem()
                value_item.id = id_
                value_item.slaveId = dto.tempSlaveId
                value_item.regArr = id_
            if id_.startswith("array_"):
                # 查询是否有缓存，如果没有先进行缓存
                if not self.redisCache.containsKey(key):
                    device = self.selectDeviceBySerialNumber(input.deviceNumber)
                    self.selectDeviceByDeviceId(device.deviceId)
                index = int(id_[6:8])
                if isShadow:
                    shadows = _split_null(value_item.shadow)
                    shadows[index] = value
                    value_item.shadow = ",".join(shadows)
                else:
                    # 设置值，获取数组值，然后替换其中元素
                    value_item.ts = date_utils.getNowDate()
                    values = _split_null(value_item.value)
                    values[index] = value
                    value_item.value = ",".join(values)
                    shadows = _split_null(value_item.shadow)
                    shadows[index] = value
                    value_item.shadow = ",".join(shadows)
                self.redisCache.setCacheMapValue(key, identity, fastjson.dumps(value_item, class_names=False))
            else:
                if isShadow:
                    value_item.shadow = value
                else:
                    value_item.value = value
                    value_item.shadow = value
                    value_item.ts = date_utils.getNowDate()
                maps[identity] = fastjson.dumps(value_item, class_names=False)
            # ★★★ 处理数据 - 结束 ★★★
            # ★★★ 存储数据 - 开始 ★★★
            model_type = getType(dto.type)
            device = self.selectDeviceBySerialNumber(serial_number)
            if model_type == ThingsModelType.PROP:
                if dto.isHistory == 1:
                    device_log = DeviceLog()
                    device_log.serialNumber = serial_number
                    device_log.logType = type
                    # 1=影子模式，2=在线模式，3=其他
                    device_log.mode = 1 if isShadow else 2
                    # 设备日志值
                    device_log.logValue = value
                    device_log.remark = item.remark
                    device_log.identify = id_
                    device_log.createTime = date_utils.getNowDate()
                    device_log.createBy = device.createBy
                    device_log.userId = device.tenantId
                    device_log.userName = device.tenantName
                    device_log.tenantId = device.tenantId
                    device_log.tenantName = device.tenantName
                    device_log.modelName = dto.name
                    device_log.isMonitor = dto.isMonitor
                    device_log_list.append(device_log)
            elif model_type == ThingsModelType.SERVICE:
                if dto.isHistory == 1:
                    function = FunctionLog()
                    function.createTime = date_utils.getNowDate()
                    function.funValue = value
                    function.serialNumber = input.deviceNumber
                    function.identify = id_
                    function.showValue = value
                    # 属性获取
                    function.funType = 2
                    function.userId = device.tenantId
                    function.createBy = device.createBy
                    function.modelName = dto.name
                    function_log_list.append(function)
            else:
                event = DeviceLog()
                event.deviceId = device.deviceId
                event.deviceName = device.deviceName
                event.logValue = value
                event.serialNumber = serial_number
                event.identify = id_
                event.logType = 3
                event.isMonitor = 0
                event.userId = device.tenantId
                event.userName = device.tenantName
                event.tenantId = device.tenantId
                event.tenantName = device.tenantName
                event.createTime = date_utils.getNowDate()
                event.createBy = device.createBy
                # 1=影子模式，2=在线模式，3=其他
                event.mode = 2
                event.modelName = dto.name
                event.remark = item.remark
                device_log_list.append(event)
            list_.append(item)
        self.redisCache.hashPutAll(key, {name: maps[name] for name in java_hash_order(list(maps))})
        if function_log_list and not isShadow:
            self.functionLogService.insertBatch(function_log_list)
        if device_log_list and not isShadow:
            base_ts = date_utils.getTimestamp()
            for i, device_log in enumerate(device_log_list):
                # 每条间隔1毫秒，避免TDengine时间冲突
                device_log.ts = date_utils.millis_date(base_ts + i)
                self.logService.saveDeviceLog(device_log)
        # ★★★ 存储数据 - 结束 ★★★
        return list_

    def getCacheDeviceStatus(self, productId: int | None, deviceNumber: str | None) -> list:  # noqa: N802
        key = RedisKeyBuilder.buildTSLVCacheKey(productId, deviceNumber)
        map_ = self.redisCache.hashEntity(key)
        if not map_:
            return self.cacheDeviceStatus(productId, deviceNumber)  # 缓存设备状态（物模型值）到redis
        # 获取redis缓存的物模型值
        return [fastjson.loads(s, ThingsModelValueItem) for s in map_.values()]

    def getDeviceNumsByProductId(self, productId: int | None) -> list:  # noqa: N802
        """根据产品ID获取产品下所有编号."""
        return self.deviceMapper.getDeviceNumsByProductId(productId)


def _list_or_npe(params):
    """The list to walk: a null one is a NullPointerException, as the for statement is in Java."""
    if params is None:
        raise NullPointerException(None)
    return params


def _split_null(text: str | None) -> list[str]:
    """String.split(",") on the cached array text: a null is a NullPointerException, as .split()
    on it is in Java."""
    if text is None:
        raise NullPointerException(None)
    return text.split(",")
