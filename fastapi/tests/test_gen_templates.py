"""The generator's templates against the Java backend's own renders (tests/fixtures/gen).

tools/gen_fixtures.py captures, for a few imported tables, what ``GET /tool/gen/{id}`` answers
and what ``GET /tool/gen/preview/{id}`` renders on the Java backend.  The vue, js, sql and xml
templates are the Java module's own files, so the ported Velocity has to render them to the same
bytes; the java keys render Python here, which has to compile, import and line up with the
mapper XML they are generated beside."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

from fastbee.app import aliases
from fastbee.app.generator.domain.gen_table import GenTable
from fastbee.app.generator.domain.gen_table_column import GenTableColumn
from fastbee.app.generator.service.impl.gen_table_service_impl import GenTableServiceImpl
from fastbee.app.generator.util import template_utils
from fastbee.db import engine as db_engine
from fastbee.mybatis import engine, loader

FIXTURES = Path(__file__).parent / "fixtures/gen"
VERBATIM = (
    "vm/xml/mapper.xml.vm",
    "vm/js/api.js.vm",
    "vm/vue/index.vue.vm",
    "vm/vue/index-tree.vue.vm",
    "vm/sql/sql.vm",
)
PYTHON = (
    "vm/java/domain.java.vm",
    "vm/java/mapper.java.vm",
    "vm/java/service.java.vm",
    "vm/java/serviceImpl.java.vm",
    "vm/java/controller.java.vm",
    "vm/java/sub-domain.java.vm",
)
SNOWFLAKE = re.compile(r"(?<![\d.A-Za-z_])\d{18,19}(?![\d.])")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?=[A-Z])(?=[A-Z][a-z])")
# the python modules in the order they import each other
MODULES = (
    "vm/java/domain.java.vm",
    "vm/java/sub-domain.java.vm",
    "vm/java/mapper.java.vm",
    "vm/java/serviceImpl.java.vm",
    "vm/java/service.java.vm",
    "vm/java/controller.java.vm",
)
# no real package: the generated modules go under it for a test, under the names they would have
TEST_PACKAGE = "com.fastbee.zzgen"
GEN = TEST_PACKAGE.rsplit(".", 1)[1]
PROJECT = Path(__file__).resolve().parents[1]


def normalize(text: str) -> str:
    """The render without what differs between two processes: the snowflake menu ids and the date
    in the header."""
    return DATE.sub("<date>", SNOWFLAKE.sub("<id>", text))


def camel(column: str) -> str:
    first, *rest = column.split("_")
    return first + "".join(part.capitalize() for part in rest)


def table_of(rows: dict, package: str | None = None) -> GenTable:
    """A table as selectGenTableById maps it: the row, and the column rows in sort order."""
    table = GenTable()
    for key, value in rows["gen_table"][0].items():
        setattr(table, camel(key), value)
    if package is not None:
        table.packageName = package
    columns = []
    for row in sorted(rows["gen_table_column"], key=lambda item: item["sort"]):
        column = GenTableColumn()
        for key, value in row.items():
            setattr(column, camel(key), value)
        columns.append(column)
    table.columns = columns
    if "sub_gen_rows" in rows:  # what previewCode's setSubTable looks up
        table.subTable = table_of(rows["sub_gen_rows"], package)
    return table


class _Ids:
    """A fixed IdentifierGenerator: six ids a preview."""

    def __init__(self) -> None:
        self.next = 1900000000000000000

    def nextId(self, entity) -> int:  # noqa: N802
        self.next += 1
        return self.next


def render(fixture: dict, package: str | None = None) -> dict:
    main = table_of(fixture, package)
    sub = table_of(fixture["sub_gen_rows"], package) if "sub_gen_rows" in fixture else None

    class Mapper:
        def selectGenTableById(self, tableId):  # noqa: N802
            return main

        def selectGenTableByName(self, tableName):  # noqa: N802
            return sub if sub is not None and sub.tableName == tableName else None

    service = GenTableServiceImpl.__new__(GenTableServiceImpl)
    service.genTableMapper = Mapper()
    service.identifierGenerator = _Ids()
    return service.previewCode(main.tableId)


def fixtures() -> list[str]:
    return sorted(path.stem for path in FIXTURES.glob("*.json"))


@pytest.mark.parametrize("name", fixtures())
def test_verbatim_templates_render_as_the_java_backend_does(name: str) -> None:
    fixture = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    expected = fixture["preview"]["data"]
    rendered = render(fixture)
    assert list(rendered) == list(expected), "the template keys and their order"
    for key in VERBATIM:
        if key in expected:
            assert normalize(rendered[key]) == normalize(expected[key]), key


@pytest.mark.parametrize("name", fixtures())
def test_python_templates_render_code_that_compiles(name: str) -> None:
    fixture = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    rendered = render(fixture)
    for key in PYTHON:
        if key in rendered:
            ast.parse(rendered[key], filename=key)


def module_name(file: str) -> str:
    """fastbee/app/x/domain/y.py is the module fastbee.app.x.domain.y"""
    return "fastbee." + file.removeprefix("fastbee/")[:-3].replace("/", ".")


def import_modules(
    monkeypatch: pytest.MonkeyPatch, rendered: dict, table: GenTable, under: str
) -> dict[str, types.ModuleType]:
    """The rendered modules loaded as Python would load them from the files the generator names:
    each under its dotted name in sys.modules, in the order they import each other.  ``under``
    (``fastbee.app.zzgen.``) is the prefix they must all have, so none stands in for a module of
    the port."""
    modules: dict[str, types.ModuleType] = {}
    for key in MODULES:
        if key not in rendered:
            continue
        file = template_utils.getFileName(key, table)
        dotted = module_name(file)
        assert dotted.startswith(under), dotted
        monkeypatch.delitem(sys.modules, dotted, raising=False)
        module = types.ModuleType(dotted)
        module.__file__ = file
        sys.modules[dotted] = module
        exec(compile(rendered[key], file, "exec"), module.__dict__)
        modules[dotted] = module
    return modules


@pytest.mark.parametrize("name", fixtures())
def test_rendered_modules_import_and_line_up_with_each_other(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    rendered = render(fixture, TEST_PACKAGE)
    modules = import_modules(monkeypatch, rendered, table_of(fixture, TEST_PACKAGE), f"fastbee.app.{GEN}.")
    assert len(modules) == sum(1 for key in MODULES if key in rendered)

    # the mapper names every statement of the XML beside it
    mapper = next(module for dotted, module in modules.items() if ".mapper." in dotted)
    statement_ids = re.findall(
        r'<(?:select|insert|update|delete)\s+id="(\w+)"', rendered["vm/xml/mapper.xml.vm"]
    )
    assert sorted(mapper.RETURNS) == sorted(statement_ids)

    # the service only calls statements the mapper declares, the controller only service methods
    service = next(module for dotted, module in modules.items() if ".service.impl." in dotted)
    impl = next(
        value
        for value in vars(service).values()
        if isinstance(value, type) and value.__module__ == service.__name__
    )
    called = set(re.findall(r"Mapper\.(\w+)\(", rendered["vm/java/serviceImpl.java.vm"]))
    assert called <= set(mapper.RETURNS), called - set(mapper.RETURNS)
    used = set(re.findall(r"Service\.(\w+)\(", rendered["vm/java/controller.java.vm"]))
    assert used <= set(vars(impl)), used - set(vars(impl))


@pytest.fixture(scope="module")
def engine_database():
    """A database for the mapper: a fresh copy of the seed, as tests/test_mybatis.py does."""
    subprocess.run(
        [
            sys.executable,
            str(PROJECT / "tools/dbkit.py"),
            "restore",
            "--target",
            "fastbee_engine_test",
            "--from",
            str(PROJECT / "snapshots/seed.sql.gz"),
        ],
        check=True,
    )
    db_engine.configure(database="fastbee_engine_test")
    yield


def test_a_generated_mapper_answers_through_the_engine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engine_database: None
) -> None:
    """What the generator writes for a table is a slice of the port that works once its files are
    where the zip puts them: the statements of the mapper XML, the RETURNS saying which of them
    return one row, and the domain they map onto."""
    fixture = json.loads((FIXTURES / "crud_default.json").read_text(encoding="utf-8"))
    rendered = render(fixture, TEST_PACKAGE)
    modules = import_modules(monkeypatch, rendered, table_of(fixture, TEST_PACKAGE), f"fastbee.app.{GEN}.")

    domain = modules[f"fastbee.app.{GEN}.domain.device"].Device
    root = tmp_path / "mapper_xml"
    (root / GEN).mkdir(parents=True)
    (root / GEN / "DeviceMapper.xml").write_text(rendered["vm/xml/mapper.xml.vm"], encoding="utf-8")
    monkeypatch.setattr(loader, "MAPPER_ROOT", root)
    monkeypatch.setattr(engine, "_INTERFACE_CACHE", {})
    monkeypatch.setattr(engine, "_type_cache", {})
    aliases.resolve("Device")  # the index of the port's beans; the generated bean takes the entry
    monkeypatch.setitem(aliases._index, "Device", domain)

    loader.reset()  # reads the new root
    try:
        mapper = engine.namespace(f"{TEST_PACKAGE}.mapper.DeviceMapper")
        rows = mapper.selectDeviceList(domain())
        assert isinstance(rows, list) and rows
        row = mapper.selectDeviceByDeviceId(rows[0].deviceId)
        assert isinstance(row, domain)  # one bean, not a list of one
        assert row.deviceId == rows[0].deviceId
    finally:
        loader.reset()  # and the real one again


def test_a_hand_written_mapper_reads_only_its_java_interface() -> None:
    """Every mapper of the port has a Java interface and no module beside it: the lookup of what
    is not there is not an error, and a namespace with neither keeps the defaults."""
    assert engine._generated_returns("com.fastbee.system.mapper.SysUserMapper") == {}
    assert engine._generated_returns("com.fastbee.zzgen.mapper.NopeMapper") == {}
    statement = types.SimpleNamespace(
        namespace="com.fastbee.zzgen.mapper.NopeMapper", id="selectNopeById", element="select"
    )
    assert engine._return_kind(statement) == "list"


def test_the_mp_insert_leaves_no_comma_when_the_last_fields_are_null(engine_database: None) -> None:
    """importGenTable's genTableMapper.insert(table) is MyBatis-Plus's BaseMapper.insert: the
    port has it as a statement of its own, writing the non-null fields and giving the table its
    auto-increment id back.  GenTable's last fields (remark) are usually null, so a hand-written
    column list easily ends in a dangling comma, which MySQL refuses."""
    mapper = engine.namespace("com.fastbee.generator.mapper.GenTableMapper")
    table = GenTable(
        dataName="master",
        tableName="zz_probe",
        tableComment="探针",
        className="ZzProbe",
        packageName="com.fastbee.iot",
    )
    table.createBy = "admin"
    sql = " ".join(mapper.insert.render(table).jdbc_sql.split())
    assert sql == (
        "insert into gen_table ( data_name, table_name, table_comment, class_name, package_name, create_by )"
        " values ( ?, ?, ?, ?, ?, ? )"
    )
    try:
        assert mapper.insert(table) == 1
        assert table.tableId > 0  # useGeneratedKeys="keyProperty=tableId"
        row = mapper.selectGenTableByName("zz_probe")
        assert row.tableId == table.tableId and row.tableComment == "探针"
    finally:
        db_engine.execute("delete from gen_table where table_name = 'zz_probe'", ())
