#!/usr/bin/env python3
"""The code generator's journey on both backends: import -> list -> getInfo -> edit -> synchDb ->
preview -> columnList -> download -> genCode -> batchGenCode -> the gen_table rows -> delete.

The four conformance layers cannot reach this path: the write layer's default case sends
``POST /tool/gen/importTable`` without its query (nothing is imported), and the read layers ask
for table 1, which a restored database never has.  So this runs the whole journey on the oracle
and on the candidate, each from a restored seed, and compares every response (status, headers,
body with its key order), the zips, the files ``genCode`` writes and the rows of ``gen_table``
and ``gen_table_column``.

What differs by design is mapped before anything is compared:
  - the Java backend writes Java sources (``main/java/...``, ``main/resources/mapper/...``), the
    port writes Python modules and XML (``fastbee/app/...``, ``mapper_xml/...``): a file is
    compared by name without the layout, the underscores and the extension; a vue/js/sql/xml
    file's content is compared byte for byte (after the date and the snowflake ids are masked)
    and a Python file is compiled;
  - the table times of ``/tool/gen/db/list`` are information_schema's own and volatile.

Usage (from the fastapi/ project dir, with both backends running):
    uv run python tools/gen_journey.py                 # restores fastbee_oracle and fastbee_candidate
    uv run python tools/gen_journey.py --no-restore    # the databases are already at the seed

The exit status is 1 when anything differs.  Both sides' responses and files are kept under
.run/gen-journey/.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import httpx
import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / ".run/gen-journey"
TABLES = ["iot_device", "iot_category", "sys_user", "sys_role"]
EDITED = ("iot_device", "iot_category", "sys_user")
# base URL, index of the harness Redis, MySQL database
SIDES = {
    "oracle": ("http://localhost:8091", 0, "fastbee_oracle"),
    "candidate": ("http://localhost:8090", 1, "fastbee_candidate"),
}
VERBATIM = (
    "vm/xml/mapper.xml.vm",
    "vm/js/api.js.vm",
    "vm/vue/index.vue.vm",
    "vm/vue/index-tree.vue.vm",
    "vm/sql/sql.vm",
)
HOP = {"date", "server", "connection", "transfer-encoding", "content-length", "keep-alive", "x-powered-by"}
SNOWFLAKE = re.compile(r"(?<![\d.A-Za-z_])\d{18,19}(?![\d.])")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
SCALARS = (
    "tableId",
    "dataName",
    "tableName",
    "tableComment",
    "subTableName",
    "subTableFkName",
    "className",
    "tplCategory",
    "packageName",
    "moduleName",
    "businessName",
    "functionName",
    "functionAuthor",
    "genType",
    "genPath",
    "remark",
)


# ---------------------------------------------------------------- one side


def db_rows(database: str, sql: str) -> list:
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql)
            return cursor.fetchall()
    finally:
        connection.close()


def jsonable(value):
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [jsonable(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ")
    return value


def edit_body(info: dict, rows: list, gen_path: str, params: dict, **overrides) -> dict:
    """What the edit page sends: its form, ``columns`` being the rows, and ``params``."""
    body = {key: info.get(key) for key in SCALARS}
    body.update(overrides)
    body["genPath"] = gen_path
    body["columns"] = rows
    body["params"] = params
    return body


def dump(database: str) -> dict:
    return jsonable(
        {
            "gen_table": db_rows(database, "SELECT * FROM gen_table ORDER BY table_id"),
            "gen_table_column": db_rows(database, "SELECT * FROM gen_table_column ORDER BY table_id, sort"),
        }
    )


def run(side: str, base: str, database: str, redis_db: int, gen_path: Path, folder: Path) -> dict:
    """The journey on one backend.  Every response lands in the record, every byte of a zip on disk."""
    shutil.rmtree(gen_path, ignore_errors=True)
    gen_path.mkdir(parents=True)
    folder.mkdir(parents=True)
    record: dict = {"steps": []}
    client = httpx.Client(
        base_url=base, timeout=60, trust_env=False, headers={"Origin": "http://localhost:1024"}
    )
    token = harness.login(client, redis_db, harness.HARNESS_REDIS[1])
    headers = {"Authorization": f"Bearer {token}"}

    def call(name: str, method: str, path: str, body=None, raw: bool = False) -> dict:
        extra = {"Content-Type": "application/json"} if body is not None else {}
        content = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        response = client.request(method, path, headers={**headers, **extra}, content=content)
        if raw:
            (folder / f"{name}.bin").write_bytes(response.content)
            entry = {
                "status": response.status_code,
                "headers": dict(response.headers),
                "bytes": len(response.content),
            }
            if response.content[:2] == b"PK":
                with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                    entry["zip"] = [info.filename for info in archive.infolist()]
                    archive.extractall(folder / name)
        else:
            try:
                entry = {"status": response.status_code, "json": response.json()}
            except ValueError:
                entry = {"status": response.status_code, "text": response.text}
        record["steps"].append({"name": name, "method": method, "path": path, **entry})
        return entry

    call("dbList", "GET", "/tool/gen/db/list?pageNum=1&pageSize=20&tableName=iot_")
    call("import", "POST", "/tool/gen/importTable?dataName=master&tables=" + ",".join(TABLES))
    listed = call("list", "GET", "/tool/gen/list?pageNum=1&pageSize=50")
    ids = {row["tableName"]: row["tableId"] for row in listed.get("json", {}).get("rows") or []}
    record["ids"] = ids
    if set(ids) != set(TABLES):
        return record  # the import's own answer, recorded above, is what the comparison reports

    # 1. a table as it was imported
    call("getInfo_device", "GET", f"/tool/gen/{ids['iot_device']}")

    # 2. a tree with a column edited, then synchronized with the database again
    info = call("getInfo_category", "GET", f"/tool/gen/{ids['iot_category']}")["json"]["data"]
    rows = info["rows"]
    rows[1].update(
        htmlType="select",
        dictType="sys_normal_disable",
        isQuery="1",
        isRequired="0",
        columnComment="分类名称（改）",
    )
    rows[0].update(isList="0", isQuery="1", queryType="NE")
    call(
        "edit_category",
        "PUT",
        "/tool/gen",
        edit_body(
            info["info"],
            rows,
            "/",
            {
                "treeCode": "category_id",
                "treeName": "category_name",
                "treeParentCode": "parent_id",
                "parentMenuId": "3",
            },
            tplCategory="tree",
            functionName="产品分类（改）",
            functionAuthor="journey",
            remark="旅程",
        ),
    )
    call("getInfo_category2", "GET", f"/tool/gen/{ids['iot_category']}")
    call("synchDb_category", "GET", "/tool/gen/synchDb/iot_category")
    call("getInfo_category3", "GET", f"/tool/gen/{ids['iot_category']}")

    # 3. master and detail, generated into a path of their own
    info = call("getInfo_user", "GET", f"/tool/gen/{ids['sys_user']}")["json"]["data"]
    call(
        "edit_user",
        "PUT",
        "/tool/gen",
        edit_body(
            info["info"],
            info["rows"],
            str(gen_path),
            {
                "treeCode": None,
                "treeName": None,
                "treeParentCode": None,
                "parentMenuId": "3",
                "subTableName": "sys_role",
                "subTableFkName": "user_name",
            },
            tplCategory="sub",
            subTableName="sys_role",
            subTableFkName="user_name",
            businessName="userx",
        ),
    )
    call("getInfo_user2", "GET", f"/tool/gen/{ids['sys_user']}")

    # 4. an edit that is refused
    call(
        "edit_bad",
        "PUT",
        "/tool/gen",
        edit_body(
            info["info"],
            info["rows"],
            "/",
            {},
            tplCategory="tree",
            treeCode="",
            treeName="n",
            treeParentCode="p",
        ),
    )

    for name in EDITED:
        call(f"preview_{name}", "GET", f"/tool/gen/preview/{ids[name]}")
        call(f"columnList_{name}", "GET", f"/tool/gen/column/{ids[name]}")
        call(f"download_{name}", "GET", f"/tool/gen/download/{name}", raw=True)
    call("genCode_user", "GET", "/tool/gen/genCode/sys_user")
    record["genCode_files"] = {
        str(path.relative_to(gen_path)): path.read_text(encoding="utf-8", errors="replace")
        for path in sorted(gen_path.rglob("*"))
        if path.is_file()
    }
    call("batchGenCode", "GET", "/tool/gen/batchGenCode?tables=iot_category,iot_device", raw=True)
    call("dataSourceNames", "GET", "/tool/gen/dataSourceNames")
    record["db"] = dump(database)
    call("delete", "DELETE", "/tool/gen/" + ",".join(str(ids[name]) for name in TABLES))
    record["db_after_delete"] = dump(database)
    call("list_after", "GET", "/tool/gen/list?pageNum=1&pageSize=50")
    call("genCode_missing", "GET", "/tool/gen/genCode/no_such_table")
    return record


# ---------------------------------------------------------------- the two against each other


def norm(value, gen_path: str):
    """Without what differs between two runs: the date in a template's header, the snowflake
    ids of its menus, the moment a row was written, and the side's own generation path."""
    if isinstance(value, dict):
        return {key: norm(item, gen_path) for key, item in value.items()}
    if isinstance(value, list):
        return [norm(item, gen_path) for item in value]
    if isinstance(value, str):
        if gen_path:
            value = value.replace(gen_path, "<genpath>")
        return DATE.sub("<date>", STAMP.sub("<ts>", SNOWFLAKE.sub("<id>", value)))
    return value


def logical(name: str) -> str:
    """A generated file's name without its side's layout: main/java/com/fastbee/iot/domain/X.java
    and fastbee/app/iot/domain/x.py are both iot/domain/x."""
    name = re.sub(r"^main/java/com/fastbee/|^fastbee/app/", "", name)
    name = re.sub(r"^main/resources/mapper/|^mapper_xml/", "mapper/", name)
    return re.sub(r"\.(java|py|xml)$", "", name).lower().replace("_", "")


# The getter-only properties of a generator column (GenTableColumn).  Jackson orders a bean's
# getter-only properties by the identity hash codes of their return types, which differ from one
# JVM run to the next (tools/conformance_modes.yaml, mode ``runtime``): pk and required trade
# places between runs of the same jar (seen on 2026-12-25).  A column's key order is therefore
# compared for its other keys only; the key set and every value still are.
COLUMN_DERIVED_KEYS = frozenset(
    ("list", "pk", "insert", "edit", "usableColumn", "superColumn", "required", "increment", "query", "capJavaField")
)


def _is_column(value: dict) -> bool:
    return "capJavaField" in value and "columnId" in value


def diff_json(left, right, path="") -> list[str]:
    out = []
    if isinstance(left, dict) and isinstance(right, dict):
        left_order, right_order = list(left), list(right)
        if _is_column(left) and _is_column(right):
            left_order = [key for key in left_order if key not in COLUMN_DERIVED_KEYS]
            right_order = [key for key in right_order if key not in COLUMN_DERIVED_KEYS]
        if left_order != right_order:
            out.append(f"{path}: key order {left_order} != {right_order}")
        for key in left.keys() | right.keys():
            if key not in left or key not in right:
                out.append(f"{path}.{key}: only in {'the oracle' if key in left else 'the candidate'}")
            else:
                out += diff_json(left[key], right[key], f"{path}.{key}")
    elif isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            out.append(f"{path}: length {len(left)} != {len(right)}")
        for index, (x, y) in enumerate(zip(left, right)):
            out += diff_json(x, y, f"{path}[{index}]")
    elif left != right:
        out.append(f"{path}: {str(left)[:300]!r} != {str(right)[:300]!r}")
    return out


def compiles(source: str, name: str) -> list[str]:
    try:
        ast.parse(source, filename=name)
    except SyntaxError as error:
        return [f"{name}: the Python does not compile: {error}"]
    return []


def verbatim_issues(left: str, right: str, name: str) -> list[str]:
    """A vue/js/sql/xml template: the Java module's own file on both sides, so the same bytes."""
    if norm(left, "") != norm(right, ""):
        return [f"{name}: the verbatim template differs ({len(left)} vs {len(right)} chars)"]
    return []


def step_issues(oracle: dict, candidate: dict, gen_paths: dict) -> list[str]:
    issues = []
    if oracle["status"] != candidate["status"]:
        issues.append(f"status {oracle['status']} != {candidate['status']}")
    headers = [
        {k.lower(): v for k, v in step.get("headers", {}).items() if k.lower() not in HOP}
        for step in (oracle, candidate)
    ]
    if headers[0] != headers[1]:
        issues.append(f"headers {headers[0]} != {headers[1]}")
    name = oracle["name"]
    if "json" in oracle or "json" in candidate:
        bodies = [step.get("json") or {} for step in (oracle, candidate)]
        if name == "dbList":  # information_schema's own times: volatile on both sides
            for body in bodies:
                for row in body.get("rows") or []:
                    row["createTime"] = row["updateTime"] = "<information_schema time>"
        if name.startswith("preview_"):
            data = [body.get("data") or {} for body in bodies]
            if list(data[0]) != list(data[1]):
                issues.append(f"preview keys {list(data[0])} != {list(data[1])}")
            for key in data[0].keys() & data[1].keys():
                if key in VERBATIM:
                    issues += verbatim_issues(data[0][key], data[1][key], key)
                elif key.endswith(".java.vm"):
                    issues += compiles(data[1][key], key)
            rest = [{k: v for k, v in body.items() if k != "data"} for body in bodies]
            issues += diff_json(norm(rest[0], gen_paths["oracle"]), norm(rest[1], gen_paths["candidate"]))
        else:
            issues += diff_json(norm(bodies[0], gen_paths["oracle"]), norm(bodies[1], gen_paths["candidate"]))
    if "text" in oracle or "text" in candidate:
        issues += diff_json(oracle.get("text"), candidate.get("text"))
    if "zip" in oracle or "zip" in candidate:
        issues += zip_issues(oracle, candidate)
    return issues


def zip_issues(oracle: dict, candidate: dict) -> list[str]:
    left, right = oracle.get("zip") or [], candidate.get("zip") or []
    if sorted(map(logical, left)) != sorted(map(logical, right)):
        return [f"zip entries {sorted(map(logical, left))} != {sorted(map(logical, right))}"]
    issues = []
    for name in left:
        twin = next((other for other in right if logical(other) == logical(name)), None)
        if twin is None:
            continue
        a = (OUT / "oracle" / oracle["name"] / name).read_bytes()
        b = (OUT / "candidate" / candidate["name"] / twin).read_bytes()
        if name.endswith(".java"):
            issues += compiles(b.decode("utf-8"), twin)
        else:
            issues += verbatim_issues(a.decode("utf-8"), b.decode("utf-8"), name)
    return issues


def files_issues(oracle: dict, candidate: dict) -> list[str]:
    """genCode's files: the same set by logical name, the mapper XML equal, every Python compiled."""
    left = {logical(name): text for name, text in oracle.items()}
    right = {logical(name): text for name, text in candidate.items()}
    if sorted(left) != sorted(right):
        return [f"genCode files {sorted(left)} != {sorted(right)}"]
    issues = []
    for name, text in right.items():
        if name.startswith("mapper/"):
            issues += verbatim_issues(left[name], text, name)
        else:
            issues += compiles(text, name)
    return issues


def report(label: str, issues: list[str], status: str = "") -> int:
    print(f"{'DIFF' if issues else 'ok  '} {label:22s} {status}")
    for issue in issues[:12]:
        print("      ", issue)
    return len(issues)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--no-restore", action="store_true", help="skip restoring both databases and flushing their Redis"
    )
    args = parser.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    records, gen_paths = {}, {}
    for side, (base, redis_db, database) in SIDES.items():
        if not args.no_restore:
            harness.reset_state(database, redis_db, harness.HARNESS_REDIS[1])
        gen_paths[side] = str(OUT / f"{side}-genpath")
        records[side] = run(side, base, database, redis_db, Path(gen_paths[side]), OUT / side)
        (OUT / f"{side}.json").write_text(
            json.dumps(records[side], ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"{side}: {len(records[side]['steps'])} steps")
    names = [[step["name"] for step in records[side]["steps"]] for side in ("oracle", "candidate")]
    if names[0] != names[1]:
        sys.exit(f"the two sides did not run the same steps: {names}")
    problems = 0
    for oracle, candidate in zip(records["oracle"]["steps"], records["candidate"]["steps"]):
        problems += report(oracle["name"], step_issues(oracle, candidate, gen_paths), str(oracle["status"]))
    problems += report(
        "genCode files",
        files_issues(
            records["oracle"].get("genCode_files", {}), records["candidate"].get("genCode_files", {})
        ),
    )

    def both(value):  # a row may carry its own side's generation path
        return norm(norm(value, gen_paths["oracle"]), gen_paths["candidate"])

    for label, key in (("gen_table rows", "db"), ("after the delete", "db_after_delete")):
        issues = diff_json(both(records["oracle"].get(key, "")), both(records["candidate"].get(key, "")))
        problems += report(label, issues, f"{len(issues)} differences")
    print(f"\n{'MATCH' if not problems else 'DIFF'}: {problems} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
