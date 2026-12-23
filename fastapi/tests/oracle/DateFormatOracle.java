import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.GregorianCalendar;
import java.util.Locale;
import java.util.TimeZone;

/** new SimpleDateFormat(pattern).format(date) on JDK 8, in the oracle's locale and zone.
 *  Each input line: pattern, then a proleptic-Gregorian wall time in Asia/Shanghai: year month day
 *  hour minute second millisecond.  SimpleDateFormat's own calendar is hybrid: dates before
 *  1582-10-15 are written with Julian month and day numbers. */
public class DateFormatOracle {
    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.SIMPLIFIED_CHINESE);
        TimeZone zone = TimeZone.getTimeZone("Asia/Shanghai");
        TimeZone.setDefault(zone);
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        java.io.PrintStream out = new java.io.PrintStream(System.out, true, "UTF-8");
        String line;
        while ((line = in.readLine()) != null) {
            String[] p = line.split("\t", -1);
            if (p[0].equals("P")) {  // parse mode: pattern and text, epoch millis or EX <toString>
                try {
                    java.text.ParsePosition pos = new java.text.ParsePosition(0);
                    Date parsed = new SimpleDateFormat(p[1]).parse(p[2], pos);
                    out.println(parsed == null ? "NULL " + pos.getErrorIndex() : String.valueOf(parsed.getTime()));
                } catch (Exception e) {
                    out.println("EX " + e.toString());
                }
                continue;
            }
            GregorianCalendar c = new GregorianCalendar(zone, Locale.SIMPLIFIED_CHINESE);
            c.setGregorianChange(new Date(Long.MIN_VALUE));
            c.clear();
            c.set(Integer.parseInt(p[1]), Integer.parseInt(p[2]) - 1, Integer.parseInt(p[3]),
                    Integer.parseInt(p[4]), Integer.parseInt(p[5]), Integer.parseInt(p[6]));
            c.set(Calendar.MILLISECOND, Integer.parseInt(p[7]));
            try {
                out.println(new SimpleDateFormat(p[0]).format(c.getTime()));
            } catch (IllegalArgumentException e) {
                out.println("EX " + e.getMessage());
            }
        }
    }
}
