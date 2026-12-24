"""Capture the Java generator's answers on the oracle (8091) as fixtures for tests/test_gen_templates.py.

The fixtures carry what the ported templates have to reproduce: for each scenario the table as
``GET /tool/gen/{id}`` returns it (``info`` with ``rows``, plus ``sub_info`` for a sub table) and
the rendered preview of the Java backend.  ``vue``, ``js``, ``sql`` and ``xml`` templates are
verbatim copies of the Java module's, so their rendering has to be byte-equal to the fixture.

    .venv/bin/python tools/gen_fixtures.py            # capture, writes tests/fixtures/gen/*.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pymysql

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests/fixtures/gen"
sys.path.insert(0, str(ROOT / "tools"))

import conformance as harness  # noqa: E402

ORACLE = "http://localhost:8091"
TABLES = ["sys_user", "iot_things_model", "iot_category", "iot_device"]
HTML_TYPES = [
    "input",
    "textarea",
    "select",
    "radio",
    "checkbox",
    "datetime",
    "imageUpload",
    "fileUpload",
    "editor",
]
DICTS = [None, "sys_user_sex", "sys_normal_disable", None, "sys_oper_type"]
QUERIES = ["EQ", "LIKE", "BETWEEN", "NE", "GT"]


def scalar_fields(info: dict) -> dict:
    keys = (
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
        "treeCode",
        "treeName",
        "treeParentCode",
        "parentMenuId",
    )
    return {key: info.get(key) for key in keys}


def edit_body(info: dict, rows: list, **overrides) -> dict:
    """What the edit page sends: its forms' model, ``columns`` being the rows, and ``params``."""
    body = {**scalar_fields(info), **overrides}
    body["columns"] = rows
    body["params"] = {
        "treeCode": body.get("treeCode"),
        "treeName": body.get("treeName"),
        "treeParentCode": body.get("treeParentCode"),
        "parentMenuId": body.get("parentMenuId"),
    }
    for key in ("treeCode", "treeName", "treeParentCode", "parentMenuId"):
        body.pop(key, None)
    return body


def vary(rows: list) -> list:
    """Spread every html type, a few dictionaries and query modes over the columns, and turn
    some list/query/insert/edit flags off, so the templates' branches are all exercised."""
    out = []
    for index, row in enumerate(rows):
        column = dict(row)
        column["htmlType"] = HTML_TYPES[index % len(HTML_TYPES)]
        column["dictType"] = DICTS[index % len(DICTS)] or ""
        column["queryType"] = QUERIES[index % len(QUERIES)]
        column["isList"] = "0" if index % 5 == 3 else "1"
        column["isQuery"] = "0" if index % 4 == 2 else "1"
        column["isInsert"] = "0" if index % 7 == 5 else "1"
        column["isEdit"] = "0" if index % 6 == 4 else "1"
        column["isRequired"] = "0" if index % 3 == 1 else "1"
        out.append(column)
    return out


def db_rows(database: str, sql: str, args: tuple) -> list:
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql, args)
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


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(
        base_url=ORACLE, timeout=60, trust_env=False, headers={"Origin": "http://localhost:1024"}
    )
    token = harness.login(client, 0, 6380)
    headers = {"Authorization": f"Bearer {token}"}

    def call(method: str, path: str, extra: dict | None = None, **kwargs):
        response = client.request(method, path, headers={**headers, **(extra or {})}, **kwargs)
        return response.json()

    def gen_rows(table_id: int) -> dict:
        return {
            "gen_table": db_rows(
                "fastbee_oracle", "SELECT * FROM gen_table WHERE table_id = %s", (table_id,)
            ),
            "gen_table_column": db_rows(
                "fastbee_oracle",
                "SELECT * FROM gen_table_column WHERE table_id = %s ORDER BY sort",
                (table_id,),
            ),
        }

    existing = call("GET", "/tool/gen/list?pageNum=1&pageSize=100")
    if existing["rows"]:
        call("DELETE", "/tool/gen/" + ",".join(str(row["tableId"]) for row in existing["rows"]))
    print(call("POST", "/tool/gen/importTable?dataName=master&tables=" + ",".join(TABLES))["msg"])
    ids = {
        row["tableName"]: row["tableId"]
        for row in call("GET", "/tool/gen/list?pageNum=1&pageSize=100")["rows"]
    }
    print(ids)

    def scenario(name: str, table_name: str, edits: dict | None = None, sub_name: str | None = None) -> None:
        table_id = ids[table_name]
        info = call("GET", f"/tool/gen/{table_id}")["data"]
        if edits is not None:
            body = edits
            body.setdefault("tableId", table_id)
            answer = call(
                "PUT",
                "/tool/gen",
                {"Content-Type": "application/json"},
                content=json.dumps(body, ensure_ascii=False).encode(),
            )
            print(name, "edit:", answer)
            info = call("GET", f"/tool/gen/{table_id}")["data"]
        fixture = {
            "table_id": table_id,
            "get_info": info,
            "preview": call("GET", f"/tool/gen/preview/{table_id}"),
            **gen_rows(table_id),
        }
        if sub_name:
            sub_id = ids[sub_name]
            fixture["sub_id"] = sub_id
            fixture["sub_info"] = call("GET", f"/tool/gen/{sub_id}")["data"]
            fixture["sub_gen_rows"] = gen_rows(sub_id)
        (OUT / f"{name}.json").write_text(
            json.dumps(jsonable(fixture), ensure_ascii=False, indent=1), encoding="utf-8"
        )
        code = fixture["preview"]["code"]
        templates = fixture["preview"].get("data") or {}
        print(f"{name}: preview code {code}, {len(templates)} templates", list(templates))

    # 1. an imported table as it comes: every flag on, html types from the column names
    scenario("crud_default", "iot_device")

    # 2. every html type, dictionary and query mode spread over the columns, flags mixed
    varied = vary(call("GET", f"/tool/gen/{ids['sys_user']}")["data"]["rows"])
    scenario(
        "crud_varied",
        "sys_user",
        edit_body(call("GET", f"/tool/gen/{ids['sys_user']}")["data"]["info"], varied),
    )

    # 3. the same on a table with text/decimal columns
    rows = call("GET", f"/tool/gen/{ids['iot_things_model']}")["data"]
    scenario("crud_things_model", "iot_things_model", edit_body(rows["info"], rows["rows"]))

    # 4. tree
    rows = call("GET", f"/tool/gen/{ids['iot_category']}")["data"]
    tree_rows = vary(rows["rows"])
    scenario(
        "tree",
        "iot_category",
        edit_body(
            rows["info"],
            tree_rows,
            tplCategory="tree",
            treeCode="category_id",
            treeName="category_name",
            treeParentCode="parent_id",
            parentMenuId="3",
        ),
    )

    # 5. master and detail: iot_category (main) with iot_device (detail)
    rows = call("GET", f"/tool/gen/{ids['iot_category']}")["data"]
    scenario(
        "sub",
        "iot_category",
        edit_body(
            rows["info"],
            rows["rows"],
            tplCategory="sub",
            subTableName="iot_device",
            subTableFkName="product_id",
            treeCode=None,
            treeName=None,
            treeParentCode=None,
            parentMenuId="3",
        ),
        sub_name="iot_device",
    )

    # 6. the detail side rendered on its own
    scenario("sub_detail", "iot_device")

    left = call("GET", "/tool/gen/list?pageNum=1&pageSize=100")
    if left["rows"]:
        call("DELETE", "/tool/gen/" + ",".join(str(row["tableId"]) for row in left["rows"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
