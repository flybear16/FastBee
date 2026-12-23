"""Writes the upload fixtures of the write layer under tests/fixtures/upload and the user import
workbook tests/fixtures/excel/user_import.xlsx (openpyxl made, like translate_import.xlsx), and the
files the generic downloads fetch, under the profile directory both backends read.

    uv run python tools/upload_fixtures.py
"""

from __future__ import annotations

import base64
import os
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
UPLOAD = ROOT / "tests" / "fixtures" / "upload"
EXCEL = ROOT / "tests" / "fixtures" / "excel"
# fastbee.profile of each backend, as tools/oracle.sh and tools/candidate.sh start them with their
# own directory, and application.yml's for the tests, which wire the settings as they are: a
# download fetches the same file from each
PROFILES = (
    ROOT / ".run" / "oracle-upload",
    ROOT / ".run" / "candidate-upload",
    Path("/home/east/ws2026/FastBee/uploadPath"),
)
# the name of an exported file as the backends store it: a base name, the moment, the machine
# code and a counter; /common/download answers with the moment of the download before the rest
DOWNLOAD_FIXTURES = ("profile_20260101000000A001.txt", "报告_20260101000000A002.txt", "plain.txt")

# a 1x1 transparent PNG and a 1x1 transparent GIF, as the browsers write them
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
# what /common/download/resource fetches by its /profile/... URL, and what the static handler
# under /profile/** serves: texts of a few media types, an empty file, and a name out of ASCII
RESOURCE_FIXTURES = {
    "upload/fixture/notes.txt": "a file under the profile directory\n",
    "avatar/fixture.png": PNG,
    "upload/fixture/page.js": "// a script under the profile directory\n",
    "upload/fixture/data.json": '{"under":"profile"}\n',
    "upload/fixture/empty.txt": "",
    "upload/fixture/报告.txt": "a file with a name out of ASCII\n",
}
FIXED_MTIME = (
    1700000000  # the files' time, the same on every backend: Last-Modified and the conditional requests
)

HEADER = ["部门编号", "登录名称", "用户名称", "用户邮箱", "手机号码", "用户性别", "帐号状态"]
ROWS = [
    [100, "import-a", "导入甲", "import-a@test.io", "13300000001", "男", "正常"],
    [100, "admin", "管理员改", "164770707@qq.com", "15888888888", "男", "正常"],
    [999, "import-b", "导入乙", None, None, None, "停用"],
]


# the columns of the thing model import templates (POST /iot/model/temp and /iot/template/temp),
# which the import reads back by name; a range of 0/100 is a min and a max, 0:低速 an enum value
POINTS_HEADER = [
    "物模型名称",
    "标识符",
    "模型类别",
    "寄存器地址",
    "计算公式",
    "控制公式",
    "是否图表显示",
    "是否历史存储",
    "是否实时监测",
    "是否分享设备权限",
    "单位",
    "解析类型",
    "数据类型",
    "有效值范围",
    "位定义选项",
    "是否只读",
    "是否是计算参数,默认否",
    "读取寄存器个数",
    "解析类型",
]
POINTS_ROWS = [
    [
        "温度T",
        "temp_t",
        "属性",
        "",
        "",
        "",
        "是",
        "是",
        "是",
        "否",
        "℃",
        "",
        "integer",
        "0/100",
        "",
        "是",
        "否",
        "1",
        "",
    ],
    [
        "开关T",
        "switch_t",
        "功能",
        "",
        "",
        "",
        "否",
        "是",
        "否",
        "否",
        "",
        "",
        "bool",
        "关/开",
        "",
        "否",
        "否",
        "1",
        "",
    ],
    [
        "档位T",
        "gear_t",
        "功能",
        "",
        "",
        "",
        "否",
        "否",
        "否",
        "否",
        "",
        "",
        "enum",
        "0:低速/1:高速",
        "",
        "否",
        "否",
        "1",
        "",
    ],
    [
        "寄存器T",
        "",
        "属性",
        "0020H",
        "",
        "",
        "否",
        "否",
        "否",
        "否",
        "",
        "",
        "integer",
        "0/10",
        "",
        "是",
        "否",
        "1",
        "",
    ],
    [
        "十进制T",
        "",
        "属性",
        "32",
        "",
        "",
        "否",
        "否",
        "否",
        "否",
        "",
        "",
        "integer",
        "0/10",
        "",
        "是",
        "否",
        "1",
        "",
    ],
    [
        "坏范围",
        "bad_range",
        "属性",
        "",
        "",
        "",
        "否",
        "否",
        "否",
        "否",
        "",
        "",
        "integer",
        "abc",
        "",
        "否",
        "否",
        "1",
        "",
    ],
    [
        "重复T",
        "temp_t",
        "属性",
        "",
        "",
        "",
        "否",
        "否",
        "否",
        "否",
        "",
        "",
        "integer",
        "0/1",
        "",
        "否",
        "否",
        "1",
        "",
    ],
]


def workbook(path: Path, rows: list[list], title: str = "用户数据", header: list[str] | None = None) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append(header or HEADER)
    for row in rows:
        sheet.append(row)
    book.save(path)


def main() -> None:
    UPLOAD.mkdir(parents=True, exist_ok=True)
    (UPLOAD / "avatar.png").write_bytes(PNG)
    (UPLOAD / "avatar.gif").write_bytes(GIF)
    (UPLOAD / "note.txt").write_text("not an image\n", "utf-8")
    (UPLOAD / "noext").write_bytes(PNG)  # no extension: the content type decides
    workbook(EXCEL / "user_import.xlsx", ROWS)
    workbook(EXCEL / "user_import_empty.xlsx", [])
    workbook(EXCEL / "things_model_import.xlsx", POINTS_ROWS, "采集点", POINTS_HEADER)
    write_download_fixtures()
    print("fixtures written")


def write_download_fixtures() -> None:
    """The files /common/download and /common/download/resource fetch, under every backend's
    profile directory: written again when missing."""
    for profile in PROFILES:
        if not profile.parent.exists():
            continue  # a profile directory this machine does not have
        download = profile / "download"
        download.mkdir(parents=True, exist_ok=True)
        for name in DOWNLOAD_FIXTURES:
            target = download / name
            if not target.exists():
                target.write_text(f"generic download fixture {name}\n", "utf-8")
        for name, content in RESOURCE_FIXTURES.items():
            target = profile / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
            os.utime(target, (FIXED_MTIME, FIXED_MTIME))


if __name__ == "__main__":
    main()
