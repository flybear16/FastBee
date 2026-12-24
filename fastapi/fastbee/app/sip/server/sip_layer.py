"""com.fastbee.sip.server.SipLayer (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/SipLayer.java).

The @Bean methods of the SIP stack: the SipFactory, the stack and the UDP provider.  With
``sip.enabled`` false — this deployment's setting, on both backends — ``startUdpListener``
answers a NullSipProvider, whose getNewCallId and getNewClientTransaction return null; a live
UDP listener is the SIP-signaling unit's port."""

from __future__ import annotations

import logging

from fastbee.app.sip.conf.sys_sip_config import SysSipConfig
from fastbee.app.sip.server.jain_sip import NullSipProvider, SipFactory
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
    """@Bean("udpSipServer") SipProvider startUdpListener(): the NullSipProvider while the
    listener is off."""
    global _udp_sip_server
    if _udp_sip_server is None:
        sipConfig: SysSipConfig = container.bean("com.fastbee.sip.conf.SysSipConfig")  # noqa: N806
        if sipConfig.isEnabled():
            # sipStack.createListeningPoint(ip, port, "UDP") and the live provider are the SIP
            # unit's port; this environment never takes the branch.
            raise NotImplementedError("the UDP SIP listener is not ported yet")
        _udp_sip_server = NullSipProvider()
    return _udp_sip_server


def udpSipServer():  # noqa: N802
    """The bean the @Qualifier("udpSipServer") fields hold."""
    global _udp_sip_server
    if _udp_sip_server is None:
        _udp_sip_server = startUdpListener()
    return _udp_sip_server


def _message(error: Exception) -> str | None:
    from fastbee.web.errors import get_message

    return get_message(error)
