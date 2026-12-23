import com.fastbee.common.utils.ip.IpUtils;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Base64;

/** One case per stdin line: MODE arg1 [arg2], every argument base64-encoded, "-" for null.
 *  internal <ip> | numeric <text> | multi <ip> | matched <filter> <ip> | isip <text> | wildcard <text> | segment <text>
 *  Prints the result of the same-named IpUtils method, or the exception. */
public class IpUtilsOracle {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            String[] field = line.split(" ", -1);
            String mode = field[0];
            String a = text(field[1]);
            String b = field.length > 2 ? text(field[2]) : null;
            try {
                if (mode.equals("internal")) out.println(IpUtils.internalIp(a));
                else if (mode.equals("numeric")) out.println(Arrays.toString(IpUtils.textToNumericFormatV4(a)));
                else if (mode.equals("multi")) out.println(IpUtils.getMultistageReverseProxyIp(a));
                else if (mode.equals("matched")) out.println(IpUtils.isMatchedIp(a, b));
                else if (mode.equals("isip")) out.println(IpUtils.isIP(a));
                else if (mode.equals("wildcard")) out.println(IpUtils.isIpWildCard(a));
                else if (mode.equals("segment")) out.println(IpUtils.isIPSegment(a));
            } catch (Throwable e) {
                out.println(e.getClass().getName() + ": " + e.getMessage());
            }
        }
    }

    private static String text(String base64) {
        return base64.equals("-") ? null : new String(Base64.getDecoder().decode(base64), StandardCharsets.UTF_8);
    }
}
