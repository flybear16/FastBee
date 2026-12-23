import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Base64;
import org.apache.catalina.connector.Connector;
import org.apache.catalina.connector.Request;
import org.apache.catalina.connector.Response;

/** org.apache.catalina.connector.Response.toAbsolute over tomcat-embed-core 9.0.102: the Location
 *  header sendRedirect writes for a location that is not absolute yet.  Each stdin line is
 *  scheme TAB host TAB port TAB decodedRequestURI TAB location, every field "-" for null or base64;
 *  the answer is the base64 of the header, or "!<exception class>" when it is refused. */
public class RedirectOracle extends Response {
    public String absolute(String location) {
        return toAbsolute(location);
    }

    static String decode(String arg) {
        if (arg.equals("-")) {
            return null;
        }
        return new String(Base64.getDecoder().decode(arg), java.nio.charset.StandardCharsets.UTF_8);
    }

    static void describe(Request request, String scheme, String host, int port, String uri) {
        org.apache.coyote.Request coyote = new org.apache.coyote.Request();
        request.setCoyoteRequest(coyote);
        coyote.scheme().setString(scheme);
        coyote.serverName().setString(host);
        coyote.setServerPort(port);
        coyote.decodedURI().setString(uri);
    }

    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        for (String line; (line = in.readLine()) != null; ) {
            String[] parts = line.split("\t", -1);
            RedirectOracle response = new RedirectOracle();
            Request request = new Request(new Connector());
            describe(request, decode(parts[0]), decode(parts[1]), Integer.parseInt(parts[2]), decode(parts[3]));
            response.setRequest(request);
            try {
                String out = response.absolute(decode(parts[4]));
                System.out.println(out == null ? "null" : Base64.getEncoder().encodeToString(out.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
            } catch (RuntimeException failure) {
                System.out.println("!" + failure.getClass().getName());
            }
        }
    }
}
