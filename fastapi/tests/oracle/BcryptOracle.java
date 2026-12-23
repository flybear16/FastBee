import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

/** One case per stdin line, fields base64-encoded so any byte sequence can be a password:
 *  ENCODE <raw>            prints the hash
 *  MATCH <raw> <encoded>   prints true, false, or the exception class and message
 *  - stands for a null argument. */
public class BcryptOracle {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            String[] field = line.split(" ", -1);
            try {
                if (field[0].equals("ENCODE")) {
                    out.println(encoder.encode(text(field[1])));
                } else {
                    String raw = field[1].equals("-") ? null : text(field[1]);
                    String encoded = field[2].equals("-") ? null : text(field[2]);
                    out.println(encoder.matches(raw, encoded));
                }
            } catch (RuntimeException e) {
                out.println(e.getClass().getName() + ": " + e.getMessage());
            }
        }
    }

    private static String text(String base64) {
        return new String(Base64.getDecoder().decode(base64), StandardCharsets.UTF_8);
    }
}
