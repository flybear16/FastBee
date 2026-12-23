import com.alibaba.druid.wall.Violation;
import com.alibaba.druid.wall.WallCheckResult;
import com.alibaba.druid.wall.WallConfig;
import com.alibaba.druid.wall.spi.MySqlWallProvider;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.util.Base64;

/**
 * Druid 1.2.23's wall filter, configured as the backend's datasource is (dbType mysql,
 * none-base-statement-allow on): for each SQL on stdin (base64, one per line) the violation the
 * filter would throw, base64 again, or OK.
 */
public class WallOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        PrintStream out = new PrintStream(System.out, true, "UTF-8");
        WallConfig config = new WallConfig();
        config.setNoneBaseStatementAllow(true);
        MySqlWallProvider provider = new MySqlWallProvider(config);
        String line;
        while ((line = in.readLine()) != null) {
            String sql = new String(Base64.getDecoder().decode(line), "UTF-8");
            WallCheckResult result;
            try {
                result = provider.check(sql);
            } catch (Throwable error) {  // the filter lets no exception out, but the check itself may
                out.println("THROWS " + error.getClass().getName() + ": " + error.getMessage());
                continue;
            }
            if (result.getViolations().isEmpty()) {
                out.println("OK");
            } else {
                StringBuilder text = new StringBuilder();
                for (Violation violation : result.getViolations()) {
                    text.append(text.length() == 0 ? "" : "; ").append(violation.getMessage()).append(" [").append(violation.getErrorCode()).append(']');
                }
                out.println(Base64.getEncoder().encodeToString(text.toString().getBytes("UTF-8")));
            }
        }
    }
}
