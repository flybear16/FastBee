import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;

/** One line per stdin line: "D <hex bits of a double>" or "F <hex bits of a float>" prints what
 *  Double.toString or Float.toString print for that value. */
public class FloatToStringOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        String line;
        while ((line = in.readLine()) != null) {
            long bits = Long.parseUnsignedLong(line.substring(2), 16);
            if (line.charAt(0) == 'F') {
                out.println(Float.toString(Float.intBitsToFloat((int) bits)));
            } else {
                out.println(Double.toString(Double.longBitsToDouble(bits)));
            }
        }
    }
}
