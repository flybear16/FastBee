"""com.google.common.net.HostAndPort and com.google.common.net.InetAddresses (guava 32.0.1-jre).

Hand-written helpers for the webhook's peer address and the device-auth limiter, with the
semantics the jar's bytecode has: a literal is hex digits around '.' or ':' (plus one '%' zone
suffix that only IPv6 accepts, dropped with the rest of the text from it on), IPv4 rejects
leading zeros and octets over 255, IPv6 wants 2..8 colons with at most one '::' that cannot sit
where its parts would not fit, and ``toAddrString`` prints a v4 as its dotted quad and a v6 as
lowercase hextets with the longest zero run replaced by '::' (never brackets, never a dotted
quad inside v6).
"""

from __future__ import annotations

_INT_MAX = 2147483647


class _GuavaArgumentError(ValueError):
    """java.lang.IllegalArgumentException, the exception Guava's parsing throws."""


# ---------------------------------------------------------------- InetAddresses


def isInetAddress(ipString: str | None) -> bool:  # noqa: N802
    """InetAddresses.isInetAddress: forString without the address, false where it throws."""
    try:
        forString(ipString)
    except _GuavaArgumentError:
        return False
    return True


def forString(ipString: str | None) -> bytes:  # noqa: N802
    """InetAddresses.forString: the 4 or 16 address bytes, IllegalArgumentException otherwise."""
    raw = _ip_string_to_bytes(_require_string(ipString))
    if raw is None:
        raise _GuavaArgumentError(f"'{ipString}' is not an IP string literal.")
    return raw


def toAddrString(ip: bytes) -> str:  # noqa: N802
    """InetAddresses.toAddrString(InetAddress): dotted quad for v4, compressed lowercase hextets
    for v6."""
    if ip is None:
        raise _GuavaArgumentError("ip")  # NullPointerException("ip") in Java
    if len(ip) == 4:
        return ".".join(str(octet & 0xFF) for octet in ip)
    hextets = [(ip[2 * i] & 0xFF) << 8 | (ip[2 * i + 1] & 0xFF) for i in range(8)]
    _compress_longest_run_of_zeroes(hextets)
    return _hextets_to_ipv6_string(hextets)


def _require_string(ipString: str | None) -> str:  # noqa: N802, A002
    if ipString is None:
        raise _GuavaArgumentError("null")  # checkNotNull: NullPointerException in Java
    return ipString


def _ip_string_to_bytes(ipString: str) -> bytes | None:  # noqa: A002
    """InetAddresses.ipStringToBytes.  Characters outside [0-9a-fA-F.:] are refused, except one
    '%': from it on the text is dropped (the scope id), and only then when the address has a
    colon; a dotted quad with a zone is refused."""
    has_colon = False
    has_dot = False
    zone = -1
    for i, char in enumerate(ipString):
        if char == ".":
            has_dot = True
        elif char == ":":
            if has_dot:
                return None
            has_colon = True
        elif char == "%":
            zone = i
            break
        elif _digit(char, 16) < 0:
            return None
    if has_colon:
        if has_dot:
            ipString = _convert_dotted_quad_to_hex(ipString)
            if ipString is None:
                return None
        if zone != -1:
            ipString = ipString[:zone]
        return _text_to_numeric_format_v6(ipString)
    if has_dot:
        if zone != -1:
            return None
        return _text_to_numeric_format_v4(ipString)
    return None


def _text_to_numeric_format_v4(ipString: str) -> bytes | None:  # noqa: A002
    if ipString.count(".") + 1 != 4:
        return None
    result = bytearray(4)
    position = 0
    try:
        for i in range(4):
            end = ipString.find(".", position)
            if end == -1:
                end = len(ipString)
            result[i] = _parse_octet(ipString, position, end)
            position = end + 1
    except _NumberFormatException:
        return None
    return bytes(result)


def _parse_octet(ipString: str, begin: int, end: int) -> int:  # noqa: A002
    length = end - begin
    if length <= 0 or length > 3:
        raise _NumberFormatException()
    if length > 1 and ipString[begin] == "0":
        raise _NumberFormatException()  # no leading zero
    octet = 0
    for i in range(begin, end):
        octet *= 10
        digit = _digit(ipString[i], 10)
        if digit < 0:
            raise _NumberFormatException()
        octet += digit
    if octet > 255:
        raise _NumberFormatException()
    return octet


def _text_to_numeric_format_v6(ipString: str) -> bytes | None:  # noqa: A002
    delimiters = ipString.count(":")
    if delimiters < 2 or delimiters > 8:
        return None
    parts_size = 8 - (delimiters + 1)
    skip = False
    for i in range(len(ipString) - 1):
        if ipString[i] == ":" and ipString[i + 1] == ":":
            if skip:
                return None  # more than one '::'
            skip = True
            parts_size += 1
            if i == 0:
                parts_size += 1
            if i == len(ipString) - 2:
                parts_size += 1
    if ipString[0] == ":" and ipString[1] != ":":
        return None
    if ipString[-1] == ":" and ipString[-2] != ":":
        return None
    if skip and parts_size <= 0:
        return None
    if not skip and delimiters + 1 != 8:
        return None
    written = bytearray()
    index = 1 if ipString[0] == ":" else 0
    try:
        while index < len(ipString):
            end = ipString.find(":", index)
            if end == -1:
                end = len(ipString)
            if ipString[index] == ":":
                for _ in range(parts_size):
                    written += b"\x00\x00"
            else:
                hextet = _parse_hextet(ipString, index, end)
                written += bytes([(hextet >> 8) & 0xFF, hextet & 0xFF])
            index = end + 1
    except _NumberFormatException:
        return None
    if len(written) > 16:
        raise _GuavaArgumentError("buffer overflow")  # BufferOverflowException, unreachable
    out = bytearray(16)
    out[: len(written)] = written
    return bytes(out)


def _parse_hextet(ipString: str, begin: int, end: int) -> int:  # noqa: A002
    length = end - begin
    if length <= 0 or length > 4:
        raise _NumberFormatException()
    hextet = 0
    for i in range(begin, end):
        hextet <<= 4
        hextet |= _digit(ipString[i], 16)
    return hextet


def _convert_dotted_quad_to_hex(ipString: str) -> str | None:  # noqa: A002
    last_colon = ipString.rfind(":")
    prefix = ipString[: last_colon + 1]
    quad = ipString[last_colon + 1 :]
    raw = _text_to_numeric_format_v4(quad)
    if raw is None:
        return None
    first = "%x" % ((raw[0] & 0xFF) << 8 | (raw[1] & 0xFF))
    second = "%x" % ((raw[2] & 0xFF) << 8 | (raw[3] & 0xFF))
    return prefix + first + ":" + second


def _compress_longest_run_of_zeroes(hextets: list[int]) -> None:
    """The longest run of two or more zeroes is marked -1 in the array."""
    best_start, best_length = -1, 0
    current_start = -1
    for i, value in enumerate(hextets):
        if value != 0:
            if current_start >= 0 and i - current_start > best_length:
                best_start, best_length = current_start, i - current_start
            current_start = -1
        elif current_start < 0:
            current_start = i
    if current_start >= 0 and len(hextets) - current_start > best_length:
        best_start, best_length = current_start, len(hextets) - current_start
    if best_length >= 2:
        for i in range(best_start, best_start + best_length):
            hextets[i] = -1


def _hextets_to_ipv6_string(hextets: list[int]) -> str:
    """Lowercase hextets with the -1 run written '::'."""
    out: list[str] = []
    last_was_number = False
    for i, value in enumerate(hextets):
        this_is_number = value >= 0
        if this_is_number:
            if last_was_number:
                out.append(":")
            out.append("%x" % value)
        elif i == 0 or last_was_number:
            out.append("::")
        last_was_number = this_is_number
    return "".join(out)


def _digit(char: str, radix: int) -> int:
    """Character.digit(char, radix): the ASCII hex letters and figures, then the Unicode decimal
    digits (Arabic-Indic and the rest), else -1."""
    value = ord(char)
    if ord("0") <= value <= ord("9"):
        result = value - ord("0")
    elif ord("a") <= value <= ord("f"):
        result = value - ord("a") + 10
    elif ord("A") <= value <= ord("F"):
        result = value - ord("A") + 10
    else:
        import unicodedata

        decimal = unicodedata.decimal(char, None)
        result = decimal if decimal is not None else -1
    return result if 0 <= result < radix else -1


class _NumberFormatException(Exception):
    """java.lang.NumberFormatException inside the byte parsers."""


# ---------------------------------------------------------------- HostAndPort


class HostAndPort:
    """com.google.common.net.HostAndPort: a host, an optional port and the brackets flag."""

    NO_PORT = -1

    def __init__(self, host: str, port: int, has_brackets: bool) -> None:
        self.host = host
        self.port = port
        self.hasBrackets = has_brackets  # noqa: N815

    def getHost(self) -> str:  # noqa: N802
        return self.host

    @staticmethod
    def fromString(hostPortString: str) -> "HostAndPort":  # noqa: N802, A002
        if hostPortString is None:
            raise _GuavaArgumentError("null")  # checkNotNull
        port_string = None
        has_brackets = False
        if hostPortString.startswith("["):
            host, port_string = _host_and_port_from_bracketed_host(hostPortString)
        else:
            colon_pos = hostPortString.find(":")
            if colon_pos >= 0 and hostPortString.find(":", colon_pos + 1) == -1:
                # Exactly one colon: split into host "host" and port "port".
                host = hostPortString[:colon_pos]
                port_string = hostPortString[colon_pos + 1 :]
            else:
                # 0 or n colons: make the whole string the host.
                host = hostPortString
                has_brackets = colon_pos >= 0
        port = HostAndPort.NO_PORT
        if port_string:  # Strings.isNullOrEmpty
            if not (port_string.startswith("+") or all(_is_ascii(char) for char in port_string)):
                raise _GuavaArgumentError(f"Unparseable port number: {hostPortString}")
            try:
                port = _java_parse_int(port_string)
            except ValueError as error:
                raise _GuavaArgumentError(f"Unparseable port number:{hostPortString}") from error
            if port < 0 or port > 65535:
                raise _GuavaArgumentError(f"Port number out of range: {hostPortString}")
        return HostAndPort(host, port, has_brackets)


def _is_ascii(char: str) -> bool:
    return ord(char) < 128


def _is_digit(char: str) -> bool:
    """Character.isDigit: a Unicode decimal digit (category Nd)."""
    import unicodedata

    return unicodedata.category(char) == "Nd"


def _java_parse_int(text: str) -> int:
    """Integer.parseInt, which reads a sign, then figures only, up to the int range."""
    body = text[1:] if text[:1] in ("+", "-") else text
    if not body or not _ascii_digits(body):
        raise ValueError(text)
    value = int(text)
    if value > _INT_MAX or value < -_INT_MAX - 1:
        raise ValueError(text)
    return value


def _ascii_digits(text: str) -> bool:
    return all("0" <= char <= "9" for char in text)


def _host_and_port_from_bracketed_host(hostPortString: str) -> tuple[str, str]:  # noqa: N802, A002
    if not hostPortString.startswith("["):
        raise _GuavaArgumentError(f"Bracketed host-port string must start with a bracket: {hostPortString}")
    colon_index = hostPortString.find(":")
    close_bracket_index = hostPortString.rfind("]")
    if not (colon_index >= 0 and close_bracket_index > colon_index):
        raise _GuavaArgumentError(f"Invalid bracketed host/port: {hostPortString}")
    host = hostPortString[1:close_bracket_index]
    if close_bracket_index + 1 == len(hostPortString):
        return host, ""
    if hostPortString[close_bracket_index + 1] != ":":
        raise _GuavaArgumentError(f"Only a colon may follow a close bracket: {hostPortString}")
    for i in range(close_bracket_index + 2, len(hostPortString)):
        if not _is_digit(hostPortString[i]):
            raise _GuavaArgumentError(f"Port must be numeric: {hostPortString}")
    return host, hostPortString[close_bracket_index + 2 :]
