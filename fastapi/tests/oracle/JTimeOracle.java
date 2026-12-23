import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;

/** One line per stdin line: PATTERN TAB TEXT, where the pattern "-" is LocalDateTime.parse(text)
 *  and any other is LocalDateTime.parse(text, DateTimeFormatter.ofPattern(pattern)).  Prints
 *  "OK <the LocalDateTime>" or "EX <DateTimeParseException.getMessage()>". */
public class JTimeOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        String line;
        while ((line = in.readLine()) != null) {
            int tab = line.indexOf('\t');
            String pattern = line.substring(0, tab);
            String text = line.substring(tab + 1);
            try {
                LocalDateTime value = pattern.equals("-")
                        ? LocalDateTime.parse(text)
                        : LocalDateTime.parse(text, DateTimeFormatter.ofPattern(pattern));
                out.println("OK " + value);
            } catch (DateTimeParseException e) {
                out.println("EX " + e.getMessage().replace("\n", "\\n"));
            } catch (RuntimeException e) {
                out.println("OTHER " + e);
            }
        }
    }
}
