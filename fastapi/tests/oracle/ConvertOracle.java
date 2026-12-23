import com.fastbee.common.utils.DateUtils;
import org.springframework.beans.propertyeditors.CustomBooleanEditor;
import org.springframework.beans.propertyeditors.CustomNumberEditor;
import org.springframework.core.convert.support.DefaultConversionService;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Base64;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;
import java.util.TimeZone;

/** One case per stdin line: MODE TYPE B64TEXT.  Prints OK <value>, OK null, or EX <class>: <message>.
 *  number: CustomNumberEditor(type, true).setAsText, the editor a @PathVariable / @RequestParam of that
 *  wrapper type goes through; bool: CustomBooleanEditor(true), the editor of a @RequestParam Boolean; boolcs: the conversion service a bean
 *  field goes through; date: DateUtils.parseDate. */
public class ConvertOracle {
    private static final Map<String, Class<? extends Number>> TYPES = new HashMap<>();

    static {
        TYPES.put("Long", Long.class);
        TYPES.put("Integer", Integer.class);
        TYPES.put("BigDecimal", BigDecimal.class);
        TYPES.put("Double", Double.class);
        TYPES.put("Float", Float.class);
        TYPES.put("Short", Short.class);
        TYPES.put("Byte", Byte.class);
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            String[] field = line.split(" ", -1);
            try {
                if (field[0].equals("number")) {
                    CustomNumberEditor editor = new CustomNumberEditor(TYPES.get(field[1]), true);
                    editor.setAsText(text(field[2]));
                    Object value = editor.getValue();
                    out.println("OK " + (value == null ? "null" : value.toString()));
                } else if (field[0].equals("bool")) {
                    CustomBooleanEditor editor = new CustomBooleanEditor(true);
                    editor.setAsText(text(field[2]));
                    out.println("OK " + editor.getValue());
                } else if (field[0].equals("boolcs")) {
                    Boolean value = DefaultConversionService.getSharedInstance().convert(text(field[2]), Boolean.class);
                    out.println("OK " + value);
                } else if (field[0].equals("date")) {
                    Date value = DateUtils.parseDate(text(field[2]));
                    if (value == null) {
                        out.println("OK null");
                    } else {
                        SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss");
                        format.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
                        out.println("OK " + format.format(value));
                    }
                }
            } catch (Throwable e) {
                out.println("EX " + e.getClass().getName() + ": " + e.getMessage());
            }
        }
    }

    private static String text(String base64) {
        if (base64.equals("-")) {
            return "";
        }
        return new String(Base64.getDecoder().decode(base64), StandardCharsets.UTF_8);
    }
}
