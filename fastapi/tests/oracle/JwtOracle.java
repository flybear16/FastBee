import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.SignatureAlgorithm;
import io.jsonwebtoken.impl.TextCodec;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

/**
 * JJWT 0.9.1, the library TokenService uses.
 *
 * <pre>
 *   key               stdin: secrets      -> length and hex of TextCodec.BASE64.decode(secret), or the exception
 *   sign              stdin: secret TAB uuid TAB username -> the token TokenService.createToken builds
 *   verify SECRET     stdin: tokens       -> the claims as Jackson prints them, or the exception
 * </pre>
 */
public class JwtOracle {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(System.out, true, "UTF-8");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        if (args[0].equals("key")) {
            for (String line; (line = in.readLine()) != null; ) {
                try {
                    byte[] key = TextCodec.BASE64.decode(line);
                    out.println(key.length + " " + hex(key));
                } catch (RuntimeException e) {
                    out.println("!" + e.getClass().getName() + ": " + e.getMessage());
                }
            }
        } else if (args[0].equals("sign")) {
            for (String line; (line = in.readLine()) != null; ) {
                String[] parts = line.split("\t", -1);
                Map<String, Object> claims = new HashMap<>();
                claims.put("login_user_key", parts[1]);
                claims.put("sub", parts[2]);
                try {
                    out.println(Jwts.builder().setClaims(claims).signWith(SignatureAlgorithm.HS512, parts[0]).compact());
                } catch (RuntimeException e) {
                    out.println("!" + e.getClass().getSimpleName() + ": " + e.getMessage());
                }
            }
        } else if (args[0].equals("verify")) {
            for (String line; (line = in.readLine()) != null; ) {
                try {
                    out.println(printable(String.valueOf(Jwts.parser().setSigningKey(args[1]).parseClaimsJws(line).getBody())));
                } catch (RuntimeException e) {
                    out.println("!" + e.getClass().getSimpleName() + ": " + printable(String.valueOf(e.getMessage())));
                }
            }
        }
    }

    /** Decoded garbage may hold line breaks: every character outside printable ASCII becomes \\uXXXX. */
    private static String printable(String text) {
        StringBuilder sb = new StringBuilder();
        for (char c : text.toCharArray()) {
            if (c >= 0x20 && c != 0x7f) sb.append(c);
            else sb.append(String.format("\\u%04x", (int) c));
        }
        return sb.toString();
    }

    private static String hex(byte[] bytes) {
        StringBuilder sb = new StringBuilder();
        for (byte b : bytes) sb.append(String.format("%02x", b));
        return sb.toString();
    }
}
