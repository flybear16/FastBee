import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Properties;

/** Reads groups of keys from stdin (an empty line ends a group) and prints the iteration order of a
 * Properties that received them in that order, one line per key, an empty line after each group. */
public class HashtableOrderOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        Properties props = new Properties();
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) {
                for (Object key : props.keySet()) {
                    System.out.println(key);
                }
                System.out.println();
                props = new Properties();
            } else {
                int tab = line.indexOf('\t');
                if (tab < 0) props.put(line, "");
                else props.put(line.substring(0, tab), line.substring(tab + 1));
            }
        }
    }
}
