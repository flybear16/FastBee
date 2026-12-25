"""com.fastbee.sip.server.SipLayer (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/SipLayer.java).

The @Bean methods of the SIP stack: the SipFactory, the stack and the UDP provider.  With
``sip.enabled`` false — this deployment's setting, on both backends — ``startUdpListener``
answers a NullSipProvider, whose getNewCallId and getNewClientTransaction return null; with
``sip.enabled`` true the live UDP provider of the ported NIST stack answers (unit R4)."""

from __future__ import annotations

import logging
import os

from fastbee.app.sip.conf.sys_sip_config import SysSipConfig
from fastbee.app.sip.server.jain_sip import NullSipProvider, SipFactory
from fastbee.app.sip.server.stack import UdpSipProvider
from fastbee.web import container

log = logging.getLogger("fastbee")

_sip_factory: SipFactory | None = None
_udp_sip_server = None


def createSipFactory() -> SipFactory:  # noqa: N802
    """@Bean("sipFactory") SipFactory createSipFactory(): with SIP enabled it syncs the ZLM
    config first; the ZLM calls fail before they are sent here, as everywhere else."""
    global _sip_factory
    if _sip_factory is None:
        sipFactory = SipFactory.getInstance()  # noqa: N806
        sipFactory.setPathName("gov.nist")
        sipConfig = container.bean("com.fastbee.sip.conf.SysSipConfig")  # noqa: N806
        if sipConfig.isEnabled():
            mediaServerService = container.bean("com.fastbee.sip.service.IMediaServerService")
            zlmApiUtils = container.bean("com.fastbee.sip.util.ZlmApiUtils")
            sipCacheService = container.bean("com.fastbee.sip.service.ISipCacheService")
            media = mediaServerService.selectMediaServerBytenantId(1)
            mediaServer = zlmApiUtils.getMediaServerConfig(media)
            if mediaServer is not None:
                log.info("zlm配置获取成功成功...")
                sipCacheService.updateMediaInfo(mediaServer)
                try:
                    mediaServerService.syncMediaServer(media, media.secret)
                except Exception as e:  # catch (ServiceException e)
                    log.warn("[ZLM] 回调配置未同步 mediaServerId=%s, reason=%s", media.serverId, _message(e))
        _sip_factory = sipFactory
    return _sip_factory


def startUdpListener():  # noqa: N802
    """@Bean("udpSipServer") SipProvider startUdpListener(): with SIP enabled the UDP listening
    point of the NIST stack — the handler components register with its listener, the sip_config
    rows are synced with the yml — and the NullSipProvider while the listener is off."""
    global _udp_sip_server
    if _udp_sip_server is None:
        sipConfig: SysSipConfig = container.bean("com.fastbee.sip.conf.SysSipConfig")  # noqa: N815
        if sipConfig.isEnabled():
            listen_port = int(os.environ.get("FASTBEE_SIP_LISTEN_PORT") or 0) or None  # noqa: N815
            provider = UdpSipProvider(sipConfig.ip, int(sipConfig.port), listen_port)
            provider.addSipListener(container.bean("com.fastbee.sip.server.IGBListener"))
            sipConfigService = container.bean("com.fastbee.sip.service.ISipConfigService")  # noqa: N815
            sipConfigService.syncSipConfig(sipConfig)
            _udp_sip_server = provider  # the bean exists before the handlers ask for it
            from fastbee.app.sip.handler import wiring as handler_wiring  # noqa: PLC0415

            handler_wiring.register()  # Spring's @Component handlers: each adds its method
        else:
            _udp_sip_server = NullSipProvider()
    return _udp_sip_server


async def start_listener() -> None:
    """The listening point opens with the application, on uvicorn's event loop (the way the
    embedded broker's listeners open); nothing to do while SIP is disabled."""
    if isinstance(_udp_sip_server, UdpSipProvider):
        await _udp_sip_server.start()


async def stop_listener() -> None:
    if isinstance(_udp_sip_server, UdpSipProvider):
        await _udp_sip_server.stop()


def gbListener():  # noqa: N802
    """The IGBListener bean the handlers register with."""
    return container.bean("com.fastbee.sip.server.IGBListener")


def udpSipServer():  # noqa: N802
    """The bean the @Qualifier("udpSipServer") fields hold."""
    global _udp_sip_server
    if _udp_sip_server is None:
        _udp_sip_server = startUdpListener()
    return _udp_sip_server


def _message(error: Exception) -> str | None:
    from fastbee.web.errors import get_message

    return get_message(error)
