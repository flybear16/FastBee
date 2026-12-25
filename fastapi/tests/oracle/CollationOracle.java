import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.text.CollationElementIterator;
import java.text.Collator;
import java.text.RuleBasedCollator;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * The JDK's zh_CN collator, Collator.getInstance(Locale.CHINA), a RuleBasedCollator over the JDK's
 * own rule tables.
 *
 * <p>With "table" as the first argument it prints the collation elements of every BMP character,
 * which tools/gen_collation_data.py writes into fastbee/web/collation_data.json:
 * <pre>
 * strength 2
 * decomposition 0
 * primary &lt;65536 x 4 hex&gt;   the primary order of a character whose elements are one (p, 0, 0);
 *                          fffe for an implicit element [7fff, code point]; ffff when listed below
 * special &lt;code point hex&gt;:&lt;p&gt;&lt;s&gt;&lt;t&gt;...;...   every other character's elements
 * </pre>
 *
 * <p>With "compare" it reads pairs from stdin ("a<TAB>b" per line, \\, \t, \n and \r escaped) and
 * prints -1, 0 or 1: the sign of Collator.compare(a, b).  tests/test_collation_oracle.py compares
 * the Python port against it.
 */
public class CollationOracle {
    public static void main(String[] args) throws Exception {
        RuleBasedCollator collator = (RuleBasedCollator) Collator.getInstance(Locale.CHINA);
        PrintStream out = new PrintStream(System.out, true, "UTF-8");
        if (args.length > 0 && args[0].equals("compare")) {
            BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
            String line;
            while ((line = in.readLine()) != null) {
                int tab = line.indexOf('\t');
                String a = unescape(line.substring(0, tab));
                String b = unescape(line.substring(tab + 1));
                int r = collator.compare(a, b);
                out.println(r < 0 ? -1 : (r > 0 ? 1 : 0));
            }
            return;
        }
        out.println("strength " + collator.getStrength());
        out.println("decomposition " + collator.getDecomposition());
        StringBuilder primary = new StringBuilder(65536 * 4);
        StringBuilder special = new StringBuilder();
        for (int cp = 0; cp <= 0xFFFF; cp++) {
            if (cp >= 0xD800 && cp <= 0xDFFF) {
                primary.append("ffff");
                continue;
            }
            List<int[]> els = elements(collator, String.valueOf((char) cp));
            if (els.size() == 1 && els.get(0)[0] != 0 && els.get(0)[1] == 0 && els.get(0)[2] == 0) {
                primary.append(String.format("%04x", els.get(0)[0]));
            } else if (isImplicit(els, cp)) {
                primary.append("fffe");
            } else {
                primary.append("ffff");
                special.append(String.format("%x:", cp));
                for (int[] el : els) {
                    special.append(String.format("%04x%02x%02x", el[0], el[1], el[2]));
                }
                special.append(';');
            }
        }
        out.println("primary " + primary);
        out.println("special " + special);
    }

    private static boolean isImplicit(List<int[]> els, int cp) {
        return els.size() == 2 && els.get(0)[0] == 0x7fff && els.get(0)[1] == 0 && els.get(0)[2] == 0
                && els.get(1)[0] == cp && els.get(1)[1] == 0 && els.get(1)[2] == 0;
    }

    private static List<int[]> elements(RuleBasedCollator collator, String s) {
        CollationElementIterator it = collator.getCollationElementIterator(s);
        List<int[]> els = new ArrayList<>();
        int e;
        while ((e = it.next()) != CollationElementIterator.NULLORDER) {
            els.add(new int[]{(e >>> 16) & 0xFFFF, (e >>> 8) & 0xFF, e & 0xFF});
        }
        return els;
    }

    private static String unescape(String s) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            if (ch == '\\' && i + 1 < s.length()) {
                char n = s.charAt(++i);
                if (n == 't') {
                    b.append('\t');
                } else if (n == 'n') {
                    b.append('\n');
                } else if (n == 'r') {
                    b.append('\r');
                } else {
                    b.append(n);
                }
            } else {
                b.append(ch);
            }
        }
        return b.toString();
    }
}
