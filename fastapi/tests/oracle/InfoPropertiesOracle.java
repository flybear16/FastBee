import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Properties;

import org.springframework.core.convert.converter.Converter;
import org.springframework.data.redis.connection.lettuce.LettuceConverters;

/** Parses INFO replies the way Spring Data Redis does for RedisConnection.info().  Each stdin line
 *  carries one reply as base64 (so its own line endings survive).  The Properties a reply becomes
 *  are printed as the count of its keys, then one key per line (base64: a key may hold a line
 *  break) in keySet() order, then the count again, then one key per line in stringPropertyNames()
 *  order.  A reply the converter refuses is printed as "!" and the exception.  Run with the
 *  backend's BOOT-INF/lib on the class path. */
public class InfoPropertiesOracle {
    public static void main(String[] args) throws Exception {
        Converter<String, Properties> converter = LettuceConverters.stringToProps();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) {
                continue;
            }
            String source = new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
            Properties props;
            try {
                props = converter.convert(source);
            } catch (RuntimeException e) {
                System.out.println("!" + e);
                continue;
            }
            System.out.println(props.size());
            for (Object key : props.keySet()) {
                System.out.println(encoded(key));
            }
            System.out.println(props.size());
            for (String key : props.stringPropertyNames()) {
                System.out.println(encoded(key));
            }
        }
    }

    private static String encoded(Object key) {
        return Base64.getEncoder().encodeToString(key.toString().getBytes(StandardCharsets.UTF_8));
    }
}
