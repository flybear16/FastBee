#!/usr/bin/env python3
"""UserAgentUtils 1.21 detection tables, dumped from the jar by reflection.

The alias and exclude tables of the `Browser` and `OperatingSystem` enums are string literals in
the bytecode and are lowercased at class initialization, so they are not transcribed here: the
Java program below (DUMP) loads the classes from the bundled jar and prints both trees as JSON -
name, aliases, excludeList and children in declaration order, read off the private fields with
setAccessible(true). `fastbee/useragent.py` walks those trees exactly like
`Browser.checkUserAgentLowercase` / `OperatingSystem.checkUserAgentLowercase` do. Version
fetchers (SafariUtils, VersionFetcherFromMap, PatternBasedVersionFetcher, SequentialVersionFetcher)
are irrelevant here: FastBee only calls `UserAgent.parseUserAgentString(header)
.getBrowser().getName()` and `.getOperatingSystem().getName()`, which never consult them.

Usage: uv run python tools/gen_useragent_rules.py [--check]
  --check  exit 1 when fastbee/resources/useragent-rules.json differs from what would be written
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / ".run"
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
JAR = Path.home() / ".m2/repository/eu/bitwalker/UserAgentUtils/1.21/UserAgentUtils-1.21.jar"
RULES = ROOT / "fastbee/resources/useragent-rules.json"

DUMP = r'''
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.io.PrintStream;
import java.io.FileOutputStream;
import java.io.FileDescriptor;
import java.util.List;

/** Prints the detection trees of UserAgentUtils' Browser and OperatingSystem enums as JSON.
 *  The fields are read after class initialization, so aliases and excludeList hold exactly the
 *  lowercased values the enum constructors put there via Utils.toLowerCase. */
public class UagentRulesDump {
    private static PrintStream out;

    public static void main(String[] args) throws Exception {
        out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        Class<?> loader = UagentRulesDump.class;
        out.print("{\"browsers\": ");
        tree(Class.forName("eu.bitwalker.useragentutils.Browser", true, loader.getClassLoader()), "topLevelBrowsers");
        out.print(",\n\"operatingSystems\": ");
        tree(Class.forName("eu.bitwalker.useragentutils.OperatingSystem", true, loader.getClassLoader()), "topLevelOperatingSystems");
        out.print("}\n");
    }

    private static void tree(Class<?> type, String rootsField) throws Exception {
        Field roots = type.getDeclaredField(rootsField);
        Field name = type.getDeclaredField("name");
        Field aliases = type.getDeclaredField("aliases");
        Field excludes = type.getDeclaredField("excludeList");
        Field children = type.getDeclaredField("children");
        for (Field f : new Field[] {roots, name, aliases, excludes, children}) f.setAccessible(true);
        StringBuilder json = new StringBuilder("[");
        for (Object root : (List<?>) roots.get(null)) node(json, root, name, aliases, excludes, children);
        out.print(json.append("]").toString());
    }

    private static void node(StringBuilder json, Object n, Field name, Field aliases, Field excludes, Field children) throws Exception {
        if (json.charAt(json.length() - 1) != '[') json.append(",\n");
        json.append("{\"name\": ").append(q((String) name.get(n)));
        json.append(", \"aliases\": ").append(arr((String[]) aliases.get(n)));
        json.append(", \"exclude\": ").append(arr((String[]) excludes.get(n)));
        json.append(", \"children\": [");
        for (Object child : (List<?>) children.get(n)) node(json, child, name, aliases, excludes, children);
        json.append("]}");
    }

    private static String arr(String[] values) {
        if (values == null) return "null";
        StringBuilder json = new StringBuilder("[");
        for (String value : values) {
            if (json.length() > 1) json.append(", ");
            json.append(q(value));
        }
        return json.append("]").toString();
    }

    private static String q(String s) {
        StringBuilder json = new StringBuilder("\"");
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            if (ch == '"' || ch == '\\') json.append('\\').append(ch);
            else if (ch < 0x20) json.append(String.format("\\u%04x", (int) ch));
            else json.append(ch);
        }
        return json.append('"').toString();
    }
}
'''.strip() + "\n"


def dump() -> dict:
    """Compile the dumper into .run/ and run it against the jar; return the parsed JSON."""
    if not JAR.exists():
        sys.exit(f"{JAR} is missing")
    RUN.mkdir(exist_ok=True)
    source = RUN / "UagentRulesDump.java"
    source.write_text(DUMP, encoding="utf-8")
    subprocess.run([str(JDK / "javac"), "-cp", str(JAR), "-d", str(RUN), str(source)], check=True)
    run = subprocess.run([str(JDK / "java"), "-cp", f"{JAR}:{RUN}", "UagentRulesDump"], check=True, capture_output=True)
    return json.loads(run.stdout.decode("utf-8"))


def count(tree: dict) -> int:
    return 1 + sum(count(child) for child in tree["children"])


def main() -> int:
    rules = dump()
    content = json.dumps(rules, ensure_ascii=False, indent=2) + "\n"
    if "--check" in sys.argv[1:]:
        if RULES.read_text(encoding="utf-8") == content:
            return 0
        print(f"{RULES} is out of date; run: uv run python tools/gen_useragent_rules.py", file=sys.stderr)
        return 1
    RULES.write_text(content, encoding="utf-8")
    browsers = sum(count(root) for root in rules["browsers"])
    systems = sum(count(root) for root in rules["operatingSystems"])
    print(f"{RULES}: {browsers} browsers, {systems} operating systems")
    return 0


if __name__ == "__main__":
    sys.exit(main())
