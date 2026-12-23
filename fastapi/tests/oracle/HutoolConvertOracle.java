import cn.hutool.core.convert.Convert;
import cn.hutool.core.util.NumberUtil;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

/**
 * One case per stdin line: OP TYPE PAYLOAD.  TYPE is null; str with base64 text (- is the empty string);
 * int, long, dec (a BigDecimal) and dbl (a Double) with the value as text; bool with true or false.
 * OP is what Convert answers: Str, Int, Long, Dbl, Flt, Dec, Bool; Longs and Strs for toLongArray and
 * toStrArray; Num for NumberUtil.parseNumber (str only).  A getter with a default repeats TYPE and
 * PAYLOAD once more.  Prints OK <class> <value>, OK null, or EX <class>: <message>.
 */
public class HutoolConvertOracle {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            String[] field = line.split(" ", -1);
            try {
                Object value = value(field[1], field[2]);
                boolean withDefault = field.length > 3;
                Object fallback = withDefault ? value(field[3], field[4]) : null;
                Object result;
                switch (field[0]) {
                    case "Str":
                        result = withDefault ? Convert.toStr(value, (String) fallback) : Convert.toStr(value);
                        break;
                    case "Int":
                        result = withDefault ? Convert.toInt(value, (Integer) fallback) : Convert.toInt(value);
                        break;
                    case "Long":
                        result = withDefault ? Convert.toLong(value, (Long) fallback) : Convert.toLong(value);
                        break;
                    case "Dbl":
                        result = withDefault ? Convert.toDouble(value, (Double) fallback) : Convert.toDouble(value);
                        break;
                    case "Flt":
                        result = withDefault ? Convert.toFloat(value, (Float) fallback) : Convert.toFloat(value);
                        break;
                    case "Dec":
                        result = withDefault ? Convert.toBigDecimal(value, (BigDecimal) fallback) : Convert.toBigDecimal(value);
                        break;
                    case "Bool":
                        result = withDefault ? Convert.toBool(value, (Boolean) fallback) : Convert.toBool(value);
                        break;
                    case "Longs":
                        result = Convert.toLongArray(value);
                        break;
                    case "Strs":
                        result = Convert.toStrArray(value);
                        break;
                    case "Num":
                        result = NumberUtil.parseNumber((String) value);
                        break;
                    default:
                        throw new IllegalArgumentException(field[0]);
                }
                out.println("OK " + show(result));
            } catch (Throwable e) {
                out.println(onOneLine("EX " + e.getClass().getName() + ": " + e.getMessage()));
            }
        }
    }

    private static Object value(String type, String payload) {
        switch (type) {
            case "null":
                return null;
            case "str":
                return payload.equals("-") ? "" : new String(Base64.getDecoder().decode(payload), StandardCharsets.UTF_8);
            case "int":
                return Integer.valueOf(payload);
            case "long":
                return Long.valueOf(payload);
            case "dec":
                return new BigDecimal(payload);
            case "dbl":
                return Double.valueOf(payload);
            case "flt":
                return Float.valueOf(payload);
            case "bool":
                return Boolean.valueOf(payload);
            default:
                throw new IllegalArgumentException(type);
        }
    }

    private static String show(Object value) {
        if (value == null) {
            return "null";
        }
        if (value instanceof Object[]) {
            StringBuilder out = new StringBuilder("[" + value.getClass().getSimpleName() + " ");
            Object[] items = (Object[]) value;
            for (int i = 0; i < items.length; i++) {
                if (i > 0) {
                    out.append(", ");
                }
                out.append(items[i] == null ? "null" : items[i].toString());
            }
            return onOneLine(out.append("]").toString());
        }
        return onOneLine(value.getClass().getSimpleName() + " " + value);
    }

    private static String onOneLine(String text) {  // one case, one line of output
        return text.replace("\n", "\\n").replace("\r", "\\r");
    }
}
