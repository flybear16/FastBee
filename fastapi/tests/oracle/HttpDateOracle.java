import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.text.DateFormat;
import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.Base64;
import java.util.Locale;
import java.util.TimeZone;
import org.apache.tomcat.util.http.FastHttpDateFormat;

/** What the backend reads a conditional request's date header as, each on the backend's own
 *  classes.  "tomcat" is FastHttpDateFormat.parseDate over tomcat-embed-core 9.0.102, the way
 *  Request.getDateHeader calls it; "spring" is ServletWebRequest.parseDateValue of spring-web
 *  5.3.39, restated here for its three patterns (it is private): a fresh GMT formatter in
 *  Locale.US per try, nothing for a text under three characters.  The default zone is the one
 *  the backend runs in.  Each stdin line is a base64 header value; the answer is the milliseconds
 *  or -1. */
public class HttpDateOracle {
    static final String[] SPRING_FORMATS = {"EEE, dd MMM yyyy HH:mm:ss zzz", "EEE, dd-MMM-yy HH:mm:ss zzz", "EEE MMM dd HH:mm:ss yyyy"};

    static long spring(String value) {
        if (value == null || value.length() < 3) {
            return -1;
        }
        for (String pattern : SPRING_FORMATS) {
            try {
                DateFormat format = new SimpleDateFormat(pattern, Locale.US);
                format.setTimeZone(TimeZone.getTimeZone("GMT"));
                return format.parse(value).getTime();
            } catch (ParseException failure) {
                // the next format
            }
        }
        return -1;
    }

    public static void main(String[] args) throws Exception {
        TimeZone.setDefault(TimeZone.getTimeZone("Asia/Shanghai"));
        Locale.setDefault(Locale.SIMPLIFIED_CHINESE);
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        java.io.PrintStream out = new java.io.PrintStream(System.out, true, "UTF-8");
        for (String line; (line = in.readLine()) != null; ) {
            String value = line.equals("-") ? null : new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
            long tomcat = value == null ? -1 : FastHttpDateFormat.parseDate(value);  // getDateHeader: no header, no date
            out.println(tomcat + "\t" + spring(value));
        }
    }
}
