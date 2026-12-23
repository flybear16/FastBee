"""The cache monitor's reading of Redis: the INFO reply becomes Properties through Spring Data
Redis's own converter (tests/oracle/InfoPropertiesOracle.java runs LettuceConverters.stringToProps()
on the same text), key for key, in the Hashtable's order and in the HashSet's order."""

from __future__ import annotations

import base64
import uuid

import pytest
import redis

from fastbee.app.common.core.redis.string_redis_template import StringRedisTemplate, string_to_props
from fastbee.web.errors import JavaError
from fastbee.web.jackson import hashtable_order
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

# an INFO reply as this machine's server gives it, without the volatile values
REPLY = """# Server
redis_version:7.0.15
redis_git_sha1:00000000
redis_git_dirty:0
redis_build_id:59ae58b90e2f517f
redis_mode:standalone
os:Linux 6.17.0-20-generic x86_64
arch_bits:64
multiplexing_api:epoll
atomicvar_api:atomic-builtins
process_id:2754853
run_id:7b3e8b0e
tcp_port:6380
server_time_usec:1797764000000000
uptime_in_seconds:123456
uptime_in_days:1
hz:10
configured_hz:10
lru_clock:12345678
executable:/usr/bin/redis-server
config_file:
io_threads_active:0
listener0:name=tcp,bind=,port=6380

# Keyspace
db0:keys=12,expires=0,avg_ttl=0
db1:keys=3,expires=2,avg_ttl=86184618,subexpiry=0"""

COMMANDSTATS = """# Commandstats
cmdstat_get:calls=22605,usec=123456,usec_per_call=5.46,rejected_calls=0,failed_calls=0
cmdstat_client|setinfo:calls=6108,usec=6543,usec_per_call=1.07,rejected_calls=0,failed_calls=0
cmdstat_info:calls=17,usec=900,usec_per_call=52.94,rejected_calls=0,failed_calls=0"""

# one line per rule of java.util.Properties.load, the odd ones included
LINES = [
    "a=b",
    "a:b",
    "a b",
    "a",
    "  a = b  ",
    "a=b=c",
    "a:b:c",
    ":v",
    "=v",
    "a=",
    "a==b",
    "a=:b",
    "a=b c",
    "a\\:b=c",
    "a\\=b=c",
    "x\\ty=1",
    "\\u0041=1",
    "a=\\u12",
    "a=b\\",
    "a\\ b=c",
    " a#b=c",
    "a!=b",
    "a b:c",
    "#c",
    "  ! c",
    "   ",
    "\t",
    "key\tvalue",
    "a\\u00e9=b",
    "k=\\n",
    "a\\",
    "trailing=v   ",
    "=a=b",
    "a\\=b",
    "a\\ b",
    "\\=x",
    "a==",
    "a=b=",
    "\\u0041\\u0042=\\u0043",
    "a\\zb=c",
    "a=b\\z",
    "a\\u0000=b",
    "  spaced  key  =  spaced  value  ",
    "a\\u004",
    "a\\uzzzz=b",
    "a=\\u00zz",
    "a\\ \\ =b",
    "a:b c=d",
    "redis_version:7.0.15",
    "listener0:name=tcp,bind=,port=6380",
    "db0:keys=12,expires=0",
    "used_memory_dataset_perc:95.26%",
    "os:Darwin 19.6.0 x86_64",
    "path:C:\\Program Files\\Redis",
    "x\\ry=z",  # a carriage escape inside the value
    "a=\\u12",  # a malformed escape loses the whole reply
    "a=b\\",
    "good=1\\nbad=\\uzz",
    "a=b\\\n  c",  # continuation: the next line's leading whitespace goes
    "a=b\\\r\n\tc",
    "a\\\n=b",
    "# comment\\\nstill=comment",
    "  \\  a=1",
    "a=1\\\n#not-a-comment=2",
    "a\\\\=b",  # an escaped backslash, then the separator
    "a=b\\\\",
    "a\\\\\\=b",
    "a\tb = c ",
    "a=1\rb=2\r\nc=3",
    "\ufeffa=1",
]


def oracle_orders(blocks: list[str]) -> list[list[str]]:
    """For each block: its keys in keySet() order, a "-", then the stringPropertyNames() order; a
    reply the converter refuses is one "!" line.  An empty reply has no line to send."""
    orders: list[list[str]] = []
    sent = [block for block in blocks if block]
    lines = [encoded(block) for block in sent]
    out = iter(jdk_oracle.run("InfoPropertiesOracle", "\n".join(lines) + "\n").splitlines())
    for block in blocks:
        if not block:
            orders.append(["-"])
            continue
        first = next(out)
        if first.startswith("!"):
            orders.append([first])
            continue
        count = int(first)
        keys = [decoded(next(out)) for _ in range(count)]
        assert next(out) == str(count)
        orders.append([*keys, "-", *[decoded(next(out)) for _ in range(count)]])
    return orders


def encoded(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def decoded(line: str) -> str:
    return base64.b64decode(line).decode()


def port_order(block: str) -> list[str]:
    try:
        props = string_to_props(block)
    except JavaError as error:  # the whole reply is lost when one line cannot be decoded
        return [f"!{error.java_class}: {error.message}"]
    return [*hashtable_order(list(props)), "-", *props.stringPropertyNames()]


def port_values(block: str) -> dict[str, str]:
    return dict(string_to_props(block))


def test_a_reply_s_lines_become_properties_in_the_java_order():
    assert oracle_orders([REPLY, COMMANDSTATS]) == [port_order(REPLY), port_order(COMMANDSTATS)]


def test_every_rule_of_properties_load_on_a_line():
    blocks = LINES + [
        REPLY.replace("\n", "\r\n"),
        "a=1\r\nb=2\rb=3",
        "",
    ]  # the line ends BufferedReader knows
    for block, expected in zip(blocks, oracle_orders(blocks)):
        assert port_order(block) == expected, repr(block)


def test_what_a_line_decodes_to():
    assert string_to_props("listener0:name=tcp,bind=,port=6380\nconfig_file:\na b:c\\=d") == {
        "listener0": "name=tcp,bind=,port=6380",
        "config_file": "",
        "a": "b:c=d",
    }
    assert string_to_props("a=b\\") == {"a": "b"}  # a backslash at the end of the reply joins nothing
    assert string_to_props("") == {} and string_to_props(None) == {}
    with pytest.raises(JavaError) as refused:  # Converters.toProperties wraps the failed load
        string_to_props("good=1\nbad=\\uzz")
    assert refused.value.java_class == "org.springframework.data.redis.RedisSystemException"
    assert refused.value.message == (
        "Cannot read Redis info; nested exception is java.lang.IllegalArgumentException: Malformed \\uxxxx encoding."
    )


def harness_client() -> redis.Redis | None:
    try:
        client = redis.Redis(host="localhost", port=6380, db=1, socket_connect_timeout=2)
        client.execute_command("PING")
        return client
    except redis.RedisError:
        return None


@pytest.fixture(scope="module")
def client():
    session = harness_client()
    if session is None:
        pytest.skip("the harness Redis on port 6380 is not running")
    return session


def raw(client: redis.Redis, *command: str):
    """The connection's own reply, decoded."""
    connection = client.connection_pool.get_connection()
    try:
        connection.send_command(*command)
        reply = connection.read_response()
        return reply.decode() if isinstance(reply, bytes) else reply
    finally:
        client.connection_pool.release(connection)


def test_the_live_info_replies_read_the_same(client):
    template = StringRedisTemplate(client)
    sections = [
        None,
        "commandstats",
        "everything",
        "memory",
        "keyspace",
        "cpu",
        "clients",
        "stats",
        "replication",
    ]
    texts = [raw(client, *(["INFO", section] if section else ["INFO"])) for section in sections]
    for section, text, expected in zip(sections, texts, oracle_orders(texts)):
        assert port_order(text) == expected, f"INFO {section}"
        assert list(template.info(section)) == list(string_to_props(text))  # another INFO: keys only
    assert template.dbSize() == int(raw(client, "DBSIZE"))


def test_the_template_reads_and_deletes_plain_strings(client):
    template = StringRedisTemplate(client)
    name = f"test_cache_monitor:{uuid.uuid4().hex}"
    try:
        client.set(name.encode(), "a plain string 1".encode(), ex=60)
        client.set(f"{name}:2".encode(), b"x")
        assert set(template.keys(name + "*")) == {name, f"{name}:2"}
        assert template.opsForValue().get(name) == "a plain string 1"
        assert template.opsForValue().get(name + ":missing") is None
        assert template.delete([]) == 0  # nothing sent, DefaultValueOperations.delete answers 0
        assert template.delete([name, f"{name}:2"]) == 2
        assert template.delete(name) == 0
    finally:
        client.delete(name.encode(), f"{name}:2".encode())
