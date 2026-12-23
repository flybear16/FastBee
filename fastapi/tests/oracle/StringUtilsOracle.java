import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import org.apache.commons.lang3.StringUtils;

/** org.apache.commons.lang3.StringUtils 3.12.0: join, substringAfter and substringAfterLast.
 *  Each stdin line is op TAB arg1 TAB arg2, an argument being "-" for null or base64; for join the
 *  elements of arg1 are split on US and one written NUL is null. */
public class StringUtilsOracle {
    static String decode(String arg) {
        if (arg.equals("-")) {
            return null;
        }
        return new String(Base64.getDecoder().decode(arg), java.nio.charset.StandardCharsets.UTF_8);
    }

    static String encode(String value) {
        if (value == null) {
            return "null";
        }
        return Base64.getEncoder().encodeToString(value.getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }

    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        for (String line; (line = in.readLine()) != null; ) {
            String[] parts = line.split("\t", -1);
            String op = parts[0];
            String arg1 = decode(parts[1]);
            String arg2 = parts.length > 2 ? decode(parts[2]) : null;
            String out;
            if (op.equals("join")) {
                List<String> items = new ArrayList<>();
                if (arg1 != null) {
                    for (String item : arg1.split("\u0001", -1)) {
                        items.add(item.equals("\u0000") ? null : item);
                    }
                    if (arg1.isEmpty()) {
                        items.clear();
                    }
                }
                out = StringUtils.join(arg1 == null ? null : items, arg2);
            } else if (op.equals("after")) {
                out = StringUtils.substringAfter(arg1, arg2);
            } else if (op.equals("afterLast")) {
                out = StringUtils.substringAfterLast(arg1, arg2);
            } else {
                throw new IllegalArgumentException(op);
            }
            System.out.println(encode(out));
        }
    }
}
