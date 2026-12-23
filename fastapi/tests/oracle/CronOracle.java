import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.TimeZone;

/** org.quartz.CronExpression 2.3.2, in the oracle's zone (Asia/Shanghai).  Fields of an input line
 *  are separated by U+0001, as an expression may hold a tab.
 *
 *  "V" expression                          the expression parsed: OK, or EX with the message and the
 *                                          error offset of the ParseException.
 *  "N" expression start count              the first count fire times after the start
 *                                          (yyyy-MM-dd HH:mm:ss), one per line, until there is none.
 */
public class CronOracle {
    public static void main(String[] args) throws Exception {
        TimeZone.setDefault(TimeZone.getTimeZone("Asia/Shanghai"));
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        java.io.PrintStream out = new java.io.PrintStream(System.out, true, "UTF-8");
        SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss");
        String line;
        while ((line = in.readLine()) != null) {
            String[] p = line.split("\u0001", -1);
            if (p[0].equals("V")) {
                try {
                    new org.quartz.CronExpression(p[1]);
                    out.println("OK");
                } catch (Exception e) {
                    out.println("EX\u0001" + e.getClass().getName() + "\u0001" + e.getMessage() + "\u0001"
                            + (e instanceof java.text.ParseException
                                    ? String.valueOf(((java.text.ParseException) e).getErrorOffset())
                                    : "-"));
                }
            } else {
                Date after = format.parse(p[2]);
                org.quartz.CronExpression cron;
                try {
                    cron = new org.quartz.CronExpression(p[1]);
                } catch (Exception e) {
                    out.println("EX\u0001" + e.getMessage());
                    continue;
                }
                int count = Integer.parseInt(p[3]);
                for (int i = 0; i < count; i++) {
                    after = cron.getNextValidTimeAfter(after);
                    if (after == null) {
                        out.println("null");
                        break;
                    }
                    out.println(format.format(after));
                }
            }
        }
    }
}
