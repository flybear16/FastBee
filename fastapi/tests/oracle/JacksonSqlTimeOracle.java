import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import org.springframework.http.converter.json.Jackson2ObjectMapperBuilder;

import java.time.LocalDateTime;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.TimeZone;

/** Jackson's text for the date and time classes the driver hands a Map result, with the backend's
 * mapper: Spring Boot's defaults (dates as text), the default zone, the modules on the classpath.
 * Each argument is "kind,value" and prints the JSON of {"v": value}. */
public class JacksonSqlTimeOracle {
    public static void main(String[] args) throws Exception {
        ObjectMapper mapper = Jackson2ObjectMapperBuilder.json()
                .timeZone(TimeZone.getTimeZone("Asia/Shanghai"))
                .featuresToDisable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS, SerializationFeature.WRITE_DURATIONS_AS_TIMESTAMPS)
                .build();
        for (String arg : args) {
            String[] p = arg.split(":", 2);
            Object value;
            if (p[0].equals("timestamp")) {
                value = new java.sql.Timestamp(Long.parseLong(p[1]));
            } else if (p[0].equals("time")) {
                value = new java.sql.Time(Long.parseLong(p[1]));
            } else if (p[0].equals("sqldate")) {
                value = new java.sql.Date(Long.parseLong(p[1]));
            } else if (p[0].equals("localDateTime")) {
                String[] f = p[1].split(",");
                value = LocalDateTime.of(Integer.parseInt(f[0]), Integer.parseInt(f[1]), Integer.parseInt(f[2]),
                        Integer.parseInt(f[3]), Integer.parseInt(f[4]), Integer.parseInt(f[5]), Integer.parseInt(f[6]));
            } else {
                value = new Date(Long.parseLong(p[1]));
            }
            Map<String, Object> map = new LinkedHashMap<>();
            map.put("v", value);
            System.out.println(mapper.writeValueAsString(map));
        }
    }
}
