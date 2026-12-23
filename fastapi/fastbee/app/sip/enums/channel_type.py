"""com.fastbee.sip.enums.ChannelType (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/enums/ChannelType.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class ChannelType(JavaEnum):
    __java_name__ = "com.fastbee.sip.enums.ChannelType"
    __constants__ = ('CivilCode', 'BusinessGroup', 'VirtualOrganization', 'Other')

    CivilCode = 'CivilCode'
    BusinessGroup = 'BusinessGroup'
    VirtualOrganization = 'VirtualOrganization'
    Other = 'Other'

ChannelType.CivilCode = ChannelType('CivilCode')
ChannelType.BusinessGroup = ChannelType('BusinessGroup')
ChannelType.VirtualOrganization = ChannelType('VirtualOrganization')
ChannelType.Other = ChannelType('Other')
