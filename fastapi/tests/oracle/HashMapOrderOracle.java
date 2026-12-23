import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.HashMap;
import java.util.Map;

/** Reads groups of keys from stdin (an empty line ends a group) and prints, for each group, the
 * iteration order of a HashMap that received the keys in that order through put, an empty line,
 * then through merge (as Collectors.toMap feeds one), and an empty line. */
public class HashMapOrderOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        StringBuilder out = new StringBuilder();
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) {
                continue;
            }
            String[] keys = line.split("\t");
            Map<String, String> put = new HashMap<>();
            for (String key : keys) put.put(key, "");
            for (String key : put.keySet()) out.append(key).append('\n');
            out.append('\n');
            Map<String, String> merged = new HashMap<>();
            for (String key : keys) merged.merge(key, "", (a, b) -> a);
            for (String key : merged.keySet()) out.append(key).append('\n');
            out.append('\n');
        }
        System.out.print(out);
    }
}
