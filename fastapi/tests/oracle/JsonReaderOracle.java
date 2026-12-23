import com.alibaba.fastjson2.JSONObject;
import com.fastbee.base.model.SessionKey;
import com.fastbee.common.core.domain.BaseDO;
import com.fastbee.common.core.domain.PageResult;
import com.fastbee.common.core.domain.entity.SysDept;
import com.fastbee.common.core.domain.entity.SysMenu;
import com.fastbee.common.core.domain.entity.SysRole;
import com.fastbee.common.core.domain.entity.SysUser;
import com.fastbee.generator.domain.GenTable;
import com.fastbee.iot.domain.DeviceLog;
import com.fastbee.iot.domain.SceneScript;
import com.fastbee.iot.model.ThingsModelItem.Datatype;
import com.fastbee.system.domain.vo.MetaVo;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JavaType;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.exc.InvalidDefinitionException;
import org.springframework.core.NestedExceptionUtils;
import org.springframework.http.converter.json.Jackson2ObjectMapperBuilder;
import org.springframework.util.StreamUtils;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.util.Base64;
import java.util.Date;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.TimeZone;

/** One case per stdin line: TARGET SPEC TAB B64BODY.  Prints OK <json> (the value re-serialized by
 *  the same mapper) or EX <the final message the Spring MVC converter gives this failure>.
 *  The ObjectMapper is built the way Boot 2.5.15 builds it (Jackson2ObjectMapperBuilder defaults
 *  plus FastBee's ApplicationConfig timeZone customizer), the body stream is wrapped the way
 *  AbstractJackson2HttpMessageConverter.readJavaType wraps it (StreamUtils.nonClosing on the
 *  UTF-8 body), and the two catch clauses mirror that method's catch clauses. */
public class JsonReaderOracle {
    private static final Map<String, Class<?>> NAMED = new HashMap<>();

    static {
        NAMED.put("String", String.class);
        NAMED.put("Integer", Integer.class);
        NAMED.put("int", int.class);
        NAMED.put("Long", Long.class);
        NAMED.put("long", long.class);
        NAMED.put("Boolean", Boolean.class);
        NAMED.put("boolean", boolean.class);
        NAMED.put("Double", Double.class);
        NAMED.put("double", double.class);
        NAMED.put("Float", Float.class);
        NAMED.put("float", float.class);
        NAMED.put("Short", Short.class);
        NAMED.put("BigDecimal", BigDecimal.class);
        NAMED.put("Object", Object.class);
        NAMED.put("java.util.Date", Date.class);
        NAMED.put("Date", Date.class);
        NAMED.put("java.time.LocalDateTime", LocalDateTime.class);
        NAMED.put("LocalDateTime", LocalDateTime.class);
        NAMED.put("byte[]", byte[].class);
        NAMED.put("JSONObject", JSONObject.class);
        NAMED.put("SessionKey", SessionKey.class);
        NAMED.put("SysUser", SysUser.class);
        NAMED.put("SysDept", SysDept.class);
        NAMED.put("SysRole", SysRole.class);
        NAMED.put("SysMenu", SysMenu.class);
        NAMED.put("PageResult", PageResult.class);
        NAMED.put("SceneScript", SceneScript.class);
        NAMED.put("BaseDO", BaseDO.class);
        NAMED.put("MetaVo", MetaVo.class);
        NAMED.put("GenTable", GenTable.class);
        NAMED.put("DeviceLog", DeviceLog.class);
        NAMED.put("Datatype", Datatype.class);
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        // Boot's bean: builder defaults, ApplicationConfig's timeZone(TimeZone.getDefault()),
        // and StandardJackson2ObjectMapperBuilderCustomizer's WRITE_DATES_AS_TIMESTAMPS=false
        Jackson2ObjectMapperBuilder builder = new Jackson2ObjectMapperBuilder();
        builder.featuresToDisable(com.fasterxml.jackson.databind.SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
        builder.timeZone(TimeZone.getDefault());
        ObjectMapper mapper = builder.build();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            int tab = line.indexOf('\t');
            if (tab < 0) {
                continue;
            }
            String spec = line.substring(0, tab);
            byte[] body = line.substring(tab + 1).equals("-")
                    ? new byte[0]
                    : Base64.getDecoder().decode(line.substring(tab + 1));
            try {
                JavaType type = typeOf(mapper, spec);
                try {
                    Object value = mapper.readValue(StreamUtils.nonClosing(new ByteArrayInputStream(body)), type);
                    out.println("OK " + mapper.writeValueAsString(value));
                } catch (InvalidDefinitionException e) {
                    // AbstractJackson2HttpMessageConverter: "Type definition error: " + type
                    out.println("EX " + NestedExceptionUtils.buildMessage("Type definition error: " + e.getType(), e).replace("\n", "\\n"));
                } catch (JsonProcessingException e) {
                    // AbstractJackson2HttpMessageConverter: "JSON parse error: " + original message
                    out.println("EX " + NestedExceptionUtils.buildMessage("JSON parse error: " + e.getOriginalMessage(), e).replace("\n", "\\n"));
                }
            } catch (Throwable t) {
                out.println("HARNESS " + t);
            }
        }
    }

    /** The target spec grammar the Python reader documents: a simple name, List<X>, Set<X>,
     *  Map<String,X> (the abstract Map, which Jackson fills with a LinkedHashMap), HashMap<K,V>,
     *  LinkedHashMap<K,V> or X[]. */
    private static JavaType typeOf(ObjectMapper mapper, String spec) {
        spec = spec.trim();
        if (spec.startsWith("java.util.List<")) {
            spec = spec.substring("java.util.".length());
        } else if (spec.startsWith("java.util.Set<")) {
            spec = spec.substring("java.util.".length());
        } else if (spec.startsWith("java.util.Map<")) {
            spec = "Map<" + spec.substring("java.util.Map<".length()).replace("java.lang.String", "String").replace(", ", ",");
        } else if (spec.startsWith("java.util.HashMap<")) {
            spec = "HashMap<" + spec.substring("java.util.HashMap<".length()).replace("java.lang.String", "String").replace(", ", ",");
        } else if (spec.startsWith("java.util.LinkedHashMap<")) {
            spec = "LinkedHashMap<" + spec.substring("java.util.LinkedHashMap<".length()).replace("java.lang.String", "String").replace(", ", ",");
        }
        if (spec.endsWith("[]") && !spec.equals("byte[]")) {
            return mapper.getTypeFactory().constructArrayType(typeOf(mapper, spec.substring(0, spec.length() - 2)));
        }
        for (String raw : new String[] {"Map", "HashMap", "LinkedHashMap"}) {
            String prefix = raw + "<";
            if (spec.startsWith(prefix) && spec.endsWith(">")) {
                String[] parts = splitArgs(spec.substring(prefix.length(), spec.length() - 1));
                Class<? extends Map> klass = raw.equals("Map") ? java.util.Map.class : raw.equals("HashMap") ? HashMap.class : LinkedHashMap.class;
                return mapper.getTypeFactory().constructMapType(klass, typeOf(mapper, parts[0]), typeOf(mapper, parts[1]));
            }
        }
        if (spec.startsWith("List<") && spec.endsWith(">")) {
            return mapper.getTypeFactory().constructCollectionType(java.util.List.class, typeOf(mapper, spec.substring(5, spec.length() - 1)));
        }
        if (spec.startsWith("Set<") && spec.endsWith(">")) {
            return mapper.getTypeFactory().constructCollectionType(java.util.Set.class, typeOf(mapper, spec.substring(4, spec.length() - 1)));
        }
        Class<?> klass = NAMED.get(spec);
        if (klass == null && spec.startsWith("com.")) {
            try {
                klass = Class.forName(spec);
            } catch (ClassNotFoundException e) {
                throw new IllegalArgumentException("no class " + spec);
            }
        }
        if (klass == null) {
            throw new IllegalArgumentException("no type " + spec);
        }
        return mapper.getTypeFactory().constructType(klass);
    }

    /** Split "A,B" on the top-level comma only. */
    private static String[] splitArgs(String text) {
        int depth = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (c == '<') {
                depth++;
            } else if (c == '>') {
                depth--;
            } else if (c == ',' && depth == 0) {
                return new String[] {text.substring(0, i), text.substring(i + 1)};
            }
        }
        throw new IllegalArgumentException("no comma in " + text);
    }
}
