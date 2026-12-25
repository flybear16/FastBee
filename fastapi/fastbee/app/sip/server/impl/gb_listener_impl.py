"""com.fastbee.sip.server.impl.GBListenerImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/impl/GBListenerImpl.java):
the listener of the UDP provider — a request goes to the IReqHandler registered for its method,
a 2xx response to the IResHandler registered for its CSeq method (a 1xx is logged, anything
else warned), the timeout, I/O and dialog events are logged only.  processRequest and
processResponse are @Async("taskExecutor"): the stack calls them on a worker thread."""

from __future__ import annotations

import logging

log = logging.getLogger("com.fastbee.sip.server.impl.GBListenerImpl")


class GBListenerImpl:
    def __init__(self) -> None:
        self.requestProcessorMap: dict[str, object] = {}  # static in Java: one registry per method
        self.responseProcessorMap: dict[str, object] = {}

    def addRequestProcessor(self, method: str, processor) -> None:  # noqa: N802
        self.requestProcessorMap[method] = processor

    def addResponseProcessor(self, method: str, processor) -> None:  # noqa: N802
        self.responseProcessorMap[method] = processor

    def processRequest(self, evt) -> None:  # noqa: N802
        method = evt.getRequest().getMethod()
        processor = self.requestProcessorMap.get(method)
        if processor is None:
            log.warning("不支持方法%s的request", method)
            return
        self.requestProcessorMap.get(method).processMsg(evt)

    def processResponse(self, evt) -> None:  # noqa: N802
        # 处理响应消息
        response = evt.getResponse()
        status = response.getStatusCode()
        # 响应成功
        if 200 <= status < 300:
            log.info("response：%s,", response.getReasonPhrase())
            method = response.getHeader("CSeq").getMethod()
            log.info("接收response响应！status：%s,message:%s,method:%s", status, response.getReasonPhrase(), method)
            processor = self.responseProcessorMap.get(method)
            if processor is not None:
                processor.processMsg(evt)  # a ParseException of the handler is printed, as in Java
        elif 100 <= status < 200:
            log.info("接收response响应！status：%s,,message:%s", status, response.getReasonPhrase())
        else:
            log.warning("接收到失败的response响应！status：%s,,message:%s", status, response.getReasonPhrase())

    def processTimeout(self, timeoutEvent) -> None:  # noqa: N802
        log.info("processTimeout：%s", timeoutEvent)

    def processIOException(self, ioExceptionEvent) -> None:  # noqa: N802
        pass

    def processTransactionTerminated(self, transactionTerminatedEvent) -> None:  # noqa: N802
        pass

    def processDialogTerminated(self, dialogTerminatedEvent) -> None:  # noqa: N802
        pass
