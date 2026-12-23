"""Values stored in Redis must be what fastjson2 2.0.53 writes, byte for byte, and must read back.

The oracle is a tiny Java program run with the local JDK 8, the jars FastBee bundles and the
compiled fastbee-common classes, so it stores and reads the real LoginUser.
"""

import datetime as dt
import struct
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from fastbee import fastjson
from fastbee.app.common.core.domain.model.login_user import LoginUser
from fastbee.web.errors import JavaError
from fastbee.web.jackson import (
    Field,
    HashMap,
    HashSet,
    JavaBean,
    JavaEnum,
    LinkedHashMap,
    LinkedHashSet,
    TreeMap,
    TreeSet,
)
from fastbee.web.jdtoa import java_double

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
COMMON = ROOT.parent / "springboot/fastbee-common/target/classes"
SESSION = Path(__file__).parent / "fixtures/session/login_tokens_value.json"

pytestmark = pytest.mark.skipif(
    not LIB.exists() or not (JDK / "java").exists(),
    reason="the bundled jars (extracted from the built jar) or JDK 8 are missing",
)


@pytest.fixture(scope="session")
def compiled():
    assert (COMMON / "com/fastbee/common/core/domain/model/LoginUser.class").exists(), (
        "build the Java backend first"
    )
    target = ORACLE / "Fastjson2Oracle.class"
    classpath = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar"))) + ":" + str(COMMON)
    if not target.exists() or target.stat().st_mtime < (ORACLE / "Fastjson2Oracle.java").stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-nowarn",
                "-cp",
                classpath,
                "-d",
                str(ORACLE),
                str(ORACLE / "Fastjson2Oracle.java"),
            ],
            check=True,
        )
    return classpath + ":" + str(ORACLE)


def java(compiled, mode: str, *args: str) -> list[str]:
    run = subprocess.run(
        [str(JDK / "java"), "-Duser.timezone=Asia/Shanghai", "-cp", compiled, "Fastjson2Oracle", mode, *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.rstrip("\n").split("\n")


EPOCH = dt.datetime(1970, 1, 1, 8)  # new Date(0) in Asia/Shanghai
STAMPED = dt.datetime(2023, 11, 15, 6, 13, 20, 123000)  # new Date(1700000000123L), the JVM's wall clock
ESCAPES = 'a"b\\c\nd\te/f<g>\x01中\x7f'


class Sex(JavaEnum):
    MALE = "MALE"
    FEMALE = "FEMALE"


Sex.MALE, Sex.FEMALE = Sex("MALE"), Sex("FEMALE")


class Person(JavaBean):
    """The oracle's Person class, field for field. fastjson2 sorts the keys, so the order here is Java's."""

    __java_name__ = "Fastjson2Oracle$Person"
    __fastjson_hidden__ = ("password2",)

    __fields__ = (
        Field("userId", "Long"),
        Field("big", "long", 0),
        Field("age", "int", 0),
        Field("height", "Integer"),
        Field("s", "Short"),
        Field("b", "Byte"),
        Field("weight", "Double"),
        Field("d", "double", 0.0),
        Field("f", "Float"),
        Field("ff", "float", 0.0),
        Field("amount", "BigDecimal"),
        Field("huge", "BigInteger"),
        Field("createTime", "Date"),
        Field("localTime", "LocalDateTime"),
        Field("name", "String"),
        Field("alive", "boolean", False),
        Field("deleted", "Boolean"),
        Field("sex", "Sex"),
        Field("tags", "List<String>"),
        Field("children", "List<Person>"),
        Field("perms", "Set<String>"),
        Field("params", "Map<String,Object>"),
        Field("anything", "Object"),
        Field("array", "String[]"),
        Field("longs", "long[]"),
        Field("collection", "Collection<String>"),
        Field("linked", "LinkedHashMap<String,String>"),
        Field("sorted", "TreeMap<String,Integer>"),
        Field("objects", "Object[]"),
        Field("number", "Number"),
        Field("password", "String", derived=True),
        Field("password2", "String", derived=True),
        Field("VIP", "boolean", derived=True),
        Field("answer", "Integer", derived=True),
    )

    @property
    def password(self):
        return "from getter"

    @property
    def password2(self):
        return "hidden"

    @property
    def VIP(self):
        return True

    @property
    def answer(self):
        return None


def full_person() -> Person:
    params = HashMap({"k": 1})
    return Person(
        userId=fastjson.Long(103),
        big=1,
        age=30,
        height=180,
        s=5,
        b=7,
        weight=65.5,
        d=0.1 + 0.2,
        f=1.5,
        ff=100.0,
        amount=Decimal("12.50"),
        huge=fastjson.BigInteger(123456789012345678901234567890),
        createTime=EPOCH,
        localTime=dt.datetime(2026, 12, 20, 3, 46, 8),
        name=ESCAPES,
        alive=True,
        deleted=False,
        sex=Sex.FEMALE,
        tags=["x", None, "y"],
        children=[],
        perms=HashSet(["a", "b"]),
        params=params,
        anything=params,
        array=["p", "q"],
        longs=[1, 5000000000],
        collection=["c"],
        linked=LinkedHashMap({"a": "1"}),
        sorted=TreeMap({"z": 1}),
        objects=[1, "s", None],
        number=fastjson.Long(3),
    )


def values():
    return [
        fastjson.Long(103),
        103,
        fastjson.Long(5000000000),
        fastjson.Long(-5),
        fastjson.Double(1.5),
        fastjson.Float(1.5),
        fastjson.Float(100),
        fastjson.Double(0.1 + 0.2),
        Decimal("12.50"),
        Decimal("1E+3"),
        fastjson.BigInteger(123456789012345678901234567890),
        EPOCH,
        "plain",
        ESCAPES,
        True,
        Sex.MALE,
        None,
        7,
        fastjson.Short(3),
        fastjson.Byte(4),
        [fastjson.Long(1), "a"],
        [1],
        HashSet(["a", "b"]),
        LinkedHashSet(["b", "a"]),
        TreeSet(["b", "a"]),
        HashMap({"z": 1, "a": 2}),
        LinkedHashMap({"z": 1, "a": 2}),
        TreeMap({"z": 1, "a": 2}),
        HashSet(),
        [],
        ["p", "q"],
        [1, 5000000000],
        [1],
        [fastjson.Long(1)],
        full_person(),
        Person(),
    ]


def test_values_are_written_as_fastjson2_writes_them(compiled):
    expected = java(compiled, "values")
    assert [fastjson.dumps(value).replace("\n", "\\n").replace("\r", "\\r") for value in values()] == expected


def test_values_read_back_and_write_again(compiled, tmp_path):
    """What the jar writes, read by the port and written again, is what the jar itself makes of
    the same text: a Set comes back as a HashSet in its hash order, and a BigDecimal stored as
    1E+3 comes back the Double the untyped reader makes of an exponent."""
    fastjson._KNOWN_TYPES["Fastjson2Oracle$Person"] = Person
    try:
        stored = java(compiled, "values")
        (tmp_path / "values.txt").write_text("\n".join(stored) + "\n", encoding="utf-8")
        for line in java(compiled, "values-roundtrip", str(tmp_path / "values.txt")):
            text, again = line.split("\t", 1)
            if again.startswith("EXCEPTION"):
                with pytest.raises(JavaError) as raised:
                    fastjson.dumps(fastjson.loads(text))
                assert again.endswith(":" + str(raised.value.message).replace("\n", "\\n")), text
                continue
            assert fastjson.dumps(fastjson.loads(text)) == again, text
    finally:
        del fastjson._KNOWN_TYPES["Fastjson2Oracle$Person"]


def test_the_stored_session_is_unchanged_after_read_and_write(compiled):
    assert (
        java(compiled, "roundtrip", str(SESSION), "com.fastbee.common.core.domain.model.LoginUser")[0]
        == "IDENTICAL"
    )  # Java's own round trip
    stored = SESSION.read_text(encoding="utf-8")
    for expected in (LoginUser, None):
        user = fastjson.loads(stored, expected)
        assert fastjson.dumps(user) == stored
    user = fastjson.loads(stored, LoginUser)
    assert (
        user.userId,
        user.username,
        user.user.dept.deptName,
        user.user.roles[0].roleKey,
        list(user.permissions),
    ) == (1, "admin", "研发部门", "admin", ["*:*:*"])
    assert type(user.user.params) is HashMap and user.user.loginDate == dt.datetime(2026, 12, 20, 3, 46, 28)


def test_refreshed_session_keeps_java_layout():
    user = fastjson.loads(SESSION.read_text(encoding="utf-8"), LoginUser)
    user.loginTime += 60000
    user.expireTime += 60000
    user.needChangePwd = True
    text = fastjson.dumps(user)
    assert (
        '"expireTime":1797796097787,"ipaddr"' in text
        and '"loginTime":1797709697787,"needChangePwd":true,"neverExpire"' in text
    )
    assert text.endswith('},"userId":1L,"username":"admin"}')


def test_plain_scalars():
    assert (
        fastjson.dumps("2") == '"2"' and fastjson.dumps(5) == "5" and fastjson.dumps(fastjson.Long(5)) == "5L"
    )
    assert fastjson.loads('"2"', str) == "2" and fastjson.loads("5", int) == 5 and fastjson.loads("5L") == 5
    with pytest.raises(ValueError):
        fastjson.loads('{"@type":"java.util.Collections$EmptyMap"}')


# ---------------------------------------------------------------- @JsonInclude


class Shapes(JavaBean):
    """The oracle's Shapes: every shape an empty value can take."""

    __java_name__ = "Fastjson2Oracle$Shapes"
    __fields__ = (
        Field("empty", "String", ""),
        Field("space", "String", " "),
        Field("text", "String", "x"),
        Field("none", "String"),
        Field("emptyObject", "Object", ""),
        Field("sequence", "CharSequence", ""),
        Field("builder", "StringBuilder", ""),
        Field("list", "List<String>", list),
        Field("listFull", "List<String>", ["", "a"]),
        Field("map", "Map<String,Object>", HashMap),
        Field("mapFull", "Map<String,Object>", ["k", ""]),
        Field("set", "Set<String>", HashSet),
        Field("collection", "Collection<String>", list),
        Field("array", "String[]", list),
        Field("objects", "Object[]", list),
        Field("arrayFull", "String[]", ["", "a"]),
        Field("zero", "int", 0),
        Field("boxed", "Integer", 0),
        Field("flag", "boolean", False),
        Field("boxedFlag", "Boolean", False),
        Field("big", "long", 0),
        Field("real", "double", 0.0),
        Field("date", "Date"),
        Field("noneSex", "Sex"),
        Field("child", "Person"),
        Field("noneChild", "Person"),
    )


def _shapes() -> dict:
    return {
        "empty": "",
        "space": " ",
        "text": "x",
        "none": None,
        "emptyObject": "",
        "sequence": "",
        "builder": "",
        "list": [],
        "listFull": ["", "a"],
        "map": HashMap(),
        "mapFull": HashMap({"k": ""}),
        "set": HashSet(),
        "collection": [],
        "array": [],
        "objects": [],
        "arrayFull": ["", "a"],
        "zero": 0,
        "boxed": 0,
        "flag": False,
        "boxedFlag": False,
        "big": 0,
        "real": 0.0,
        "date": None,
        "noneSex": None,
        "child": Person(),
        "noneChild": None,
    }


class Plain(Shapes):
    __java_name__ = "Fastjson2Oracle$Plain"


class ChildOfEmpty(Shapes):
    __java_name__ = "Fastjson2Oracle$ChildOfEmpty"
    __fields__ = (Field("own", "String", ""),)


class ClassEmpty(Shapes):
    __java_name__ = "Fastjson2Oracle$ClassEmpty"
    __json_include__ = "non_empty"


class ExtendsClassEmpty(ClassEmpty):
    __java_name__ = "Fastjson2Oracle$ExtendsClassEmpty"
    __fields__ = (Field("own", "String", ""),)


class ClassNull(Shapes):
    __java_name__ = "Fastjson2Oracle$ClassNull"
    __json_include__ = "non_null"


class ClassAbsent(Shapes):
    __java_name__ = "Fastjson2Oracle$ClassAbsent"
    __json_include__ = "non_absent"


class FieldEmpty(Shapes):
    __java_name__ = "Fastjson2Oracle$FieldEmpty"
    __fields__ = (
        Field("params", "Map<String,Object>", HashMap, include="non_empty"),
        Field("children", "List<String>", list, include="non_empty"),
        Field("tagged", "String", "", include="non_empty"),
    )


class FieldEmptyBase(JavaBean):
    __java_name__ = "Fastjson2Oracle$ExtendsFieldEmpty"
    __fields__ = (Field("params", "Map<String,Object>", HashMap, include="non_empty"),)


class ExtendsFieldEmpty(FieldEmptyBase):
    __java_name__ = "Fastjson2Oracle$ExtendsFieldEmpty"
    __fields__ = (Field("empty", "String", ""), Field("list", "List<String>", list))


class FieldNull(Shapes):
    __java_name__ = "Fastjson2Oracle$FieldNull"
    __fields__ = (
        Field("params", "Map<String,Object>", HashMap, include="non_null"),
        Field("tagged", "String", "", include="non_null"),
    )


class FieldAbsent(Shapes):
    __java_name__ = "Fastjson2Oracle$FieldAbsent"
    __fields__ = (
        Field("params", "Map<String,Object>", HashMap, include="non_absent"),
        Field("tagged", "String", "", include="non_absent"),
    )


def test_json_include_leaves_out_what_fastjson2_leaves_out(compiled):
    """The same classes as the oracle's, each with the same values: what a bean stores with
    @JsonInclude(NON_EMPTY) on a field (BaseEntity), on the class (RouterVo), or on a superclass."""
    beans = [
        Plain(**_shapes()),
        ChildOfEmpty(**_shapes(), own=""),
        ClassEmpty(**_shapes()),
        ExtendsClassEmpty(**_shapes(), own=""),
        ClassNull(**_shapes()),
        ClassAbsent(**_shapes()),
        FieldEmpty(**_shapes(), params=HashMap(), children=[], tagged=""),
        ExtendsFieldEmpty(empty="", list=[]),
        FieldNull(**_shapes(), params=HashMap(), tagged=""),
        FieldAbsent(**_shapes(), params=HashMap(), tagged=""),
    ]
    assert [fastjson.dumps(bean) for bean in beans] == java(compiled, "include")[:10]


def test_with_the_log_aspects_filter_nothing_empty_is_left_out(compiled):
    """The log aspect always passes a PropertyPreFilter. With one, a @JsonInclude(NON_EMPTY) on a
    field leaves nothing out and a Map loses its class name; on the class, String, Collection, Set,
    Map and Iterable empties still stay out, a List's does not."""
    beans = [
        Plain(**_shapes()),
        ChildOfEmpty(**_shapes(), own=""),
        ClassEmpty(**_shapes()),
        ExtendsClassEmpty(**_shapes(), own=""),
        ClassNull(**_shapes()),
        ClassAbsent(**_shapes()),
        FieldEmpty(**_shapes(), params=HashMap(), children=[], tagged=""),
        ExtendsFieldEmpty(empty="", list=[]),
        FieldNull(**_shapes(), params=HashMap(), tagged=""),
        FieldAbsent(**_shapes(), params=HashMap(), tagged=""),
    ]
    assert [fastjson.dumps(bean, filtered=True, class_names=False) for bean in beans] == java(
        compiled, "include-filter"
    )[:10]
    assert (
        fastjson.dumps(ClassEmptyTypes(**_types()), filtered=True, class_names=True)
        == java(compiled, "include-filter")[10]
    )
    assert (
        fastjson.dumps(FieldEmptyTypes(**_types()), filtered=True, class_names=True)
        == java(compiled, "include-filter")[11]
    )


class Coerce(JavaBean):
    """The oracle's Coerce: one field of each scalar kind."""

    __java_name__ = "Fastjson2Oracle$Coerce"
    __fields__ = (
        Field("i", "Integer", None, "i"),
        Field("n", "int", 0, "n"),
        Field("l", "Long", None, "l"),
        Field("d", "Double", None, "d"),
        Field("f", "Float", None, "f"),
        Field("sh", "Short", None, "sh"),
        Field("b", "Byte", None, "b"),
        Field("bd", "BigDecimal", None, "bd"),
        Field("b2", "Boolean", None, "b2"),
        Field("flag", "boolean", False, "flag"),
        Field("s", "String", None, "s"),
    )


def test_a_json_value_read_into_a_scalar_field(compiled):
    """What a JSON value makes of each scalar bean field, one field at a time: a string of digits
    read as the number, a real truncated, a boolean as 1 and 0, and the reader's refusals.  The
    jar's refusals that carry the reader's offset are compared by their class only."""
    fastjson._KNOWN_TYPES["Coerce"] = Coerce
    checked = refused = 0
    for line in java(compiled, "coerce"):
        field, value, expected = line.split("\t", 2)  # the text itself may hold a tab
        text = '{"' + field + '":' + value + "}"
        try:
            mine = fastjson.dumps(fastjson.loads(text, Coerce))
        except (
            JavaError
        ) as error:  # the reader's own JSONException, or the NumberFormatException it lets through
            assert expected.startswith("EXCEPTION "), (
                field,
                value,
                expected,
            )  # the jar's wording, or its cause's
            refused += 1
            if "offset" not in expected and "NumberFormatException" not in expected:
                # the oracle writes a line break inside a message as \n
                said = expected.split(": ", 1)[1].replace("\\n", "\n").replace("\\r", "\r")
                assert said == error.message, (field, value, expected, error.message)
            continue
        assert not expected.startswith("EXCEPTION"), (field, value, expected, mine)
        assert mine == expected, (field, value, mine, expected)
        checked += 1
    del fastjson._KNOWN_TYPES["Coerce"]
    assert checked > 1000 and refused > 30, (checked, refused)


class Real(JavaBean):
    """The oracle's Real: a double and a float field."""

    __java_name__ = "Fastjson2Oracle$Real"
    __fields__ = (
        Field("d", "Double", None, "d"),
        Field("f", "Float", None, "f"),
    )


def test_reals_are_written_as_short_as_fastjson2_writes_them(compiled):
    """fastjson2 writes a double or a float as the shortest decimal that reads back as the
    value, where Jackson's own Double.toString now and then has a digit more (the back end
    stores these texts, and Jackson answers with the others); and with a second digit when the
    shortest has but one (4.9E-324, not 5.0E-324)."""
    fastjson._KNOWN_TYPES["Real"] = Real
    checked = 0
    for line in java(compiled, "reals"):
        kind, bits, expected = line.split("\t")
        value = struct.unpack(
            "<d" if kind == "d" else "<f", struct.pack("<q" if kind == "d" else "<i", int(bits))
        )[0]
        bean = Real()
        if kind == "d":
            bean.d = value
        else:
            bean.f = value
        assert fastjson.dumps(bean, class_names=False) == '{"' + kind + '":' + expected + "}", (
            kind,
            bits,
            expected,
        )
        checked += 1
    del fastjson._KNOWN_TYPES["Real"]
    assert checked > 8000, checked


def test_the_session_of_a_user_with_an_empty_avatar_has_no_avatar():
    """What the Java backend stores for the seeded admin: the avatar is "" in the table, and the
    session has no avatar at all."""
    user = fastjson.loads(SESSION.read_text(encoding="utf-8"), LoginUser)
    user.user.avatar = ""
    assert fastjson.dumps(user) == SESSION.read_text(encoding="utf-8")


class Types(JavaBean):
    """The oracle's Types: the declared types an empty value can have, next to a NON_EMPTY field."""

    __java_name__ = "Fastjson2Oracle$Types"
    __fields__ = (
        Field("params", "Map<String,Object>", HashMap, include="non_empty"),
        Field("list", "List<String>", list),
        Field("arrayList", "ArrayList<String>", list),
        Field("linkedList", "LinkedList<String>", list),
        Field("collection", "Collection<String>", list),
        Field("set", "Set<String>", HashSet),
        Field("hashSet", "HashSet<String>", HashSet),
        Field("sortedSet", "SortedSet<String>", HashSet),
        Field("iterable", "Iterable<String>", list),
        Field("queue", "Queue<String>", list),
        Field("map", "Map<String,Object>", HashMap),
        Field("hashMap", "HashMap<String,Object>", HashMap),
        Field("treeMap", "TreeMap<String,Object>", TreeMap),
        Field("linkedMap", "LinkedHashMap<String,Object>", LinkedHashMap),
        Field("rawList", "List<?>", list),
        Field("rawMap", "Map<?,?>", HashMap),
        Field("rawCollection", "Collection<?>", list),
        Field("rawSet", "Set<?>", HashSet),
        Field("strings", "String[]", list),
        Field("objects", "Object[]", list),
        Field("longs", "long[]", list),
        Field("string", "String", ""),
        Field("sequence", "CharSequence", ""),
        Field("object", "Object", ""),
        Field("integer", "Integer", 0),
        Field("bool", "Boolean", False),
        Field("bean", "Person"),
        Field("builder", "StringBuilder", ""),
        Field("noneBean", "Person"),
        Field("stack", "Stack<String>", list),
        Field("vector", "Vector<String>", list),
        Field("deque", "Deque<String>", list),
        Field("navigableSet", "NavigableSet<String>", HashSet),
        Field("abstractList", "AbstractList<String>", list),
        Field("boundedList", "List<? extends String>", list),
        Field("sortedMap", "SortedMap<String,Object>", TreeMap),
        Field("abstractMap", "AbstractMap<String,Object>", HashMap),
        Field("buffer", "StringBuffer", ""),
        Field("iterableSet", "Iterable<String>", HashSet),
        Field("nullObject", "Object"),
        Field("rawIterable", "Iterable", list),
    )


def _types() -> dict:
    values = {
        field.name: field.default() if callable(field.default) else field.default
        for field in Types.__fields__
    }
    values.update(bean=Person())
    return values


class ClassEmptyTypes(Types):
    __java_name__ = "Fastjson2Oracle$ClassEmptyTypes"
    __json_include__ = "non_empty"


class FieldEmptyTypes(Types):
    __java_name__ = "Fastjson2Oracle$FieldEmptyTypes"


def test_json_include_by_declared_type(compiled):
    """Which empty declared types each kind of @JsonInclude(NON_EMPTY) leaves out."""
    assert [fastjson.dumps(ClassEmptyTypes(**_types())), fastjson.dumps(FieldEmptyTypes(**_types()))] == java(
        compiled, "include"
    )[10:]


def test_the_log_aspect_texts_match_java(compiled):
    """JSON.toJSONString without features, with and without a PropertyPreExcludeFilter."""
    full = full_person()
    excludes = ("password", "name", "tags", "createTime")
    nested = HashMap({"password": "secret", "user": full, "name": "n"})
    values = [
        full,
        HashMap({"msg": "操作成功", "code": 200, "data": full}),
        HashMap({"password": "x", "userName": "admin", "pageNum": "1"}),
        nested,
        [fastjson.Long(1), fastjson.Long(2)],
        fastjson.Long(103),
        [1, "s", None],
        EPOCH,
        [fastjson.Long(1), "a"],
        ESCAPES,
        full.params,
        HashMap({"password": "p"}),
    ]
    stamped = full_person()
    stamped.createTime = STAMPED
    # a Date with a fraction of a second is written with its millis, one without is not
    values += [
        EPOCH + dt.timedelta(milliseconds=1234),
        EPOCH + dt.timedelta(seconds=60),
        STAMPED,
        STAMPED.replace(minute=15, second=39, microsecond=999000),  # new Date(1700000139999L)
        stamped,
        HashMap({"createTime": STAMPED}),
        [EPOCH + dt.timedelta(milliseconds=1234), EPOCH + dt.timedelta(seconds=60)],
    ]
    mine = [
        text
        for value in values
        for text in (
            fastjson.dumps(value, class_names=False),
            fastjson.dumps(value, excludes, class_names=False),
        )
    ]
    assert mine == java(compiled, "log")


QUOTE = chr(34)
# a JSON string holding quoted x, then a text the array reader and one the object reader stop
# inside: where the jar reports them is offset bookkeeping of its own, not compared
MALFORMED_TEXTS = (
    QUOTE + chr(92) + QUOTE + "x" + chr(92) + 2 * QUOTE,
    QUOTE + "[1" + QUOTE,
    QUOTE + "{" + QUOTE,
)


def test_an_untyped_tree_holds_what_the_jar_makes_and_writes_the_same(compiled):
    """JSON.parseObject(text) without a type: an int, a long, a BigDecimal without an exponent,
    a Double with one; written again plain and with class names, as the jar writes the tree."""
    rows = java(compiled, "tree")
    assert len(rows) >= 12
    objects = 0
    for row in rows:
        if "too large exp value" in row:  # the one text the reader refuses outright
            text = row.split("\t")[0]
            with pytest.raises(JavaError) as raised:
                fastjson.loads(text)
            assert raised.value.java_class == "com.alibaba.fastjson2.JSONException"
            assert "too large exp value" in str(raised.value)
            continue
        if row.count("\t") != 2:
            continue  # a bare number, string or array at the root: parseObject takes objects only
        text, plain, named = row.split("\t")
        tree = fastjson.loads(text)
        assert fastjson.dumps(tree, class_names=False) == plain, text
        assert fastjson.dumps(tree) == named, text
        objects += 1
    assert objects >= 8


def test_the_object_getters_read_a_member_as_the_jar_does(compiled):
    """JSONObject.getString, getInteger, getLong, getDouble, getBigDecimal, getBoolean,
    getJSONArray and getJSONObject over members of every kind an untyped parse makes."""
    getters = [
        ("getString", fastjson.get_string),
        ("getInteger", fastjson.get_integer),
        ("getLong", fastjson.get_long),
        ("getDouble", fastjson.get_double),
        ("getBigDecimal", fastjson.get_big_decimal),
        ("getBoolean", fastjson.get_boolean),
        ("getJSONArray", fastjson.get_json_array),
        ("getJSONObject", fastjson.get_json_object),
    ]
    rows = java(compiled, "getters")
    assert len(rows) > 100
    compared = 0
    for row in rows:
        value, expected = row.split("\t", 1)
        value = value.replace("\\n", "\n")
        if value in MALFORMED_TEXTS:
            continue  # where the jar's reader stopped inside a malformed text is not modelled
        obj = fastjson.loads('{"v":' + value + "}")
        cells = []
        for name, getter in getters:
            try:
                got = getter(obj, "v")
            except JavaError as error:
                assert error.message is not None or error.java_class.endswith("NumberFormatException")
                cells.append(
                    f"{name}[!{error.java_class}:{error.message if error.message is not None else 'null'}]"
                )
                continue
            if got is None:
                cells.append(f"{name}[null]")
            elif isinstance(got, bool):
                cells.append(f"{name}[java.lang.Boolean={'true' if got else 'false'}]")
            elif isinstance(got, int):
                assert name in ("getInteger", "getLong"), (value, name, got)
                cells.append(f"{name}[java.lang.{'Integer' if name == 'getInteger' else 'Long'}={got}]")
            elif isinstance(got, float):
                assert name == "getDouble", (value, name, got)
                cells.append(f"{name}[java.lang.Double={java_double(got)}]")
            elif isinstance(got, Decimal):
                cells.append(f"{name}[java.math.BigDecimal={got}]")
            elif isinstance(got, str):
                cells.append(f"{name}[java.lang.String={got}]")
            elif isinstance(got, list):
                cells.append(
                    f"{name}[com.alibaba.fastjson2.JSONArray={fastjson.dumps(got, class_names=False)}]"
                )
            else:
                cells.append(
                    f"{name}[com.alibaba.fastjson2.JSONObject={fastjson.dumps(got, class_names=False)}]"
                )
        mine = " ".join(cells).replace("\n", "\\n")
        assert mine == expected.rstrip().replace("\n", "\\n"), value
        compared += 1
    assert compared > 100
