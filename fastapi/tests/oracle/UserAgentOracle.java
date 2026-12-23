import eu.bitwalker.useragentutils.UserAgent;
import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;

/** Prints "browser<TAB>os" per input line, what UserAgentUtils 1.21 answers for each header;
 *  a line of exactly NULL stands for a null header. */
public class UserAgentOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        String line;
        while ((line = in.readLine()) != null) {
            UserAgent parsed = UserAgent.parseUserAgentString("NULL".equals(line) ? null : line);
            out.println(parsed.getBrowser().getName() + "\t" + parsed.getOperatingSystem().getName());
        }
    }
}
