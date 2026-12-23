import java.io.BufferedReader;
import java.io.InputStreamReader;

import com.fastbee.common.utils.Arith;

/** com.fastbee.common.utils.Arith on the numbers stdin names: one line per call, "add|sub|mul|div
 *  v1 v2 [scale]" or "round v scale"; prints Java's Double.toString of the answer, or the class
 *  and message of the exception.  Run with the backend's BOOT-INF/lib on the class path. */
public class ArithOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) {
                continue;
            }
            String[] parts = line.split(" ");
            try {
                double v1 = d(parts[1]);
                double out;
                switch (parts[0]) {
                    case "add": out = Arith.add(v1, d(parts[2])); break;
                    case "sub": out = Arith.sub(v1, d(parts[2])); break;
                    case "mul": out = Arith.mul(v1, d(parts[2])); break;
                    case "div":
                        out = parts.length > 3 ? Arith.div(v1, d(parts[2]), Integer.parseInt(parts[3]))
                                : Arith.div(v1, d(parts[2]));
                        break;
                    default: out = Arith.round(v1, Integer.parseInt(parts[2])); break;
                }
                System.out.println(out);
            } catch (RuntimeException e) {
                System.out.println(e.getClass().getName() + ": " + e.getMessage());
            }
        }
    }

    private static double d(String text) {
        if (text.equals("NaN") || text.endsWith("Infinity")) {
            return Double.parseDouble(text);
        }
        return Double.longBitsToDouble(Long.parseLong(text));
    }
}
