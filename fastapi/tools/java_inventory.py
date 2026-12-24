#!/usr/bin/env python3
"""Extract the HTTP endpoint inventory of the Java backend.

Walks every Java source tree under --root, finds @Controller/@RestController
classes and writes one JSON record per handler method: HTTP method, path,
security and audit annotations, and the parameter binding of the signature.
The output is the work queue for the Python port and the denominator of the
route-parity check.

Usage (from the fastapi/ project dir):
    uv run tools/java_inventory.py --root ../springboot --out docs/inventory
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import tree_sitter_java
from tree_sitter import Language, Parser

MAPPINGS = {"GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping", "RequestMapping"}
CONTROLLERS = {"Controller", "RestController"}
SERVLET_TYPES = {"HttpServletRequest", "HttpServletResponse", "ServletRequest", "ServletResponse", "HttpSession"}
BINDING_ANNOTATIONS = {
    "PathVariable": "path",
    "RequestBody": "body",
    "RequestParam": "query",
    "RequestHeader": "header",
    "CookieValue": "cookie",
    "RequestPart": "part",
    "ModelAttribute": "query",
    "RequestAttribute": "request_attribute",
}
NESTED_MODULES = {"fastbee-plugs", "fastbee-server", "fastbee-gateway", "fastbee-protocol"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", '"': '"', "'": "'", "\\": "\\", "0": "\0"}
_ESC_RE = re.compile(r"\\(u[0-9a-fA-F]{4}|[0-7]{1,3}|.)", re.DOTALL)


def text(node) -> str:
    return node.text.decode("utf-8")


def unescape(body: str) -> str:
    """Decode the body of a Java string literal (source is UTF-8, so no unicode_escape)."""

    def repl(match: re.Match) -> str:
        esc = match.group(1)
        if esc[0] == "u":
            return chr(int(esc[1:], 16))
        if esc[0] in "01234567":
            return chr(int(esc, 8))
        return _ESCAPES.get(esc, esc)

    return _ESC_RE.sub(repl, body)


def value(node, constants: dict[str, str] | None = None):
    kind = node.type
    if kind == "string_literal":
        return unescape(text(node)[1:-1])
    if kind == "element_value_array_initializer":
        return [value(child, constants) for child in node.children if child.type not in ("{", "}", ",")]
    if kind == "annotation":
        return annotation(node, constants)
    if kind == "identifier" and constants and text(node) in constants:
        return constants[text(node)]  # a constant's name: javac inlines its value
    return text(node)


def annotation(node, constants: dict[str, str] | None = None) -> dict:
    out = {"name": text(node.child_by_field_name("name"))}
    args = next((c for c in node.children if c.type == "annotation_argument_list"), None)
    if args is None:
        return out
    named, bare = {}, []
    for child in args.children:
        if child.type == "element_value_pair":
            named[text(child.child_by_field_name("key"))] = value(child.child_by_field_name("value"), constants)
        elif child.type not in ("(", ")", ","):
            bare.append(value(child, constants))
    if named:  # a "name" argument names the request parameter; "name" itself stays the annotation's
        out.update({key: item for key, item in named.items() if key != "name"})
        if "name" in named:
            out["param_name"] = named["name"]
    if bare:
        out["value"] = bare[0] if len(bare) == 1 else bare
    return out


def annotations(decl, constants: dict[str, str] | None = None) -> list[dict]:
    found = []
    for child in decl.children:
        if child.type == "modifiers":
            found += [c for c in child.children if c.type in ("annotation", "marker_annotation")]
        elif child.type in ("annotation", "marker_annotation"):
            found.append(child)
    return [annotation(a, constants) for a in found]


def mapping(ann: dict) -> dict | None:
    name = ann["name"]
    if name not in MAPPINGS:
        return None
    paths = ann.get("value", ann.get("path", []))
    if isinstance(paths, str):
        paths = [paths]
    if name == "RequestMapping":
        methods = ann.get("method", [])
        methods = [m.split(".")[-1] for m in (methods if isinstance(methods, list) else [methods])]
    else:
        methods = [name.removesuffix("Mapping").upper()]
    return {
        "paths": paths,
        "methods": methods,
        "params": ann.get("params"),
        "headers": ann.get("headers"),
        "consumes": ann.get("consumes"),
        "produces": ann.get("produces"),
    }


def join_path(prefix: str, suffix: str) -> str:
    prefix = prefix.rstrip("/")
    if suffix and not suffix.startswith("/"):
        suffix = "/" + suffix
    return (prefix + suffix) or "/"


def parameters(method, constants: dict[str, str] | None = None) -> list[dict]:
    plist = method.child_by_field_name("parameters")
    out = []
    for param in plist.children:
        if param.type not in ("formal_parameter", "spread_parameter"):
            continue
        anns = annotations(param, constants)
        type_text = text(param.child_by_field_name("type"))
        name_node = param.child_by_field_name("name")
        if name_node is None:  # spread parameter: String... names
            declarator = next((c for c in param.children if c.type == "variable_declarator"), None)
            name_node = declarator.child_by_field_name("name") if declarator else None
        if name_node is None:
            name_node = [c for c in param.children if c.type == "identifier"][-1]
        kinds = [BINDING_ANNOTATIONS[a["name"]] for a in anns if a["name"] in BINDING_ANNOTATIONS]
        if type_text in SERVLET_TYPES:
            kind = "servlet"
        elif type_text.startswith("MultipartFile"):
            kind = "file"
        else:
            kind = kinds[0] if kinds else "query"
        out.append(
            {
                "kind": kind,
                "name": text(name_node),
                "java_type": type_text,
                "annotations": anns,
                "line": param.start_point[0] + 1,
            }
        )
    return out


def package_and_types(parser: Parser, path: Path) -> tuple[str, list[str]]:
    """A source file's package and the nested names of the types it declares: Foo, Foo$Bar."""
    out = []

    def walk(node, prefix):
        if node.type in ("class_declaration", "interface_declaration", "enum_declaration"):
            name = prefix + text(node.child_by_field_name("name"))
            out.append(name)
            prefix, node = name + "$", node.child_by_field_name("body")
        for child in node.children if node is not None else ():
            walk(child, prefix)

    package = ""
    for node in parser.parse(path.read_bytes()).root_node.children:
        if node.type == "package_declaration":
            package = next(text(c) for c in node.children if c.type in ("scoped_identifier", "identifier"))
        else:
            walk(node, "")
    return package, out


class Scope:
    """What a controller's file lets javac resolve a simple type name to: its package, its
    single-type imports and its star imports; and the ``static final String`` constants it
    declares, whose names an annotation may stand written for."""

    def __init__(self, path: Path, package: str):
        source = path.read_text(encoding="utf-8")
        self.package = package
        self.imports = {name: f"{prefix}.{name}" for prefix, name in re.findall(r"^import\s+([\w.]+)\.(\w+);\s*$", source, re.M)}
        self.stars = frozenset(re.findall(r"^import\s+([\w.]+)\.\*;\s*$", source, re.M))
        self.constants = {
            name: unescape(literal[1:-1])
            for name, literal in re.findall(r"\bstatic\s+final\s+String\s+(\w+)\s*=\s*(\"(?:[^\"\\]|\\.)*\")\s*;", source)
        }

    def qualify(self, java_type: str, by_simple: dict[str, list[str]]) -> str:
        """The type with every simple name that names more than one class in the source tree
        replaced by the class javac picks here: a single-type import, a type of this package,
        a type of a star package."""
        if not any(len(targets) > 1 for targets in by_simple.values()):
            return java_type  # nothing is ambiguous: keep the source's own spelling

        def replace(match: re.Match) -> str:
            targets = by_simple.get(match.group(0), [])
            if len(targets) < 2:
                return match.group(0)
            imported = [t for t in targets if t.replace("$", ".") == self.imports.get(match.group(0))]
            local = [t for t in targets if "$" not in t and t.rsplit(".", 1)[0] == self.package]
            starred = [t for t in targets if "$" not in t and t.rsplit(".", 1)[0] in self.stars]
            found = imported or local or starred
            if len(found) != 1:
                raise SystemExit(f"{self.package}: cannot resolve type {match.group(0)!r} in {java_type!r}: {targets}")
            return found[0]

        return re.sub(r"\b[A-Za-z_]\w*\b", replace, java_type)


def handler_record(root: Path, path: Path, module: str, fqcn: str, class_mapping: dict, method, scope: Scope, by_simple: dict[str, list[str]]) -> dict | None:
    anns = annotations(method, scope.constants)
    mappings = [m for m in (mapping(a) for a in anns) if m]
    if not mappings:
        return None
    level = mappings[0]
    class_paths = class_mapping["paths"] or [""]
    paths = [join_path(cp, p) for cp in class_paths for p in (level["paths"] or [""])]
    methods = level["methods"] or (class_mapping["methods"] or [])
    params = parameters(method, scope.constants)
    for param in params:  # a simple name shared by classes (ThingsModel) becomes the class this file imports
        param["java_type"] = scope.qualify(param["java_type"], by_simple)
    ret = text(method.child_by_field_name("type"))
    streams = ret == "void" and any(p["java_type"] in ("HttpServletResponse", "ServletResponse") for p in params)
    record = {
        "key": None,  # filled after sorting
        "module": module,
        "java_method": f"{fqcn}#{text(method.child_by_field_name('name'))}",
        "file": str(path.relative_to(root.parent)),
        "line": method.start_point[0] + 1,
        "end_line": method.end_point[0] + 1,
        "paths": paths,
        "http_methods": methods,
        "returns": ret,
        "streams_response": streams,
        "params": params,
        "annotations": anns,
        "class_annotations": class_mapping["annotations"],
        "consumes": level["consumes"],
        "produces": level["produces"],
    }
    record["security"] = security(record)
    return record


def security(record: dict) -> dict:
    """Merge method-level and class-level access rules the way Spring evaluates them."""
    method_names = {a["name"] for a in record["annotations"]}
    class_names = {a["name"] for a in record["class_annotations"]}
    preauthorize = [a["value"] for a in record["annotations"] if a["name"] == "PreAuthorize"]
    preauthorize += [a["value"] for a in record["class_annotations"] if a["name"] == "PreAuthorize"]
    return {
        "permit_all": bool({"Anonymous", "PermitAll"} & (method_names | class_names)),
        "preauthorize": preauthorize,
        "secured": [a["value"] for a in record["annotations"] + record["class_annotations"] if a["name"] == "Secured"],
        "roles_allowed": [a["value"] for a in record["annotations"] + record["class_annotations"] if a["name"] == "RolesAllowed"],
    }


def iter_classes(parser: Parser, path: Path):
    tree = parser.parse(path.read_bytes())
    package = ""
    for node in tree.root_node.children:
        if node.type == "package_declaration":
            package = next(text(c) for c in node.children if c.type in ("scoped_identifier", "identifier"))
        elif node.type in ("class_declaration", "interface_declaration"):
            yield package, node


def source_records(root: Path) -> list[dict]:
    return [
        {"file": str(p.relative_to(root.parent)), "lines": len(p.read_bytes().splitlines())}
        for p in sorted(root.rglob("*.java"))
        if "/target/" not in p.as_posix()
    ]


def module_of(path: Path, root: Path) -> str:
    parts = path.relative_to(root).parts
    return "/".join(parts[:2]) if parts[0] in NESTED_MODULES else parts[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, type=Path, help="Java multi-module root (springboot/)")
    ap.add_argument("--out", required=True, type=Path, help="output directory")
    args = ap.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    parser = Parser(Language(tree_sitter_java.language()))
    sources = [path for path in sorted(root.rglob("*.java")) if "/target/" not in path.as_posix()]
    by_simple: dict[str, list[str]] = {}
    for path in sources:
        package, names = package_and_types(parser, path)
        for name in names:
            by_simple.setdefault(name.split("$")[-1], []).append(f"{package}.{name}" if package else name)

    endpoints, controllers = [], 0
    for path in sources:
        for package, node in iter_classes(parser, path):
            if not any(a["name"] in CONTROLLERS for a in annotations(node)):
                continue
            controllers += 1
            scope = Scope(path, package)
            class_anns = annotations(node, scope.constants)
            class_mapping = next((m for m in (mapping(a) for a in class_anns) if m), None)
            if class_mapping is None:
                class_mapping = {"paths": [""], "methods": [], "consumes": None, "produces": None, "annotations": class_anns}
            else:
                class_mapping = {**class_mapping, "annotations": class_anns}
            fqcn = f"{package}.{text(node.child_by_field_name('name'))}"
            module = module_of(path, root)
            body = node.child_by_field_name("body")
            for member in body.children if body else []:
                if member.type != "method_declaration":
                    continue
                record = handler_record(root, path, module, fqcn, class_mapping, member, scope, by_simple)
                if record:
                    endpoints.append(record)

    endpoints.sort(key=lambda r: (r["paths"][0], ",".join(r["http_methods"]), r["java_method"]))
    for i, record in enumerate(endpoints, 1):
        record["key"] = f"{i:03d} {','.join(record['http_methods']) or 'ANY'} {record['paths'][0]}"

    (out / "endpoints.json").write_text(json.dumps(endpoints, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "sources.json").write_text(json.dumps(source_records(root), ensure_ascii=False) + "\n", encoding="utf-8")

    report = [
        "# Java endpoint inventory",
        "",
        f"Controllers: {controllers}. Handler methods: {len(endpoints)}.",
        "",
        "By module:",
        "",
        *[f"- {m}: {n}" for m, n in sorted(Counter(r["module"] for r in endpoints).items())],
        "",
        "By HTTP method (handler count, ANY = @RequestMapping without method):",
        "",
        *[f"- {m}: {n}" for m, n in sorted(Counter(",".join(r["http_methods"]) or "ANY" for r in endpoints).items())],
        "",
        f"- With @PreAuthorize: {sum(1 for r in endpoints if r['security']['preauthorize'])}",
        f"- Permit-all (@Anonymous/@PermitAll): {sum(1 for r in endpoints if r['security']['permit_all'])}",
        f"- With @Log: {sum(1 for r in endpoints if any(a['name'] == 'Log' for a in r['annotations']))}",
        f"- With @RateLimiter: {sum(1 for r in endpoints if any(a['name'] == 'RateLimiter' for a in r['annotations']))}",
        f"- With @DataScope: {sum(1 for r in endpoints if any(a['name'] == 'DataScope' for a in r['annotations']))}",
        f"- Streams a non-JSON response: {sum(1 for r in endpoints if r['streams_response'])}",
        f"- Multi-path or multi-method handlers: {sum(1 for r in endpoints if len(r['paths']) > 1 or len(r['http_methods']) > 1)}",
        f"- Paths with regex variables or wildcards: {sum(1 for r in endpoints if any((':' in p or '*' in p) for p in r['paths']))}",
        "",
    ]
    (out / "summary.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
