import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.PrintStream;
import java.lang.reflect.Field;
import java.text.DateFormatSymbols;
import java.util.Locale;
import java.util.TimeZone;

/** Prints the zone table SimpleDateFormat parses a "zzz" field against (Locale.US, as Jackson's
 *  StdDateFormat uses it) with every zone's transitions as sun.util.calendar.ZoneInfo keeps them.
 *  One tab-separated line per row: index, id, long standard, short standard, long daylight,
 *  short daylight, raw offset seconds, DST savings seconds, then "utcMillis:offsetSeconds:
 *  savingSeconds" triples, the offset a zone switches to and the daylight saving inside it.
 *  tools/gen_tztable.py turns the output into fastbee/web/tztable.py. */
public class ZoneTableDump {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        Class<?> zoneInfo = Class.forName("sun.util.calendar.ZoneInfo");
        Field transitionsField = zoneInfo.getDeclaredField("transitions");
        Field offsetsField = zoneInfo.getDeclaredField("offsets");
        Field rawOffsetDiffField = zoneInfo.getDeclaredField("rawOffsetDiff");
        transitionsField.setAccessible(true);
        offsetsField.setAccessible(true);
        rawOffsetDiffField.setAccessible(true);

        String[][] rows = DateFormatSymbols.getInstance(Locale.US).getZoneStrings();
        for (int i = 0; i < rows.length; i++) {
            TimeZone zone = TimeZone.getTimeZone(rows[i][0]);
            out.print(i + "\t" + String.join("\t", rows[i]) + "\t" + zone.getRawOffset() / 1000 + "\t" + zone.getDSTSavings() / 1000);
            if (zoneInfo.isInstance(zone)) {
                long[] transitions = (long[]) transitionsField.get(zone);
                int[] offsets = (int[]) offsetsField.get(zone);
                int diff = (int) rawOffsetDiffField.get(zone);
                if (transitions != null) {
                    for (long entry : transitions) {
                        long utc = entry >> 12;  // TRANSITION_NSHIFT
                        int saving = (int) ((entry >>> 4) & 0xF);  // DST_NSHIFT: the index of the saving, 0 for none
                        out.print("\t" + utc + ":" + (offsets[(int) (entry & 0xF)] + diff) / 1000 + ":" + (saving == 0 ? 0 : offsets[saving] / 1000));
                    }
                }
            }
            out.println();
        }
    }
}
