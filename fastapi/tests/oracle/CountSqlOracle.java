import com.github.pagehelper.parser.CountSqlParser;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Base64;

/** Reads base64 SQL statements from stdin, one per line, and prints, for each, the smart count
 * query PageHelper 5.3.3 builds from it (base64 again), or FAIL and the exception's text. */
public class CountSqlOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        StringBuilder out = new StringBuilder();
        String line;
        CountSqlParser parser = new CountSqlParser();
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) {
                continue;
            }
            String sql = new String(Base64.getDecoder().decode(line), "UTF-8");
            try {
                String count = parser.getSmartCountSql(sql);
                out.append(Base64.getEncoder().encodeToString(count.getBytes("UTF-8"))).append('\n');
            } catch (Throwable e) {
                out.append("FAIL ").append(e.getClass().getName()).append(": ").append(String.valueOf(e.getMessage()).replace("\n", "\\n").replace("\r", "\\r")).append('\n');
            }
        }
        System.out.print(out);
    }
}
