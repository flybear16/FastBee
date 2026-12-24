"""Argument binding as Spring MVC's resolvers do it in Spring 5.3.39.

Measured on the Java oracle with raw requests (tests/test_binding.py, tests/test_dispatch.py):

- A ``@PathVariable``, ``@RequestParam`` or ``@RequestHeader`` value arrives as a String and goes
  through the binder's property editors: numbers through CustomNumberEditor (blank is null, every
  whitespace character is stripped, 0x means hexadecimal), booleans through CustomBooleanEditor,
  an array through the array converters (split at commas, each element trimmed, an empty element
  null).  A value that does not convert is "请求参数类型不匹配，参数[x]要求类型为：'T'，但输入值为：'v'",
  with v passed through EscapeUtil.clean.  A required value that is missing is "Required request
  parameter 'x' for method parameter type T is not present"; one that converts to null is
  "... is present but converted to null".
- A parameter of a bean type without annotation is a model attribute: every request parameter whose
  name is a property is set on a new instance, unknown names are ignored, and the first failing
  property raises "Failed to convert value of type 'java.lang.String' to required type 'T' for
  property 'x'; nested exception is <cause>".  The parameters are visited in the iteration order
  of Java's HashMap over their names, which is the order the errors come in.
- A ``@RequestBody`` is read with Jackson.  A body that is missing, blank or ``null`` is
  "Required request body is missing: <method signature>", which the oracle reports per endpoint
  (resources/signatures.json, written by tools/gen_signatures.py).
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastbee.app import aliases
from fastbee.web import context
from fastbee.web.convert import (
    NFE,
    ConversionError,
    parse_date,
    parse_number,
    parse_number_cs,
    to_bool,
    to_bool_cs,
)
from fastbee.web.errors import BindFailure, JavaError, TypeMismatch
from fastbee.web.jackson import JavaBean
from fastbee.web.text import java_trim

WRAPPER = {
    "Byte": "java.lang.Byte",
    "Short": "java.lang.Short",
    "Integer": "java.lang.Integer",
    "Long": "java.lang.Long",
    "Float": "java.lang.Float",
    "Double": "java.lang.Double",
    "Boolean": "java.lang.Boolean",
    "String": "java.lang.String",
    "int": "int",
    "long": "long",
    "short": "short",
    "byte": "byte",
    "float": "float",
    "double": "double",
    "boolean": "boolean",
    "BigDecimal": "java.math.BigDecimal",
    "Date": "java.util.Date",
}
COLLECTIONS = {"List", "ArrayList", "Collection", "Set"}
_PRIMITIVE_NUMBER = {"int": "Integer", "long": "Long", "short": "Short", "byte": "Byte", "float": "Float", "double": "Double"}


def _split(java_type: str) -> tuple[str, list[str]]:
    """``List<DeviceUser>`` -> ``List`` and ``[DeviceUser]``; anything else -> the type and nothing."""
    match = re.fullmatch(r"\s*([^<]+?)\s*<(.*)>\s*", java_type.strip())
    if not match:
        return java_type.strip(), []
    return match.group(1), [item for item in re.split(r",\s*", match.group(2))]


def java_name(java_type: str) -> str:
    """ClassUtils.getQualifiedName(): the erasure of the type, arrays as ``java.lang.Long[]``."""
    base, _ = _split(java_type)
    if base.endswith("[]"):
        return java_name(base[:-2]) + "[]"
    return WRAPPER[base] if base in WRAPPER else _java(base)


_DESCRIPTORS = {
    "boolean": "Z",
    "byte": "B",
    "char": "C",
    "double": "D",
    "float": "F",
    "int": "I",
    "long": "J",
    "short": "S",
}


def class_name(java_type: str) -> str:
    """Class.getName(): ``int``, ``java.lang.Long``, ``[Ljava.lang.Long;`` and ``[[I`` for arrays."""
    base, _ = _split(java_type)
    if not base.endswith("[]"):
        return base if base in _DESCRIPTORS else java_name(base)
    element = base[:-2]
    return (
        "[" + class_name(element)
        if element.endswith("[]")
        else "[" + (_DESCRIPTORS.get(element) or f"L{java_name(element)};")
    )


_JAVA = {
    "List": "java.util.List",
    "ArrayList": "java.util.ArrayList",
    "Map": "java.util.Map",
    "HashMap": "java.util.HashMap",
    "LinkedHashMap": "java.util.LinkedHashMap",
    "Set": "java.util.Set",
    "Collection": "java.util.Collection",
}


def _java(base: str) -> str:
    return _JAVA.get(base) or type_of(base).__java_name__


def simple_name(java_type: str) -> str:
    """Class.getSimpleName() of a Java type as the inventory writes it."""
    base, inner = _split(java_type)
    if inner:
        return f"{simple_name(base)}<{', '.join(simple_name(item) for item in inner)}>"
    if base.endswith("[]"):
        return simple_name(base[:-2]) + "[]"
    return base.rsplit(".", 1)[-1].rsplit("$", 1)[-1]


def type_of(java_type: str) -> type:
    """The Python class of a Java type name that names a class."""
    return aliases.resolve(java_type.strip())


def is_simple(java_type: str) -> bool:
    """Spring's simple types, which an unannotated parameter binds as an optional request parameter."""
    base, inner = _split(java_type)
    if inner:
        return False
    return base in WRAPPER or base.endswith("[]") and base[:-2] in WRAPPER


def convert(source: str | list[str], java_type: str) -> Any:
    """A resolved request value to the Java type; ConversionError when it cannot. A String[] converts element by
    element; an array or collection type splits a String at commas (StringToArrayConverter); any other type takes
    the first element of a String[] (ArrayToObjectConverter) and goes through a property editor for a String."""
    base, inner = _split(java_type)
    if isinstance(source, list):
        if not base.endswith("[]") and base not in COLLECTIONS:
            return _scalar(source[0], base, service=True) if source else None
    elif not base.endswith("[]") and base not in COLLECTIONS:
        return _scalar(source, base)
    element = base[:-2] if base.endswith("[]") else inner[0]
    fields = (
        source
        if isinstance(source, list)
        else [java_trim(field) for field in source.split(",")]
        if source
        else []
    )
    return [_scalar(field, element, service=True) for field in fields]


def _scalar(text: str, base: str, service: bool = False) -> Any:
    """A String to a scalar type: through the property editors the web binder registers, or (``service``) through
    the conversion service, which every element of an array or a String[] goes through."""
    if base in ("String", "java.lang.String", "Object", "java.lang.Object"):
        return text
    if base in ("Boolean", "java.lang.Boolean", "boolean"):
        return to_bool_cs(text) if service else to_bool(text)
    if base in _PRIMITIVE_NUMBER:
        # a primitive parameter is converted as its wrapper class, and an empty text is a
        # NumberFormatException there: no property editor reads it as null
        number = parse_number_cs(text, f"java.lang.{_PRIMITIVE_NUMBER[base]}")
        if number is None:
            raise ConversionError(NFE, f'For input string: "{text}"')
        return number
    if base in INTEGERS or base in ("BigDecimal", "Float", "Double", "float", "double"):
        return (parse_number_cs if service else parse_number)(text, WRAPPER.get(base, base))
    if base in ("Date", "java.util.Date", "LocalDateTime", "LocalDate", "java.time.LocalDateTime"):
        return parse_date(text)
    enum_type = _enum_type(base)
    if enum_type is not None:  # StringToEnumConverterFactory: Enum.valueOf of the trimmed text
        return parse_enum(text, enum_type)
    raise TypeError(f"no converter from String to {base}")


def _enum_type(name: str) -> type | None:
    """The port's enum class a Java type name names, or None when it names no enum."""
    from fastbee.app import aliases
    from fastbee.web.jackson import JavaEnum

    try:
        resolved = aliases.resolve(name.strip())
    except (KeyError, ImportError, AttributeError):
        return None
    return resolved if isinstance(resolved, type) and issubclass(resolved, JavaEnum) else None


def parse_enum(text: str, enum_type: type) -> Any:
    """StringToEnumConverterFactory.StringToEnum.convert: the constant of the trimmed name; a name
    the enum has not is IllegalArgumentException, which the binder reports as a type mismatch."""
    name = text.strip()
    if name in enum_type.__constants__:
        return getattr(enum_type, name)
    raise TypeError(f"no enum constant {getattr(enum_type, '__java_name__', enum_type.__name__)}.{name}")


INTEGERS = {"Byte", "Short", "Integer", "Long", "int", "long", "short", "byte"}
PRIMITIVES = {"int", "long", "short", "byte", "float", "double", "boolean"}
_NULL_PRIMITIVE = (
    "Optional {type} parameter '{name}' is present but cannot be translated into a null value due to being "
    "declared as a primitive type. Consider declaring it as object wrapper for the corresponding primitive type."
)


class UnknownProperty(Exception):
    """The parameter name is not a property of the bean: Spring ignores it."""


class InvalidMediaType(Exception):
    """org.springframework.http.InvalidMediaTypeException."""


def fields_of(target: Any) -> dict[str, Any]:
    return {field.name: field for field in type(target).all_fields()} if isinstance(target, JavaBean) else {}


def content_type_media(content_type: str | None, has_body: bool) -> str | None:
    """The request's Content-Type as MediaType.toString() prints it; None when there is none and no body.

    Measured on the oracle: a value without a charset is reported with ``;charset=UTF-8`` (the
    request encoding Boot's CharacterEncodingFilter sets), a parameter without a value is ignored,
    and the failures read: ``does not contain '/'``, ``does not contain subtype after '/'``,
    ``Invalid token character 'x' in token "y"``, ``'parameter' must not be empty``,
    ``'value' must not be empty``, ``unsupported charset 'x'``,
    ``wildcard type is legal only in '*/*' (all mime types)``.
    """
    if not (content_type or "").strip():  # no header, or an empty one: Tomcat's default when there is a body
        return "application/octet-stream" if has_body else None
    raw = content_type.strip()
    full, _, rest = raw.partition(";")
    full = full.strip()
    if full == "*":
        full = "*/*"
    if "/" not in full:
        raise InvalidMediaType(f"Invalid mime type \"{raw}\": does not contain '/'")
    kind, _, sub = full.partition("/")
    kind, sub = kind.strip(), sub.strip()
    if not sub:
        raise InvalidMediaType(f"Invalid mime type \"{raw}\": does not contain subtype after '/'")
    _check_token(kind, raw)
    _check_token(sub, raw)
    if kind == "*" and sub != "*":
        raise InvalidMediaType(
            f"Invalid mime type \"{raw}\": wildcard type is legal only in '*/*' (all mime types)"
        )
    if kind == "*":
        raise InvalidMediaType("Content-Type cannot contain wildcard type '*'")
    if sub == "*" or sub.startswith("*+"):
        raise InvalidMediaType("Content-Type cannot contain wildcard subtype '*'")
    params: dict[str, str] = {}
    for part in rest.split(";"):
        parameter = part.strip()
        if not parameter:
            continue
        name, equals, value = parameter.partition("=")
        name = name.strip()
        if not name:
            raise InvalidMediaType(f"Invalid mime type \"{raw}\": 'parameter' must not be empty")
        if not equals:
            continue  # a parameter without a value is ignored
        value = value.strip()
        if not value:
            raise InvalidMediaType(f"Invalid mime type \"{raw}\": 'value' must not be empty")
        _check_token(name, raw)
        if name.lower() == "charset":
            if not value.strip('"'):
                raise InvalidMediaType(f"Invalid mime type \"{raw}\": 'value' must not be empty")
            value = _charset_name(value.strip('"'), raw)
        params.setdefault(name, value)
    printed = "".join(f";{name}={_quoted(value)}" for name, value in params.items())
    if not any(name.lower() == "charset" for name in params):
        printed += ";charset=UTF-8"
    return f"{kind.lower()}/{sub.lower()}{printed}"


_TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_CHARSETS = {
    "utf-8": "UTF-8",
    "utf8": "UTF-8",
    "unicode-1-1-utf-8": "UTF-8",
    "iso-8859-1": "ISO-8859-1",
    "iso8859-1": "ISO-8859-1",
    "latin1": "ISO-8859-1",
    "us-ascii": "US-ASCII",
    "ascii": "US-ASCII",
    "gbk": "GBK",
    "gb18030": "GB18030",
    "big5": "Big5",
    "utf-16": "UTF-16",
    "utf-16be": "UTF-16BE",
    "utf-16le": "UTF-16LE",
}


def _check_token(token: str, raw: str) -> None:
    for char in token:
        if not _TOKEN.fullmatch(char):
            raise InvalidMediaType(
                f'Invalid mime type "{raw}": Invalid token character \'{char}\' in token "{token}"'
            )


def _charset_name(value: str, raw: str) -> str:
    import codecs

    try:
        codecs.lookup(value)
    except LookupError:
        raise InvalidMediaType(f"Invalid mime type \"{raw}\": unsupported charset '{value}'") from None
    return _CHARSETS.get(value.lower(), value.upper())


def _quoted(value: str) -> str:
    return value if _TOKEN.fullmatch(value) else json.dumps(value)


class Binder:
    """The arguments of one handler call, in the order of the Java signature."""

    def __init__(
        self,
        request,
        response,
        endpoint,
        variables: dict[str, str],
        json_text: str | None,
        signatures: dict[str, str],
    ):
        self.request = request
        self.response = response
        self.endpoint = endpoint
        self.variables = variables
        self.json_text = json_text
        self.signatures = signatures

    def arguments(self) -> list[Any]:
        return [self.argument(param) for param in self.endpoint.params]

    def argument(self, param) -> Any:
        if param.kind == "servlet":
            return self.request if param.java_type == "HttpServletRequest" else self.response
        if param.kind == "path":
            return self.path_variable(param)
        if param.kind == "header":
            return self.header(param)
        if param.kind == "file" or is_multipart(param.java_type):
            return self.file(param)
        if param.kind == "body":
            return self.body(param)
        annotation = param.annotation("RequestParam")
        if annotation is not None or is_simple(param.java_type):
            return self.request_param(param, annotation or {"required": "false"})  # NamedValueInfo() defaults
        return self.model_attribute(param)

    # --- named values
    @staticmethod
    def _name(param, annotation: dict) -> str:
        return annotation.get("value") or annotation.get("param_name") or param.name

    @staticmethod
    def _required(annotation: dict) -> bool:
        return str(annotation.get("required", "true")).lower() != "false"

    def path_variable(self, param) -> Any:
        annotation = param.annotation("PathVariable") or {}
        name = self._name(param, annotation)
        if name not in self.variables:
            if not self._required(
                annotation
            ):  # @PathVariable(required = false) on "/{userId}": the handler sees null
                return None
            raise BindFailure(f"请求路径中缺少必需的路径变量[{name}]")
        return self.named(
            name,
            param.java_type,
            self._required(annotation),
            annotation.get("defaultValue"),
            self.variables[name],
            "path variable",
        )

    def request_param(self, param, annotation: dict) -> Any:
        """RequestParamMethodArgumentResolver: one value is a String, several are the String[] itself."""
        name = self._name(param, annotation)
        values = self.request.getParameterValues(name)
        source = None if not values else values[0] if len(values) == 1 else list(values)
        return self.named(
            name,
            param.java_type,
            self._required(annotation),
            annotation.get("defaultValue"),
            source,
            "request parameter",
        )

    def header(self, param) -> Any:
        annotation = param.annotation("RequestHeader") or {}
        name = self._name(param, annotation)
        return self.named(
            name,
            param.java_type,
            self._required(annotation),
            annotation.get("defaultValue"),
            self.request.getHeader(name),
            "request header",
        )

    def named(
        self,
        name: str,
        java_type: str,
        required: bool,
        default: str | None,
        source: str | list[str] | None,
        kind: str,
    ) -> Any:
        """AbstractNamedValueMethodArgumentResolver.resolveArgument for one resolved value."""
        if source is None:
            if default is not None:
                source = default
            elif required:
                raise BindFailure(
                    f"Required {kind} '{name}' for method parameter type {simple_name(java_type)} is not present"
                )
        elif source == "" and default is not None:
            source = default
        value = self.convert(source, java_type, name)
        if value is not None:
            return value
        if (
            java_type in PRIMITIVES
        ):  # handleNullValue: a primitive boolean is false, any other primitive cannot be null
            if java_type == "boolean":
                return False
            raise JavaError(
                _NULL_PRIMITIVE.format(type=java_type, name=name), "java.lang.IllegalStateException"
            )
        if required and default is None:
            raise BindFailure(
                f"Required {kind} '{name}' for method parameter type {simple_name(java_type)} is present but converted to null"
            )
        return None

    def convert(self, source: str | list[str] | None, java_type: str, name: str) -> Any:
        if source is None:
            return None
        try:
            return convert(source, java_type)
        except ConversionError as error:
            raise TypeMismatch(name, class_name(java_type), source) from error
        except (TypeError, ValueError, KeyError) as error:
            raise TypeMismatch(name, class_name(java_type), source) from error

    # --- model attribute
    def model_attribute(self, param) -> Any:
        """ServletModelAttributeMethodProcessor: a new bean, bound from the request parameters, which
        WebUtils.getParametersStartingWith collects into a TreeMap: the properties are visited by name."""
        target = type_of(param.java_type)()
        groups: dict[str, list[str]] = {}
        for key, value in self.request.getParameterList():
            groups.setdefault(key, []).append(value)
        first_error: BindFailure | None = None
        for name in sorted(groups, key=lambda name: name.encode("utf-16-be")):  # String.compareTo
            try:
                self.set_property(target, name, groups[name])
            except UnknownProperty:
                pass
            except BindFailure as error:
                first_error = first_error or error
        if first_error is not None:
            raise first_error
        self._validate(param, target)
        return target

    def set_property(self, target: Any, path: str, values: list[str]) -> None:
        """BeanWrapperImpl.setPropertyValue for one property path: ``name``, ``a.b``, ``list[0].c`` or ``map[key]``,
        with autoGrowNestedPaths and autoGrowCollections on, as the web binder has them."""
        steps = _property_path(path)
        node: Any = target
        declared: str | None = None  # the declared type of node, when it came from a field
        for index, (key, indexed) in enumerate(steps):
            last = index == len(steps) - 1
            if isinstance(node, JavaBean):
                fields = fields_of(node)
                if key not in fields:
                    raise UnknownProperty(path)
                declared = fields[key].java_type
                child = getattr(node, key, None)
                if last:
                    setattr(node, key, self.convert_values(values, declared, path))
                    return
                if child is None:
                    child = _grow(declared)
                    if child is None:
                        return  # a String or a number in the path: nothing to descend into
                    setattr(node, key, child)
                node = child
            elif isinstance(node, dict):
                if last:
                    node[key] = self.convert_values(values, _argument(declared, 1), path)
                    return
                child = node.get(key)
                if child is None:
                    return
                node = child
            elif isinstance(node, list):
                if not indexed or not key.isdigit():
                    raise UnknownProperty(path)
                position = int(key)
                while len(node) <= position:  # the list grows to the index
                    node.append(None)
                if last:
                    node[position] = self.convert_values(values, _element_type(declared), path)
                    return
                if node[position] is None:
                    node[position] = _grow(_element_type(declared))
                    if node[position] is None:
                        return
                node = node[position]
            else:
                return

    def convert_values(self, values: list[str], java_type: str, path: str) -> Any:
        """The parameter's value, a String or the String[] of several values, to the property's type."""
        source = "java.lang.String[]" if len(values) > 1 else "java.lang.String"
        try:
            return convert(values if len(values) > 1 else values[0] if values else None, java_type)
        except ConversionError as error:
            raise self._property_error(java_type, path, error, source) from error
        except (
            TypeError,
            ValueError,
            KeyError,
        ) as error:  # no converter for the type: IllegalStateException in Java
            raise self._property_error(java_type, path, None, source) from error

    @staticmethod
    def _property_error(java_type: str, path: str, error: ConversionError | None, source: str) -> BindFailure:
        name = java_name(java_type)
        prefix = f"Failed to convert property value of type '{source}' to required type '{name}' for property '{path}'"
        if error is None:
            nested = (
                f"java.lang.IllegalStateException: Cannot convert value of type '{source}' to required type '{name}' "
                f"for property '{path}': no matching editors or conversion strategy found"
            )
        else:
            nested = f"{error.java_class}: {_java_text(error.message)}"
        return BindFailure(f"{prefix}; nested exception is {nested}")

    # --- body and files
    def body(self, param) -> Any:
        annotation = param.annotation("RequestBody") or {}
        try:
            media = content_type_media(self.request.getContentType(), bool(self.request.body))
            if media is not None and not json_readable(media):
                raise BindFailure(f"Content type '{media}' not supported")
        except InvalidMediaType as error:
            raise BindFailure(str(error)) from error
        from fastbee.web.jackson_reader import read_value

        value = read_value(self.json_text, param.java_type) if self.json_text else None
        if value is None and self._required(annotation):
            raise BindFailure(
                self.signatures.get(
                    self.endpoint.key, f"Required request body is missing: {self.endpoint.java_method}"
                )
            )
        self._validate(param, value)
        return value

    def _validate(self, param, value: Any) -> None:
        """The @Validated or @Valid marker on a bean argument: Hibernate Validator's constraints
        before the handler runs, in the request's language."""
        if param.annotation("Validated") is None and param.annotation("Valid") is None:
            return
        from fastbee.web.validation import validate

        locale = context.require().locale if context.current() is not None else "en-US"
        validate(value, language=locale.split("-", 1)[0])

    def file(self, param) -> Any:
        """MultipartResolutionDelegate.resolveMultipartArgument, as RequestParamMethodArgumentResolver
        resolves a file argument: it is looked up among the files of a multipart request only, never
        among the parameters; none is null, for a collection too (the handler's for loop dereferences)."""
        declared = param.annotation("RequestParam")
        annotation = declared or {}
        name = self._name(param, annotation)
        parts = self.request.getParts(name)
        if parts:
            return parts if param.java_type != "MultipartFile" else parts[0]
        if declared is not None and annotation.get("required", "true") == "true":
            if not (self.request.getContentType() or "").lower().startswith("multipart/"):
                raise BindFailure(
                    "Current request is not a multipart request"
                )  # not even a multipart request
            raise BindFailure(f"Required request part '{name}' is not present")
        return None  # a parameter Spring resolves by default (no @RequestParam) is optional: required = false


def is_multipart(java_type: str) -> bool:
    """MultipartResolutionDelegate.isMultipartArgument: a MultipartFile, or a list, a set or an array of them."""
    base, _ = _split(java_type)
    if base == "MultipartFile":
        return True
    if base in COLLECTIONS or base.endswith("[]"):
        return _element_type(java_type).rsplit(".", 1)[-1] == "MultipartFile"
    return False


def _java_text(message: str | None) -> str:
    """The message of a NumberFormatException: null prints as the word, the rest as e.getMessage() gives it."""
    return "null" if message is None else message


def _property_path(path: str) -> list[tuple[str, bool]]:
    """``dept.deptName`` -> ``[("dept", False), ("deptName", False)]``; ``list[0].c`` and ``params[k]`` have indexed steps."""
    steps: list[tuple[str, bool]] = []
    for dot, bracket in re.findall(r"\.([^.\[\]]+)|\[([^\]]*)\]", "." + path):
        steps.append((dot, False) if dot else (bracket, True))
    return steps


def _grow(java_type: str | None) -> Any:
    """A new instance to descend into: a bean, a list or a map; None for anything else."""
    base, _ = _split(java_type or "")
    if not base:
        return None
    if base in COLLECTIONS or base.endswith("[]"):
        return []
    if base in ("Map", "HashMap", "LinkedHashMap", "TreeMap"):
        return {}
    try:
        klass = type_of(base)
    except KeyError:
        return None
    return klass() if issubclass(klass, JavaBean) else None


def _argument(java_type: str | None, index: int) -> str:
    """The type argument of a generic type: ``Map<String, Object>`` and index 1 -> ``Object``; unknown -> ``Object``."""
    _, inner = _split(java_type or "")
    return inner[index] if len(inner) > index else "Object"


def _element_type(java_type: str | None) -> str:
    """The element type of a list or array: ``List<SysRole>`` -> ``SysRole``; unknown -> ``Object``."""
    base, inner = _split(java_type or "")
    return base[:-2] if base.endswith("[]") else _argument(java_type, 0)


def json_readable(media: str | None) -> bool:
    """AbstractJackson2HttpMessageConverter.canRead: application/json or application/*+json."""
    if media is None:
        return False
    kind, _, sub = media.partition(";")[0].lower().partition("/")
    return kind in ("application", "*") and (sub in ("*", "json") or sub.endswith("+json"))
