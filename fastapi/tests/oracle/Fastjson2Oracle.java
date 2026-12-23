import com.alibaba.fastjson2.JSON;
import com.alibaba.fastjson2.JSONArray;
import com.alibaba.fastjson2.JSONObject;
import com.alibaba.fastjson2.JSONReader;
import com.alibaba.fastjson2.JSONWriter;
import com.alibaba.fastjson2.annotation.JSONField;
import com.alibaba.fastjson2.filter.PropertyPreFilter;
import com.alibaba.fastjson2.filter.SimplePropertyPreFilter;
import com.fasterxml.jackson.annotation.JsonInclude;

import java.io.BufferedReader;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.io.Reader;
import java.io.Serializable;
import java.lang.reflect.InvocationTargetException;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.time.LocalDateTime;
import java.util.*;
import java.util.concurrent.ConcurrentSkipListMap;

/**
 * fastjson2 2.0.53, the serializer FastJson2JsonRedisSerializer uses.
 *
 * <pre>
 *   values     the typed text of a fixed list of values, one per line
 *   roundtrip FILE   parse a stored LoginUser and print it again, as the Java backend would store it
 *   include         beans with @JsonInclude, one per line: what fastjson2 leaves out (explicit ALWAYS,
 *                   nowhere in the backend, would write the nulls; it is left out)
 * </pre>
 */
public class Fastjson2Oracle {
    /** Every shape an empty value can take, on a bean with no annotation. */
    public static class Shapes {
        public String empty = "";
        public String space = " ";
        public String text = "x";
        public String none;
        public Object emptyObject = "";
        public CharSequence sequence = "";
        public StringBuilder builder = new StringBuilder();
        public List<String> list = new ArrayList<>();
        public List<String> listFull = new ArrayList<>(Arrays.asList("", "a"));
        public Map<String, Object> map = new HashMap<>();
        public Map<String, Object> mapFull = new HashMap<>(Collections.singletonMap("k", ""));
        public Set<String> set = new HashSet<>();
        public Collection<String> collection = new ArrayList<>();
        public String[] array = {};
        public Object[] objects = {};
        public String[] arrayFull = {"", "a"};
        public int zero = 0;
        public Integer boxed = 0;
        public boolean flag = false;
        public Boolean boxedFlag = false;
        public long big = 0L;
        public double real = 0.0;
        public Date date;
        public Sex noneSex;
        public Person child = new Person();
        public Person noneChild;
    }

    public static class Plain extends Shapes {
    }

    public static class ChildOfEmpty extends Shapes {
        public String own = "";
    }

    @JsonInclude(JsonInclude.Include.NON_EMPTY)
    public static class ClassEmpty extends Shapes {
    }

    public static class ExtendsClassEmpty extends ClassEmpty {
        public String own = "";
    }

    @JsonInclude(JsonInclude.Include.NON_NULL)
    public static class ClassNull extends Shapes {
    }

    @JsonInclude(JsonInclude.Include.NON_ABSENT)
    public static class ClassAbsent extends Shapes {
    }

    public static class FieldEmpty extends Shapes {
        @JsonInclude(JsonInclude.Include.NON_EMPTY)
        public Map<String, Object> params = new HashMap<>();
        @JsonInclude(JsonInclude.Include.NON_EMPTY)
        public List<String> children = new ArrayList<>();
        @JsonInclude(JsonInclude.Include.NON_EMPTY)
        public String tagged = "";
    }

    public static class FieldEmptyBase {
        @JsonInclude(JsonInclude.Include.NON_EMPTY)
        public Map<String, Object> params = new HashMap<>();
    }

    public static class ExtendsFieldEmpty extends FieldEmptyBase {
        public String empty = "";
        public List<String> list = new ArrayList<>();
    }

    public static class FieldNull extends Shapes {
        @JsonInclude(JsonInclude.Include.NON_NULL)
        public Map<String, Object> params = new HashMap<>();
        @JsonInclude(JsonInclude.Include.NON_NULL)
        public String tagged = "";
    }

    public static class FieldAbsent extends Shapes {
        @JsonInclude(JsonInclude.Include.NON_ABSENT)
        public Map<String, Object> params = new HashMap<>();
        @JsonInclude(JsonInclude.Include.NON_ABSENT)
        public String tagged = "";
    }

    /** The declared types a collection or a string can have, with a NON_EMPTY field in the bean. */
    public static class Types {
        @JsonInclude(JsonInclude.Include.NON_EMPTY)
        public Map<String, Object> params = new HashMap<>();
        public List<String> list = new ArrayList<>();
        public ArrayList<String> arrayList = new ArrayList<>();
        public LinkedList<String> linkedList = new LinkedList<>();
        public Collection<String> collection = new ArrayList<>();
        public Set<String> set = new HashSet<>();
        public HashSet<String> hashSet = new HashSet<>();
        public SortedSet<String> sortedSet = new TreeSet<>();
        public Iterable<String> iterable = new ArrayList<>();
        public Queue<String> queue = new LinkedList<>();
        public Map<String, Object> map = new HashMap<>();
        public HashMap<String, Object> hashMap = new HashMap<>();
        public TreeMap<String, Object> treeMap = new TreeMap<>();
        public LinkedHashMap<String, Object> linkedMap = new LinkedHashMap<>();
        public List<?> rawList = new ArrayList<>();
        public Map<?, ?> rawMap = new HashMap<>();
        public Collection<?> rawCollection = new ArrayList<>();
        public Set<?> rawSet = new HashSet<>();
        public String[] strings = {};
        public Object[] objects = {};
        public long[] longs = {};
        public String string = "";
        public CharSequence sequence = "";
        public Object object = "";
        public Integer integer = 0;
        public Boolean bool = false;
        public Person bean = new Person();
        public StringBuilder builder = new StringBuilder();
        public Person noneBean;
        public Stack<String> stack = new Stack<>();
        public Vector<String> vector = new Vector<>();
        public Deque<String> deque = new LinkedList<>();
        public NavigableSet<String> navigableSet = new TreeSet<>();
        public AbstractList<String> abstractList = new ArrayList<>();
        public List<? extends String> boundedList = new ArrayList<>();
        public SortedMap<String, Object> sortedMap = new TreeMap<>();
        public AbstractMap<String, Object> abstractMap = new HashMap<>();
        public StringBuffer buffer = new StringBuffer();
        public Iterable<String> iterableSet = new HashSet<>();
        public Object nullObject;
        public Iterable rawIterable = new ArrayList();
    }

    @JsonInclude(JsonInclude.Include.NON_EMPTY)
    public static class ClassEmptyTypes extends Types {
    }

    public static class FieldEmptyTypes extends Types {
    }

    public static class FieldAlways {
        @JsonInclude(JsonInclude.Include.ALWAYS)
        public String none;

        @JsonInclude(JsonInclude.Include.ALWAYS)
        public Map<String, Object> params;
    }

    public static class FieldAlwaysInEmpty extends FieldEmptyBase {
        @JsonInclude(JsonInclude.Include.ALWAYS)
        public String empty = "";
    }
    public enum Sex { MALE, FEMALE }

    public static class Person {
        public Long userId;
        public long big;
        public int age;
        public Integer height;
        public Short s;
        public Byte b;
        public Double weight;
        public double d;
        public Float f;
        public float ff;
        public BigDecimal amount;
        public BigInteger huge;
        public Date createTime;
        public LocalDateTime localTime;
        public String name;
        public boolean alive;
        public Boolean deleted;
        public Sex sex;
        public List<String> tags;
        public List<Person> children;
        public Set<String> perms;
        public Map<String, Object> params;
        public Object anything;
        public String[] array;
        public long[] longs;
        public Collection<String> collection;
        public LinkedHashMap<String, String> linked;
        public TreeMap<String, Integer> sorted;
        public Object[] objects;
        public Number number;
        private String secret = "private field without getter";
        public String getPassword() { return "from getter"; }
        @JSONField(serialize = false) public String getPassword2() { return "hidden"; }
        public boolean isVIP() { return true; }
        public Integer getAnswer() { return null; }
        public static String STATIC = "static";
        public transient String temp = "transient";
    }

    public static class Real {
        public Double d;
        public Float f;
    }

    public static class Coerce {
        public Integer i;
        public int n;
        public Long l;
        public Double d;
        public Float f;
        public Short sh;
        public Byte b;
        public BigDecimal bd;
        public Boolean b2;
        public boolean flag;
        public String s;
    }

    public static class Holder {
        public Map<String, String> hashMap = new HashMap<>();
        public Map<String, String> treeMap = new TreeMap<>();
        public Map<String, String> linkedMap = new LinkedHashMap<>();
        public Map<String, String> concurrentMap = new java.util.concurrent.ConcurrentHashMap<>();
        public Hashtable<String, String> hashtable = new Hashtable<>();
        public Properties properties = new Properties();
        public HashMap<String, String> plainHashMap = new HashMap<>();
        public LinkedHashMap<String, String> plainLinked = new LinkedHashMap<>();
        public Set<String> hashSet = new HashSet<>();
        public LinkedHashSet<String> linkedSet = new LinkedHashSet<>();
        public SortedSet<String> sortedSet = new TreeSet<>();
        public Collection<String> linkedList = new LinkedList<>();
        public List<String> treeList;
        public Date dateField = new Date(0);
        public Object longObject = 5L;
        public Object integerObject = 5;
        public Object doubleObject = 5.5;
        public Number longNumber = 6L;
        public Serializable serializable = 7L;
    }

    /** A Person with every member set, as the values mode prints it. */
    static Person filled() {
            Person full = new Person();
            full.userId = 103L; full.big = 1L; full.age = 30; full.height = 180; full.s = 5; full.b = 7; full.weight = 65.5; full.d = 0.1 + 0.2;
            full.f = 1.5f; full.ff = 100f; full.amount = new BigDecimal("12.50"); full.huge = new BigInteger("123456789012345678901234567890");
            full.createTime = new Date(0); full.localTime = LocalDateTime.of(2026, 12, 20, 3, 46, 8); full.name = "a\"b\\c\nd\te/f<g>\u0001中\u007f";
            full.alive = true; full.deleted = false; full.sex = Sex.FEMALE; full.tags = new ArrayList<>(Arrays.asList("x", null, "y"));
            full.children = new ArrayList<>(); full.perms = new HashSet<>(Arrays.asList("b", "a")); full.params = new HashMap<>(); full.params.put("k", 1);
            full.anything = full.params; full.array = new String[] {"p", "q"}; full.longs = new long[] {1L, 5000000000L}; full.collection = new ArrayList<>(Arrays.asList("c"));
            full.linked = new LinkedHashMap<>(); full.linked.put("a", "1"); full.sorted = new TreeMap<>(); full.sorted.put("z", 1); full.objects = new Object[] {1, "s", null};
            full.number = 3L;
        return full;
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("maps")) {
            PrintStream out = new PrintStream(System.out, true, "UTF-8");
            Holder holder = new Holder();
            holder.hashMap.put("z", "1"); holder.hashMap.put("a", "2"); holder.hashMap.put("m", "3");
            holder.treeMap.put("z", "1"); holder.treeMap.put("a", "2");
            holder.linkedMap.put("z", "1"); holder.linkedMap.put("a", "2");
            holder.concurrentMap.put("z", "1"); holder.concurrentMap.put("a", "2");
            holder.hashtable.put("z", "1"); holder.hashtable.put("a", "2");
            holder.properties.put("z", "1"); holder.properties.put("a", "2");
            holder.plainHashMap.put("z", "1"); holder.plainHashMap.put("a", "2");
            holder.plainLinked.put("z", "1"); holder.plainLinked.put("a", "2");
            holder.hashSet.add("z"); holder.hashSet.add("a"); holder.linkedSet.add("z"); holder.linkedSet.add("a"); holder.sortedSet.add("z"); holder.sortedSet.add("a");
            holder.linkedList.add("z"); holder.linkedList.add("a");
            holder.treeList = new ArrayList<>(Arrays.asList("t"));
            String one = JSON.toJSONString(holder, JSONWriter.Feature.WriteClassName);
            out.println(one);
            for (Map<?, ?> map : Arrays.<Map<?, ?>>asList(new HashMap<>(holder.hashMap), new TreeMap<>(holder.treeMap), new LinkedHashMap<>(holder.linkedMap),
                    new java.util.concurrent.ConcurrentHashMap<>(holder.concurrentMap), new Hashtable<>(holder.hashtable), new Properties())) {
                out.println(JSON.toJSONString(map, JSONWriter.Feature.WriteClassName));
            }
            out.println(JSON.toJSONString(Collections.singleton("s"), JSONWriter.Feature.WriteClassName));
            out.println(JSON.toJSONString(new Date[] {new Date(0)}, JSONWriter.Feature.WriteClassName));
            return;
        }
        PrintStream out = new PrintStream(System.out, true, "UTF-8");
        if (args[0].equals("log")) {
            // what the log aspect writes: toJSONString without features, plain and with a PropertyPreExcludeFilter
            Person full = filled();
            PropertyPreFilter filter = new SimplePropertyPreFilter();  // what com.fastbee.common.filter.PropertyPreExcludeFilter wraps
            ((SimplePropertyPreFilter) filter).getExcludes().addAll(Arrays.asList("password", "name", "tags", "createTime"));
            Map<String, Object> result = new HashMap<>();
            result.put("msg", "操作成功"); result.put("code", 200); result.put("data", full);
            Map<String, String> params = new HashMap<>();
            params.put("password", "x"); params.put("userName", "admin"); params.put("pageNum", "1");
            Map<String, Object> nested = new HashMap<>();
            nested.put("password", "secret"); nested.put("user", full); nested.put("name", "n");
            Person stamped = filled();
            stamped.createTime = new Date(1700000000123L);  // a Date with a fraction of a second
            List<Object> values = new ArrayList<>(Arrays.asList(full, result, params, nested, new Long[] {1L, 2L}, 103L, new Object[] {1, "s", null},
                    new Date(0), Arrays.asList(1L, "a"), "a\"b\\c\nd\te/f<g>\u0001中\u007f", full.anything, Collections.singletonMap("password", "p")));
            // a Date with a fraction of a second is written with its millis, one without is not
            values.addAll(Arrays.asList(new Date(1234L), new Date(60000L), new Date(1700000000123L), new Date(1700000139999L),
                    stamped, Collections.singletonMap("createTime", new Date(1700000000123L)), Arrays.asList(new Date(1234L), new Date(60000L))));
            for (Object value : values) {
                out.println(JSON.toJSONString(value).replace("\n", "\\n").replace("\r", "\\r"));
                out.println(JSON.toJSONString(value, filter).replace("\n", "\\n").replace("\r", "\\r"));
            }
            return;
        }
        if (args[0].equals("include")) {
            for (Object bean : new Object[] {new Plain(), new ChildOfEmpty(), new ClassEmpty(), new ExtendsClassEmpty(), new ClassNull(), new ClassAbsent(),
                    new FieldEmpty(), new ExtendsFieldEmpty(), new FieldNull(), new FieldAbsent(), new ClassEmptyTypes(), new FieldEmptyTypes()}) {
                out.println(JSON.toJSONString(bean, JSONWriter.Feature.WriteClassName));
            }
            return;
        }
        if (args[0].equals("coerce")) {
            // a JSON text read into each kind of bean field, one field at a time: what the field holds
            String[] fields = {"i", "n", "l", "d", "f", "sh", "b", "bd", "b2", "flag", "s"};
            String[] values = {
                    "\"3\"", "\"\"", "\"abc\"", "\"1.5\"", "\" 2 \"", "\"1e2\"",
                    "\"0x1F\"", "\"-7\"", "\"2147483648\"", "\"3L\"", "\"3.0\"", "\"true\"",
                    "\"1\"", "\"0\"", "\"9223372036854775808\"", "\"1.2e300\"", "\"12.5\"", "\"-0\"",
                    "\"  \"", "\"TRUE\"", "\"True\"", "\"yes\"", "\"3,0\"", "\"z\"",
                    "\"A\"", "\"Z9\"", "\"9Z\"", "\"-\"", "\"+\"", "\"+3\"",
                    "\".5\"", "\"1.\"", "\"--1\"", "\"0b1\"", "\"1_000\"", "\"\\t2\"",
                    "\"2 \"", "\"null\"", "\"NaN\"", "\"Infinity\"", "\"-abc\"", "\"a2\"",
                    "\"2a\"", "\"e\"", "\"E5\"", "\"0.5e1\"", "\"12e\"", "\"3e\"",
                    "\"L\"", "\"l\"", "\"f\"", "\"d\"", "\"true1\"", "\"tru\"",
                    "\"t\"", "\"n\"", "\"null \"", "\"x\"", "\"e-\"", "\"5-\"",
                    "\"1e+\"", "\"1e+2\"", "\"1E-2\"", "\"300\"", "\"-130\"", "\"-32769\"",
                    "\"128\"", "\"127\"", "\"1e1\"", "\"07\"", "\"08\"", "\"00\"",
                    "\"1.7976931348623157E308\"", "\"4.9E-324\"", "\"12345678901234567890\"", "\"-9223372036854775809\"", "\"2147483647\"", "\"-2147483649\"",
                    "\"1e2147483648\"", "\"1e2147483647\"", "\"0e99999999999999999999\"", "\"1.9\"", "\"-1.9\"", "\"300.9\"",
                    "\"32767\"", "\"32768\"", "\"-32768\"", "\"-128\"", "\"-129\"", "\"255\"",
                    "\"256\"", "\"e3\"", "\"0x\"", "\"0X1F\"", "\"TRUE \"", "\" true\"",
                    "\"false1\"", "null", "3", "3.5", "1e2", "true",
                    "false", "{}", "[]", "0", "1.0E2", "-0.0",
                                        "1.7976931348623157E308", "12345678901234567890", "\"5b\"", "\"5b9\"", "\"5B\"", "\"5bL\"",
                    "\"0b\"", "\"5s\"", "\"5S\"", "\"5f\"",
                    "\"5d\"", "\"5L\"", "\"5l\"", "\"1B\"",
                    "\"1S\"", "\"1D\"", "\"1F\"", "\"0bl\"",
                    "\"0bx\"", "\"7b\"", "\"7b7b\"", "\"1e5b\"",
                    "\"1.5b\"", "\"1,000\"", "\"1 \"", "\" 1\"",
                    "\"1\\t\"", "\"\\n1\"",
                    // more numbers at the edges of each field, the reader's words, and containers with content
                    "\"Y\"", "\"N\"", "\"T\"", "\"1e400\"", "\"-0.00\"", "\"-0e5\"", "\"0.00\"", "\"0x1p3\"", "\"3.14159265358979\"", "\"0.1\"", "\"1e-45\"", "\"1e-46\"", "\"3.4028235E38\"", "\"3.4028236E38\"", "\"9007199254740993\"", "\"1.7976931348623157E309\"", "\"1e2148\"", "\"1e2047\"", "\"1e-2047\"", "\"0.1000000000000000055511151231257827\"", "\"1.0000000000000002\"", "\"1.0000000000000003\"", "\"4.9406564584124654E-324\"", "\"2.2250738585072014E-308\"", "\"-9223372036854775808\"", "\"9223372036854775807\"", "\"4294967295\"", "\"4294967296\"", "\"-4294967296\"", "\"99999999999999999999999999999999999999999\"", "\"1.00000000000000000000000000000000000000001\"", "1", "-0.00", "1e400", "1e-45", "0.1", "1L", "3B", "1.0E2", "123456789012345678901234567890123456789012", "{\"val\":5}", "{\"val\":2147483648}", "{\"val\":\"5\"}", "{\"a\":1}", "{\"value\":\"1.5\"}", "{\"value\":5}", "[1]", "[true]", "[\"5\"]", "[1,2]", "[\"x\"]", "[[]]", "[[true]]", "{\"val\":1.9}", "[1.9]"};
            for (String field : fields) {
                for (String value : values) {
                    String line;
                    try {
                        line = JSON.toJSONString(JSON.parseObject("{\"" + field + "\":" + value + "}", Coerce.class), JSONWriter.Feature.WriteClassName);
                    } catch (Throwable e) {
                        line = "EXCEPTION " + e.getClass().getName() + ": " + String.valueOf(e.getMessage()).replace("\n", "\\n").replace("\r", "\\r");
                    }
                    out.println(field + "\t" + value + "\t" + line);
                }
            }
            return;
        }
        if (args[0].equals("tree")) {
            // JSON texts read without a type and written again: the value types an untyped parse makes
            String[] texts = {
                    "{\"a\":1e2,\"b\":-0.0,\"c\":3,\"d\":12345678901234567890,\"e\":1.7976931348623157E308}",
                    "{\"f\":1e400,\"g\":3.5,\"h\":1e-400,\"i\":[1,2.5e1],\"j\":1.5e0,\"k\":-0e5,\"l\":1e+2}",
                    "{\"m\":-2147483648,\"n\":2147483647,\"o\":-2147483649,\"p\":9223372036854775807,\"q\":-9223372036854775808}",
                    "{\"r\":9223372036854775808,\"s\":0,\"t\":-0,\"u\":0.0,\"v\":1.0,\"w\":0.1,\"x\":100,\"y\":1e0}",
                    "{\"z\":1.0e0,\"A\":0e0,\"B\":1E-7,\"C\":1.2345678901234567e-10,\"D\":9007199254740993,\"E\":true,\"F\":false}",
                    "{\"G\":null,\"H\":\"s\",\"I\":{},\"J\":[],\"K\":{\"L\":1e2}}",
                    "{\"M\":1.7976931348623157E309,\"N\":4.9E-324,\"O\":2.2250738585072014E-308,\"P\":1e-323,\"Q\":1.0E15}",
                    "{\"R\":123456789012345678901234567890123456789012,\"S\":1e2147,\"T\":0.30000000000000004,\"U\":1e1,\"V\":1.5e1}",
                    // bare values at the root, as a serialized BigDecimal or Long is stored
                    "1E+3", "12.50", "103", "5000000000", "-5", "1.5", "100.0", "\"plain\"", "true", "null", "[1,2]", "0.1e1",
            };
            for (String text : texts) {
                Object tree;
                try {
                    tree = JSON.parseObject(text);
                } catch (Throwable e) {
                    out.println(text + "\tEXCEPTION " + e.getClass().getName() + ": " + String.valueOf(e.getMessage()).replace("\n", "\\n"));
                    continue;
                }
                out.println(text + "\t" + JSON.toJSONString(tree) + "\t" + JSON.toJSONString(tree, JSONWriter.Feature.WriteClassName));
            }
            return;
        }
        if (args[0].equals("getters")) {
            // JSONObject.getXxx over a member of an untyped parse: what each getter returns for it
            String[] values = {"null", "3", "-3", "3.5", "1e2", "1.0", "0.1", "-0.0", "0", "-0", "1e400", "1e-400",
                    "12345678901234567890", "1.7976931348623157E308", "4.9E-324", "9007199254740993",
                    "123456789012345678901234567890123456789012", "true", "false",
                    "\"3\"", "\"-3\"", "\"3.5\"", "\"\"", "\"abc\"", "\" 2 \"", "\"1e2\"", "\"1.0\"", "\"2147483648\"",
                    "\"9223372036854775808\"", "\"true\"", "\"false\"", "\"1,000\"", "\"null\"", "\"0x1F\"", "\"1.0E2\"",
                    "\"99999999999999999999999999999999999999999\"", "\"1 \"", "\" 1\"", "\"\\\"x\\\"\"", "\"0.1000000000000000055511151231257827\"",
                    "{}", "{\"a\":1}", "[]", "[1,\"a\",null]", "[{\"b\":2}]", "[[1]]", "[1e2]", "{\"v\":[{\"b\":2}]}",
                    // texts for the two parsing getters, and the number parsers' own edges
                    "\"[1,2]\"", "\"[]\"", "\"[1,\"", "\"[1\"", "\"[\"", "\"{}\"", "\"{\\\"a\\\":1}\"", "\"{\"", "\" [1]\"",
                    "\" [1]\"", "\"x\"", "\"NULL\"", "\"Null\"", "\"nulll\"", "\"TRUE\"", "\"TRUE \"", "\"1.5f\"", "\"1d\"", "\"1f\"",
                    "\"Infinity\"", "\"-Infinity\"", "\"NaN\"", "\"0x1p3\"", "\"0x1.8p3\"", "\"1_000\"", "\"1e\"", "\"+3\"", "\"- 3\"",
                    "\"1.2.3\"", "\"--1\"", "\".5\"", "\"5.\"", "\"1E400\"", "\"1e-400\"", "\"2147483647\"", "\"-2147483648\"",
                    "\"9223372036854775807\"", "\"-9223372036854775808\"", "\"1.5E2\"", "\"1.5e2\"", "\"1e2.5\"", "\"0.\"", "\".\"",
                    "\"1\\u00a0\"", "\"TRUE\\t\"", "\"0.5\"", "\"-0\"", "\"-0.0\"", "\"1,0\"", "\"1e\"", "\"0x\"", "\"1x\"",
                    "123456789012345678", "-123456789012345678", "1e15", "1.0E15", "1e16", "1.2345678901234567", "0.1e1", "123456789012345678901234567890",
                    "9223372036854775808", "-9223372036854775809", "[1e2]", "[0.1]", "{\"a\":1e2}"};
            for (String value : values) {
                JSONObject object = JSON.parseObject("{\"v\":" + value + "}");
                StringBuilder line = new StringBuilder();
                for (String getter : new String[] {"getString", "getInteger", "getLong", "getDouble", "getBigDecimal", "getBoolean", "getJSONArray", "getJSONObject"}) {
                    String cell;
                    try {
                        Object got = JSONObject.class.getMethod(getter, String.class).invoke(object, "v");
                        cell = got == null ? "null" : got.getClass().getName() + "=" + (got instanceof JSONObject || got instanceof JSONArray ? JSON.toJSONString(got) : String.valueOf(got));
                    } catch (InvocationTargetException e) {
                        cell = "!" + e.getTargetException().getClass().getName() + ":" + String.valueOf(e.getTargetException().getMessage()).replace("\n", "\\n");
                    }
                line.append(getter).append('[').append(cell).append("] ");
                }
                out.println(value.replace("\n", "\\n") + "\t" + line);
            }
            return;
        }
        if (args[0].equals("reals")) {
            // doubles and floats of many magnitudes, each written by fastjson2 as a bean field: the shortest
            // decimal that reads back as the value, where Jackson's Double.toString now and then has a digit more
            java.util.Random r = new java.util.Random(37);
            Real real = new Real();
            for (int i = 0; i < 6000; i++) {
                double x;
                int k = i % 6;
                if (k == 0) x = Double.longBitsToDouble(r.nextLong());
                else if (k == 1) x = r.nextDouble() * Math.pow(10, r.nextInt(620) - 310);
                else if (k == 2) x = r.nextInt(1000000) / 1000.0;
                else if (k == 3) x = Double.parseDouble((r.nextInt(900000000) + 100000000) + "." + (r.nextInt(900000) + 100000) + "E" + (r.nextInt(600) - 300));
                else if (k == 4) x = Math.round(r.nextDouble() * 1e18);
                else x = Double.longBitsToDouble((long) (r.nextDouble() * 0x0010000000000000L) | (r.nextBoolean() ? 0L : 0x8000000000000000L));
                if (Double.isNaN(x) || Double.isInfinite(x)) continue;
                real.d = x;
                real.f = null;
                out.println("d\t" + Double.doubleToRawLongBits(x) + "\t" + JSON.toJSONString(real).substring(5).replace("}", ""));
                float y = (float) x;
                if (Float.isNaN(y) || Float.isInfinite(y)) continue;
                real.d = null;
                real.f = y;
                out.println("f\t" + Float.floatToRawIntBits(y) + "\t" + JSON.toJSONString(real).substring(5).replace("}", ""));
            }
            return;
        }
        if (args[0].equals("include-filter")) {
            // the same beans as the log aspect writes them: always with a PropertyPreFilter
            Object[] beans = {new Plain(), new ChildOfEmpty(), new ClassEmpty(), new ExtendsClassEmpty(), new ClassNull(), new ClassAbsent(),
                    new FieldEmpty(), new ExtendsFieldEmpty(), new FieldNull(), new FieldAbsent(), new ClassEmptyTypes(), new FieldEmptyTypes()};
            for (int i = 0; i < beans.length; i++) {
                String text = i < 10 ? JSON.toJSONString(beans[i], new SimplePropertyPreFilter())
                        : JSON.toJSONString(beans[i], new SimplePropertyPreFilter(), JSONWriter.Feature.WriteClassName);
                out.println(text);
            }
            return;
        }
        if (args[0].equals("values")) {
            Person empty = new Person();
            Person full = filled();
            Map<String, Object> hashMap = new HashMap<>(), linkedMap = new LinkedHashMap<>(), treeMap = new TreeMap<>();
            for (Map<String, Object> map : Arrays.asList(hashMap, linkedMap, treeMap)) {
                map.put("z", 1);
                map.put("a", 2);
            }
            List<Object> values = new ArrayList<>(Arrays.asList(
                103L, 103, 5000000000L, -5L, 1.5, 1.5f, 100f, 0.1 + 0.2, new BigDecimal("12.50"), new BigDecimal("1E+3"), new BigInteger("123456789012345678901234567890"),
                new Date(0), "plain", "a\"b\\c\nd\te/f<g>\u0001中\u007f", true, Sex.MALE, null, Integer.valueOf(7), Short.valueOf((short) 3), Byte.valueOf((byte) 4),
                new ArrayList<>(Arrays.asList(1L, "a")), new LinkedList<>(Arrays.asList(1)), new HashSet<>(Arrays.asList("a", "b")), new LinkedHashSet<>(Arrays.asList("b", "a")), new TreeSet<>(Arrays.asList("b", "a")),
                hashMap, linkedMap, treeMap, Collections.emptySet(), Collections.emptyList(), new String[] {"p", "q"}, new long[] {1L, 5000000000L},
                new int[] {1}, Collections.singletonList(1L), full, empty));
            for (Object value : values) {
                out.println(JSON.toJSONString(value, JSONWriter.Feature.WriteClassName).replace("\n", "\\n").replace("\r", "\\r"));
            }
            return;
        }
        if (args[0].equals("values-roundtrip")) {
            // each stored text read as the Redis serializer reads it (Object, auto type) and written again
            for (String line : java.nio.file.Files.readAllLines(java.nio.file.Paths.get(args[1]), java.nio.charset.StandardCharsets.UTF_8)) {
                if (line.isEmpty()) continue;
                String out_;
                try {
                    Object value = JSON.parseObject(line, Object.class, JSONReader.Feature.SupportAutoType);
                    out_ = JSON.toJSONString(value, JSONWriter.Feature.WriteClassName).replace("\n", "\\n").replace("\r", "\\r");
                } catch (Throwable e) {
                    out_ = "EXCEPTION " + e.getClass().getName() + ": " + String.valueOf(e.getMessage()).replace("\n", "\\n").replace("\r", "\\r");
                }
                out.println(line + "\t" + out_);
            }
            return;
        }
        // roundtrip: the value stored in Redis by the Java backend
        byte[] stored;
        try (FileInputStream in = new FileInputStream(args[1])) {
            stored = new byte[in.available()];
            int read = in.read(stored);
            if (read != stored.length) throw new IllegalStateException();
        }
        String text = new String(stored, "UTF-8");
        Class<?> type = Class.forName(args.length > 2 ? args[2] : "com.fastbee.common.core.domain.model.LoginUser");
        Object parsed = JSON.parseObject(text, type, JSONReader.Feature.SupportAutoType);
        out.println(JSON.toJSONString(parsed, JSONWriter.Feature.WriteClassName).equals(text) ? "IDENTICAL" : "DIFFERENT");
        out.println(JSON.toJSONString(parsed, JSONWriter.Feature.WriteClassName));
    }
}
