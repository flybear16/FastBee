import java.text.SimpleDateFormat;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.*;

/** Prints Java's own text for the values Jackson would write, so the Python port can be compared. */
public class JacksonOracle {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("float")) {
            // a FLOAT column widened to a double by the driver, printed as Java prints the float
            for (int i = 1; i < args.length; i++) System.out.println(Float.toString((float) Double.parseDouble(args[i])));
        } else if (mode.equals("double")) {
            for (int i = 1; i < args.length; i++) System.out.println(Double.toString(Double.parseDouble(args[i])));
        } else if (mode.equals("exact")) {
            for (int i = 1; i < args.length; i++) System.out.println(new java.math.BigDecimal(Double.parseDouble(args[i])).toString());
        } else if (mode.equals("zone")) {
            // args[1] is a zone id, each further arg an instant in epoch millis: its offset in
            // seconds, then whether it is in daylight saving time
            TimeZone tz = TimeZone.getTimeZone(args[1]);
            for (int i = 2; i < args.length; i++) {
                long ms = Long.parseLong(args[i]);
                System.out.println(tz.getOffset(ms) / 1000 + " " + tz.inDaylightTime(new Date(ms)));
            }
        } else if (mode.equals("wall")) {
            // args[1] is a zone id, each further arg a wall clock year,month,day,hour,minute,second:
            // ZoneInfo.getOffsetsByWall for it in seconds, the rule GregorianCalendar turns fields by
            TimeZone tz = TimeZone.getTimeZone(args[1]);
            java.lang.reflect.Method byWall = Class.forName("sun.util.calendar.ZoneInfo").getMethod("getOffsetsByWall", long.class, int[].class);
            Calendar utc = new GregorianCalendar(TimeZone.getTimeZone("UTC"), Locale.US);
            for (int i = 2; i < args.length; i++) {
                String[] f = args[i].split(",");
                utc.clear();
                utc.set(Integer.parseInt(f[0]), Integer.parseInt(f[1]) - 1, Integer.parseInt(f[2]),
                        Integer.parseInt(f[3]), Integer.parseInt(f[4]), Integer.parseInt(f[5]));
                int[] offsets = new int[2];
                byWall.invoke(tz, utc.getTimeInMillis(), offsets);
                System.out.println((offsets[0] + offsets[1]) / 1000);
            }
        } else if (mode.equals("hash")) {
            // each arg is type:value: the value's hashCode
            for (int i = 1; i < args.length; i++) {
                Object value = valueOf(args[i]);
                System.out.println(value == null ? 0 : value.hashCode());
            }
        } else if (mode.equals("setorder")) {
            // each arg is type:value: the positions of the values in the iteration order of the
            // HashSet they are added to in turn
            List<Object> values = new ArrayList<>();
            Set<Object> set = new HashSet<>();
            for (int i = 1; i < args.length; i++) {
                values.add(valueOf(args[i]));
                set.add(values.get(values.size() - 1));
            }
            StringJoiner order = new StringJoiner(",");
            for (Object value : set) order.add(String.valueOf(values.indexOf(value)));
            System.out.println(order);
        } else if (mode.equals("hashmap")) {
            // each arg is a comma-separated key list
            for (int i = 1; i < args.length; i++) {
                HashMap<String, Object> m = new HashMap<>();
                for (String k : args[i].split(",")) m.put(k, null);
                System.out.println(String.join(",", m.keySet()));
            }
        } else if (mode.equals("date")) {
            SimpleDateFormat f = new SimpleDateFormat(args[1]);
            f.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
            for (int i = 2; i < args.length; i++) System.out.println(f.format(new Date(Long.parseLong(args[i]))));
        } else if (mode.equals("localDateTime")) {
            // each arg is year,month,day,hour,minute,second,nano: LocalDateTimeSerializer's default
            // text, the ISO_LOCAL_DATE_TIME format
            for (int i = 1; i < args.length; i++) {
                String[] p = args[i].split(",");
                LocalDateTime value = LocalDateTime.of(Integer.parseInt(p[0]), Integer.parseInt(p[1]), Integer.parseInt(p[2]),
                        Integer.parseInt(p[3]), Integer.parseInt(p[4]), Integer.parseInt(p[5]), Integer.parseInt(p[6]));
                System.out.println(value.format(DateTimeFormatter.ISO_LOCAL_DATE_TIME));
            }
        }
    }

    /** "type:value" as the value: a null, long, double, float, boolean, BigDecimal or String. */
    private static Object valueOf(String arg) {
        String[] p = arg.split(":", 2);
        switch (p[0]) {
            case "null": return null;
            case "long": return Long.parseLong(p[1]);
            case "double": return Double.parseDouble(p[1]);
            case "float": return Float.parseFloat(p[1]);
            case "boolean": return Boolean.parseBoolean(p[1]);
            case "decimal": return new java.math.BigDecimal(p[1]);
            default: return p[1].replace("\\n", "\n");
        }
    }
}
