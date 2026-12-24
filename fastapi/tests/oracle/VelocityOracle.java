import org.apache.velocity.Template;
import org.apache.velocity.VelocityContext;
import org.apache.velocity.app.Velocity;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.PrintStream;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;

/**
 * Renders the template on stdin with Velocity 2.3, the engine behind the Java code generator,
 * over a context shaped like VelocityUtils.prepareContext's. Output: the rendered text, then a
 * line "=== exception" and the stack trace when the merge fails.
 *
 * javac -cp velocity-engine-core-2.3.jar:slf4j-api-1.7.36.jar VelocityOracle.java
 */
public class VelocityOracle {
    /** GenTable: the methods the templates call on $table. */
    public static class Tbl {
        public boolean sub = false;
        public boolean tree = false;
        public boolean crud = true;
        public List<Map<String, Object>> columns = new ArrayList<>();
        public Map<String, Object> pkColumn;
        public Tbl subTable;
        public List<Long> menuIds = new ArrayList<>();
        public String options = "{}";
        public String className = "Demo";
        public List<Long> getMenuIds() { return menuIds; }
        public String getClassName() { return className; }
        public boolean isCrud() { return crud; }
        public List<Map<String, Object>> getColumns() { return columns; }

        public boolean isSuperColumn(String javaField) {
            return "parentId".equals(javaField) || "remark".equals(javaField) || "createBy".equals(javaField);
        }
    }

    public static void main(String[] args) throws Exception {
        InputStream in = System.in;
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] chunk = new byte[8192];
        int n;
        while ((n = in.read(chunk)) > 0) {
            buffer.write(chunk, 0, n);
        }
        String template = new String(buffer.toByteArray(), StandardCharsets.UTF_8);

        File dir = Files.createTempDirectory("velocity-oracle").toFile();
        File file = new File(dir, "probe.vm");
        Files.write(file.toPath(), template.getBytes(StandardCharsets.UTF_8));

        Properties p = new Properties();
        p.setProperty("resource.loader.file.class", "org.apache.velocity.runtime.resource.loader.FileResourceLoader");
        p.setProperty("resource.loader.file.path", dir.getAbsolutePath());
        p.setProperty(Velocity.INPUT_ENCODING, "UTF-8");
        Velocity.init(p);

        Map<String, Object> pk = new LinkedHashMap<>();
        pk.put("columnName", "demo_id");
        pk.put("javaField", "demoId");
        pk.put("javaType", "Long");
        pk.put("columnComment", "主键");
        pk.put("htmlType", "input");
        pk.put("dictType", null);
        pk.put("queryType", "EQ");
        pk.put("pk", true);
        pk.put("list", true);
        pk.put("query", false);
        pk.put("insert", false);
        pk.put("edit", false);
        pk.put("superColumn", false);
        Map<String, Object> name = new LinkedHashMap<>();
        name.put("columnName", "demo_name");
        name.put("javaField", "demoName");
        name.put("javaType", "String");
        name.put("columnComment", "名称（备注）");
        name.put("htmlType", "select");
        name.put("dictType", "sys_yes_no");
        name.put("queryType", "LIKE");
        name.put("pk", false);
        name.put("list", true);
        name.put("query", true);
        name.put("insert", true);
        name.put("edit", true);
        name.put("superColumn", false);
        Map<String, Object> remark = new LinkedHashMap<>();
        remark.put("columnName", "remark");
        remark.put("javaField", "remark");
        remark.put("javaType", "String");
        remark.put("columnComment", null);
        remark.put("htmlType", "textarea");
        remark.put("dictType", "");
        remark.put("queryType", "EQ");
        remark.put("pk", false);
        remark.put("list", false);
        remark.put("query", false);
        remark.put("insert", true);
        remark.put("edit", true);
        remark.put("superColumn", true);
        Tbl table = new Tbl();
        table.columns.add(pk);
        table.columns.add(name);
        table.columns.add(remark);
        table.pkColumn = pk;
        for (long i = 1; i <= 6; i++) {
            table.menuIds.add(1900000000000000000L + i);
        }

        VelocityContext context = new VelocityContext();
        context.put("table", table);
        context.put("columns", table.columns);
        context.put("pkColumn", pk);
        context.put("column", name);
        context.put("dicts", "'sys_yes_no', 'sys_normal_disable'");
        context.put("Author", "kerwincui");
        context.put("author", "kerwincui");
        context.put("datetime", "2026-12-23 22:00:00");
        context.put("functionName", "演示");
        context.put("emptyString", "");
        context.put("number", 3);
        context.put("negNumber", -1);
        context.put("flagTrue", Boolean.TRUE);
        context.put("flagFalse", Boolean.FALSE);
        context.put("emptyList", new ArrayList<Object>());
        context.put("importList", new java.util.HashSet<String>());
        context.put("strings", new String[] {"a", "b"});

        OutputStream out = System.out;
        try {
            Template tpl = Velocity.getTemplate("probe.vm", "UTF-8");
            StringWriter sw = new StringWriter();
            tpl.merge(context, sw);
            out.write(sw.toString().getBytes(StandardCharsets.UTF_8));
        } catch (Throwable t) {
            out.write("\n=== exception\n".getBytes(StandardCharsets.UTF_8));
            t.printStackTrace(new PrintStream(out, true, "UTF-8"));
        }
        out.flush();
    }
}
