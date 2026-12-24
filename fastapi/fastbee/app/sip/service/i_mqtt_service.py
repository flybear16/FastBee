"""com.fastbee.sip.service.IMqttService (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/IMqttService.java):
the mqtt publish interface, answered by VideoMqttService."""

from __future__ import annotations

from fastbee.app.sip.service.impl.video_mqtt_service import VideoMqttService

IMqttService = VideoMqttService
