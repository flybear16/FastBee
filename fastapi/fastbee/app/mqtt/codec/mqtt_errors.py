"""The codec exceptions of io.netty.handler.codec (DecoderException, EncoderException,
TooLongFrameException) and of netty's mqtt package (MqttIdentifierRejectedException,
MqttUnacceptableProtocolVersionException), with netty's message texts, and DecoderResult,
the decode outcome a decoded MqttMessage carries (a failure is what the adapter sees)."""

from __future__ import annotations


class DecoderException(Exception):
    pass


class EncoderException(Exception):
    pass


class TooLongFrameException(DecoderException):
    pass


class MqttIdentifierRejectedException(DecoderException):
    pass


class MqttUnacceptableProtocolVersionException(DecoderException):
    pass


class DecoderResult:
    """io.netty.handler.codec.DecoderResult: success, or the cause of a failed decode."""

    _SUCCESS: "DecoderResult | None" = None
    _UNFINISHED: "DecoderResult | None" = None

    def __init__(self, cause: Exception | None = None, success: bool = False, unfinished: bool = False) -> None:
        self.cause = cause
        self._success = success
        self._unfinished = unfinished

    @classmethod
    def UNFINISHED(cls) -> "DecoderResult":  # noqa: N802
        if cls._UNFINISHED is None:
            cls._UNFINISHED = DecoderResult(unfinished=True)
        return cls._UNFINISHED

    @classmethod
    def SUCCESS(cls) -> "DecoderResult":  # noqa: N802
        if cls._SUCCESS is None:
            cls._SUCCESS = DecoderResult(success=True)
        return cls._SUCCESS

    @classmethod
    def failure(cls, cause: Exception) -> "DecoderResult":
        return DecoderResult(cause=cause)

    def isSuccess(self) -> bool:  # noqa: N802
        return self._success

    def isFailure(self) -> bool:  # noqa: N802
        return self.cause is not None

    def isFinished(self) -> bool:  # noqa: N802
        return self.cause is not None or self._success

    def toString(self) -> str:  # noqa: N802
        if self._success:
            return "success"
        if self._unfinished:
            return "unfinished"
        text = "failure"
        if self.cause is not None:
            text = f"{text}({type(self.cause).__name__}: {self.cause})"
        return text

    def __str__(self) -> str:
        return self.toString()
