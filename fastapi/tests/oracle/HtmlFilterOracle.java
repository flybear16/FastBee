import com.fastbee.common.utils.html.EscapeUtil;
import com.fastbee.common.utils.html.HTMLFilter;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** One case per stdin line: the input string, base64-encoded. MODE is filter | filterconf |
 *  escape | unescape: the result (or the thrown Throwable) prints as one "OK "/"ERR " line whose
 *  payload is the UTF-8 bytes base64-encoded; filterconf runs new HTMLFilter(conf) with the
 *  default whitelist, so its alwaysMakeTags defaults to true. The "main" mode prints the three
 *  lines of EscapeUtil.main once. */
public class HtmlFilterOracle {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String mode = args[0];
        if (mode.equals("main")) {
            String html = "<script>alert(1);</script>";
            String escape = EscapeUtil.escape(html);
            out.println("clean: " + EscapeUtil.clean(html));
            out.println("escape: " + escape);
            out.println("unescape: " + EscapeUtil.unescape(escape));
            return;
        }
        String line;
        while ((line = in.readLine()) != null) {
            String input = new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
            try {
                String result;
                if (mode.equals("filter")) result = new HTMLFilter().filter(input);
                else if (mode.equals("filterconf")) result = new HTMLFilter(conf()).filter(input);
                else if (mode.equals("escape")) result = EscapeUtil.escape(input);
                else result = EscapeUtil.unescape(input);
                out.println("OK " + Base64.getEncoder().encodeToString(result.getBytes(StandardCharsets.UTF_8)));
            } catch (Throwable e) {
                out.println("ERR " + Base64.getEncoder().encodeToString((e.getClass().getName() + ": " + e.getMessage()).getBytes(StandardCharsets.UTF_8)));
            }
        }
    }

    /** The no-argument constructor's whitelist as a conf map, without the booleans, so
     *  alwaysMakeTags takes the conf constructor's true default. */
    private static Map<String, Object> conf() {
        Map<String, Object> conf = new HashMap<>();
        Map<String, List<String>> allowed = new HashMap<>();
        List<String> aAtts = new ArrayList<>();
        aAtts.add("href");
        aAtts.add("target");
        allowed.put("a", aAtts);
        List<String> imgAtts = new ArrayList<>();
        imgAtts.add("src");
        imgAtts.add("width");
        imgAtts.add("height");
        imgAtts.add("alt");
        allowed.put("img", imgAtts);
        List<String> noAtts = new ArrayList<>();
        allowed.put("b", noAtts);
        allowed.put("strong", noAtts);
        allowed.put("i", noAtts);
        allowed.put("em", noAtts);
        conf.put("vAllowed", allowed);
        conf.put("vSelfClosingTags", new String[] {"img"});
        conf.put("vNeedClosingTags", new String[] {"a", "b", "strong", "i", "em"});
        conf.put("vDisallowed", new String[] {});
        conf.put("vAllowedProtocols", new String[] {"http", "mailto", "https"});
        conf.put("vProtocolAtts", new String[] {"src", "href"});
        conf.put("vRemoveBlanks", new String[] {"a", "b", "strong", "i", "em"});
        conf.put("vAllowedEntities", new String[] {"amp", "gt", "lt", "quot"});
        return conf;
    }
}
