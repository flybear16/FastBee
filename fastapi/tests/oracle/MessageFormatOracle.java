import java.io.BufferedReader;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.io.PrintStream;
import java.io.Reader;
import java.text.MessageFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.MissingResourceException;
import java.util.Properties;
import java.util.PropertyResourceBundle;
import java.util.ResourceBundle;
import java.util.TreeSet;

/**
 * Formats with java.text.MessageFormat exactly as MessageUtils does.
 *
 * <pre>
 *   bundles <lang> <country> <file>   every key: the raw text, then the text formatted with three argument sets
 *   lookup <lang> <country> <dir>     every key of the directory as the locale's bundle chain resolves it
 *   patterns <lang> <country>         each stdin line formatted with the fixed argument list below
 * </pre>
 */
public class MessageFormatOracle {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(System.out, true, "UTF-8");
        Locale locale = new Locale(args[1], args[2]);
        if (args[0].equals("bundles")) {
            Properties properties = new Properties();
            try (Reader in = new InputStreamReader(new FileInputStream(args[3]), "ISO-8859-1")) {
                properties.load(in);
            }
            Object[][] sets = {{"A0", 2, 3.5}, {1234567, 1234.5678, null}, {"a", "b", "c"}};
            List<String> keys = new ArrayList<>(properties.stringPropertyNames());
            Collections.sort(keys);
            for (String key : keys) {
                String text = properties.getProperty(key);
                out.println(key + "\t-\t" + text.replace("\n", "\\n"));
                for (int set = 0; set < sets.length; set++) {
                    try {
                        out.println(key + "\t" + set + "\t" + format(text, locale, sets[set]));
                    } catch (RuntimeException e) {
                        out.println(key + "\t" + set + "\t!" + e.getClass().getSimpleName() + ": " + e.getMessage());
                    }
                }
            }
            return;
        }
        if (args[0].equals("lookup")) {
            // args[3] is the directory: the locale's bundle over messages.properties, as ResourceBundle chains them
            ResourceBundle bundle = new Chained(reader(args[3] + "/messages_" + args[1] + "_" + args[2] + ".properties"),
                    new PropertyResourceBundle(reader(args[3] + "/messages.properties")));
            TreeSet<String> keys = new TreeSet<>();
            for (String file : new String[] {"messages.properties", "messages_zh_CN.properties", "messages_en_US.properties"}) {
                keys.addAll(new PropertyResourceBundle(reader(args[3] + "/" + file)).keySet());
            }
            for (String key : keys) {
                try {
                    out.println(key + "\t" + bundle.getString(key).replace("\n", "\\n"));
                } catch (MissingResourceException e) {
                    out.println(key + "\t<missing>");
                }
            }
            return;
        }
        Object[] fixed = {"A0", 2, 3.5, -2.5, 1234567, 1234.5678, 2.5, 0.1255, new Date(0), true, 5, 0.0, 100};
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        for (String line; (line = in.readLine()) != null; ) {
            try {
                out.println(format(line, locale, fixed));
            } catch (RuntimeException e) {
                out.println("!" + e.getClass().getSimpleName() + ": " + e.getMessage());
            }
        }
    }

    private static class Chained extends PropertyResourceBundle {
        Chained(Reader in, ResourceBundle base) throws IOException {
            super(in);
            setParent(base);
        }
    }

    private static Reader reader(String file) throws IOException {
        return new InputStreamReader(new FileInputStream(file), "ISO-8859-1");
    }

    private static String format(String text, Locale locale, Object[] args) {
        return new MessageFormat(text, locale).format(args, new StringBuffer(), null).toString().replace("\n", "\\n");
    }
}
