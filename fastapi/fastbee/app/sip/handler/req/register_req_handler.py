"""com.fastbee.sip.handler.req.RegisterReqHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/RegisterReqHandler.java):
the REGISTER of a device — the 401 challenge without credentials, 403 "wrong password" when
neither the product's nor the system password matches, the 200 with Date, Contact and Expires,
then (a registration, not an expiry) the sip_device row and, when the device has channels, the
IoT device (added to the admin when missing, set online) and onRegister's three queries.  A sip
id without a SipConfig is ignored without an answer; Java'sNullPointerException on a device
that could not be added (a default config has no product) is mirrored."""

from __future__ import annotations

import logging

from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.iot.domain.device import Device
from fastbee.app.sip.domain.sip_device import SipDevice
from fastbee.app.sip.handler.req.req_abstract_handler import ReqAbstractHandler, print_stack_trace
from fastbee.app.sip.model import sip_date_value
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import (
    InvalidArgumentException,
    ParseException,
    Response,
    SipException,
)
from fastbee.app.sip.util.digest_auth_util import DigestAuthUtil
from fastbee.web import container
from fastbee.web.errors import NullPointerException

log = logging.getLogger("com.fastbee.sip.handler.req.RegisterReqHandler")


class RegisterReqHandler(ReqAbstractHandler):
    def __init__(self) -> None:
        super().__init__()
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N815
        self.sipDeviceChannelService = container.bean("com.fastbee.sip.service.ISipDeviceChannelService")  # noqa: N815
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")  # noqa: N815
        self.sipConfigService = container.bean("com.fastbee.sip.service.ISipConfigService")  # noqa: N815
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.messageInvoker = container.bean("com.fastbee.sip.server.MessageInvoker")  # noqa: N815
        self.sysSipConfig = container.bean("com.fastbee.sip.conf.SysSipConfig")  # noqa: N815
        self.afterPropertiesSet()  # @Component: registers itself for REGISTER

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addRequestProcessor("REGISTER", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        try:
            log.info("收到注册请求，开始处理")
            request = evt.getRequest()
            # 注册标志  0：未携带授权头或者密码错误  1：注册成功   2：注销成功
            fromHeader = request.getHeader("From")  # noqa: N815
            address = fromHeader.getAddress()
            uri = address.getURI()
            sipId = uri.getUser()  # noqa: N815
            # 取默认Sip配置
            sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(sipId)  # noqa: N815
            if sipConfig is not None:
                # 校验密码是否正确
                authorhead = request.getHeader("Authorization")  # noqa: N815
                if authorhead is None and not string_utils.isEmpty(sipConfig.password):
                    log.info("未携带授权头 回复401，sipId：%s", sipId)
                    response = self.getMessageFactory().createResponse(Response.UNAUTHORIZED, request)
                    DigestAuthUtil().generateChallenge(self.getHeaderFactory(), response, sipConfig.domain)
                    self.getServerTransaction(evt).sendResponse(response)
                    return

                pcheck = DigestAuthUtil().doAuthenticatePlainTextPassword(request, sipConfig.password)  # noqa: N815
                syscheck = DigestAuthUtil().doAuthenticatePlainTextPassword(  # noqa: N815
                    request, self.sysSipConfig.password
                )
                if not pcheck and not syscheck:
                    # 注册失败
                    response = self.getMessageFactory().createResponse(Response.FORBIDDEN, request)
                    response.setReasonPhrase("wrong password")
                    log.info("[注册请求] 密码/SIP服务器ID错误, 回复403 sipId：%s", sipId)
                    self.getServerTransaction(evt).sendResponse(response)
                    return
                response = self.getMessageFactory().createResponse(Response.OK, request)
                # 添加date头
                # 使用自己修改的
                date = sip_date_value.encode()
                response.addHeader(self.getHeaderFactory().createDateHeader(date))

                expiresHeader = request.getHeader("Expires")  # noqa: N815
                # 添加Contact头
                if request.getHeader("Contact") is None:  # addHeader(null): a NullPointerException
                    raise NullPointerException(None)
                response.addHeader(request.getHeader("Contact"))
                # 添加Expires头
                if expiresHeader is None:  # request.getExpires() is null without the header
                    raise NullPointerException(None)
                response.addHeader(expiresHeader)
                viaHeader = request.getHeader("Via")  # noqa: N815
                received = viaHeader.getReceived()  # noqa: N815
                rPort = viaHeader.getRPort()  # noqa: N815
                # 本地模拟设备 received 为空 rPort 为 -1
                # 解析本地地址替代
                if string_utils.isEmpty(received) or rPort == -1:
                    log.warning("本地地址替代! received:%s,rPort:%s [%s:%s]", received, rPort, viaHeader.getHost(), viaHeader.getPort())
                    received = viaHeader.getHost()  # noqa: N815
                    rPort = viaHeader.getPort()  # noqa: N815
                device = SipDevice()
                device.streamMode = "UDP"
                device.deviceSipId = sipId
                device.ip = received
                device.port = rPort
                device.hostAddress = received + ":" + str(rPort)
                # 注销成功
                if expiresHeader is not None and expiresHeader.getExpires() == 0:
                    registerFlag = 2  # noqa: N815
                else:
                    registerFlag = 1  # noqa: N815
                    # 判断TCP还是UDP
                    reqViaHeader = request.getHeader("Via")  # noqa: N815
                    transport = reqViaHeader.getTransport()  # noqa: N815
                    device.transport = "TCP" if transport == "TCP" else "UDP"
                self.getServerTransaction(evt).sendResponse(response)
                # 注册成功
                if registerFlag == 1:
                    log.info("注册成功! sipId:%s", device.deviceSipId)
                    device.registerTime = date_utils.getNowDate()
                    self.sipDeviceService.updateDevice(device)
                    channels = self.sipDeviceChannelService.selectSipDeviceChannelByDeviceSipId(device.deviceSipId)  # noqa: N815
                    if len(channels) > 0:
                        iotdev = self.deviceService.selectDeviceBySerialNumber(device.deviceSipId)  # noqa: N815
                        if iotdev is None:
                            # 添加到统一设备管理 默认添加到admin账号下
                            result = self.deviceService.insertDeviceAuto(device.deviceSipId, 1, sipConfig.productId)  # noqa: N815
                            if result == 1:
                                log.info(  # noqa: N815
                                    "-----------sip设备认证成功,并自动添加设备到系统，SipId:%s---------------",
                                    device.deviceSipId,
                                )
                            iotdev = Device()  # noqa: N815
                        if iotdev.status is None:  # iotdev.getStatus() != 3 unboxes null
                            raise NullPointerException(None)
                        if iotdev.status != 3 and iotdev.status != 2:
                            iotdev.status = 3
                            self.deviceService.updateDeviceStatusAndLocation(iotdev, device.ip)
                        # 重新注册更新设备和通道，以免设备替换或更新后信息无法更新
                        self.onRegister(device)
                    else:
                        log.info("未找到改设备! deviceId:%s", device.deviceId)
                elif registerFlag == 2:
                    log.info("注销成功! deviceId:%s", device.deviceId)
        except (SipException, InvalidArgumentException, ParseException) as e:
            print_stack_trace(e)  # e.printStackTrace()

    def onRegister(self, device) -> None:  # noqa: N802
        # TODO 查询设备信息和下挂设备信息 自动拉流
        self.messageInvoker.deviceInfoQuery(device)
        self.messageInvoker.catalogQuery(device)
        self.messageInvoker.subscribe(device, 0, 0, 3600, "0", None, None)
