import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Base64;
import java.util.Locale;
import org.springframework.util.StringUtils;

/** org.springframework.util.StringUtils.parseLocale (spring-core 5.3.39) over java.util.Locale's
 *  toLanguageTag (JDK 8): what SessionLocaleResolver stores for a lang parameter, as the tag that
 *  Content-Language carries.  Each stdin line is a base64 value, or "-" for null; the answer is the
 *  base64 of the tag, "null", or "!<exception class> TAB <message>". */
public class LocaleOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        for (String line; (line = in.readLine()) != null; ) {
            String value = line.equals("-") ? null : new String(Base64.getDecoder().decode(line), java.nio.charset.StandardCharsets.UTF_8);
            try {
                Locale locale = StringUtils.parseLocale(value);
                System.out.println(locale == null ? "null" : Base64.getEncoder().encodeToString(locale.toLanguageTag().getBytes(java.nio.charset.StandardCharsets.UTF_8)));
            } catch (RuntimeException failure) {
                String message = failure.getMessage();
                System.out.println("!" + failure.getClass().getName() + "\t" + (message == null ? "null" : Base64.getEncoder().encodeToString(message.getBytes(java.nio.charset.StandardCharsets.UTF_8))));
            }
        }
    }
}
