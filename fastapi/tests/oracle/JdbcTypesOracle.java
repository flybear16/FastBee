import java.math.BigDecimal;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.ResultSetMetaData;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.LocalDateTime;

/**
 * Connector/J 8.0.33 reading every column type of the MySQL server with every getter, so the
 * Python engine's value conversion can be compared with it (tests/test_jdbc_types_oracle.py).
 *
 * <pre>
 *   JdbcTypesOracle URL USER PASSWORD   one line per column and getter: row|label|type|getter|OK:text or ERR:sqlstate
 * </pre>
 * The table is temporary: it lives and dies with the connection.
 */
public class JdbcTypesOracle {
    static final String[] COLUMNS = {"c_tinyint", "c_tinyint1", "c_smallint", "c_mediumint", "c_int", "c_bigint", "c_bigint_u", "c_decimal", "c_float",
        "c_double", "c_bit1", "c_bit8", "c_char", "c_varchar", "c_text", "c_json", "c_date", "c_datetime", "c_datetime3", "c_timestamp", "c_time",
        "c_binary", "c_varbinary", "c_blob"};
    static final String[][] GETTERS = {{"getString", "String"}, {"getInt", "int"}, {"getLong", "long"}, {"getDouble", "double"}, {"getFloat", "float"},
        {"getBoolean", "boolean"}, {"getBigDecimal", "BigDecimal"}, {"getTimestamp", "Timestamp"}, {"getDate", "java.sql.Date"},
        {"getObjectLocalDateTime", "LocalDateTime"}, {"getBytes", "byte[]"}, {"getObject", "Object"}};

    public static void main(String[] args) throws Exception {
        System.setOut(new java.io.PrintStream(new java.io.FileOutputStream(java.io.FileDescriptor.out), true, "UTF-8"));
        try (Connection conn = DriverManager.getConnection(args[0], args[1], args[2])) {
            conn.createStatement().execute("CREATE TEMPORARY TABLE jdbc_types_probe (c_tinyint TINYINT, c_tinyint1 TINYINT(1), c_smallint SMALLINT, "
                + "c_mediumint MEDIUMINT, c_int INT, c_bigint BIGINT, c_bigint_u BIGINT UNSIGNED, c_decimal DECIMAL(10,2), c_float FLOAT, c_double DOUBLE, "
                + "c_bit1 BIT(1), c_bit8 BIT(8), c_char CHAR(5), c_varchar VARCHAR(20), c_text TEXT, c_json JSON, c_date DATE, c_datetime DATETIME, "
                + "c_datetime3 DATETIME(3), c_timestamp TIMESTAMP NULL DEFAULT NULL, c_time TIME, c_binary BINARY(3), c_varbinary VARBINARY(8), c_blob BLOB)");
            insert(conn, "1, 1, 1, 1, 1, 1, 1, 1.50, 1.5, 1.5, b'1', b'10101010', '1', '1', '1', '{\"a\": 1}', '2021-12-15', '2021-12-15 21:36:18', "
                + "'2021-12-15 21:36:18.123', '2021-12-15 21:36:18', '21:36:18', x'414243', x'414243', x'414243'");
            insert(conn, "0, 0, 0, 0, 0, 0, 0, 0.00, 0.0, 0.0, b'0', b'0', '0', '0', '0', '{}', '1000-01-01', '1000-01-01 00:00:00', "
                + "'1000-01-01 00:00:00.0', '1971-01-01 00:00:00', '00:00:00', x'00', x'00', x''");
            insert(conn, "2, 2, 2, 2, 2, 2, 2, 2.25, 2.5, 2.5, b'1', b'11111111', '12', '12', '12', '[1, 2]', '2021-01-02', '2021-01-02 03:04:05', "
                + "'2021-01-02 03:04:05.5', '2038-01-01 03:14:07', '838:59:59', x'4142', x'4142', x'4142'");
            insert(conn, "-1, -1, -1, -1, -1, -1, 1, -1.50, -1.5, -1.5, b'1', b'11111111', '-5', '-5', '-5', '\"s\"', '0042-01-01', '0042-01-01 00:00:00', "
                + "'0042-01-01 00:00:00.007', '2038-01-19 03:14:07', '-01:00:00', x'ffffff', x'414243ff', x'4142'");
            insert(conn, "127, 127, 32767, 8388607, 2147483647, 9223372036854775807, 18446744073709551615, 99999999.99, 3.402823e38, 1.7976931348623157e308, "
                + "b'1', b'11111111', '12345', '12345678901234567890', '1e3', 'null', '9999-12-31', '9999-12-31 23:59:59', '9999-12-31 23:59:59.999', "
                + "'2038-01-19 03:14:07', '23:59:59', x'414243', x'414243', x'414243'");
            insert(conn, "-128, -128, -32768, -8388608, -2147483648, -9223372036854775808, 0, -99999999.99, 1.175494351e-38, 2.2250738585072014e-308, b'0', b'0', 'abc', '中', "
                + "'true', '\"\"', '0001-01-01', '0001-01-01 00:00:00', '0001-01-01 00:00:00.001', '1971-01-01 00:00:01', '01:00:00', x'00', x'4142', x'e4b8ad'");
            insert(conn, "0, 1, 0, 0, 0, 0, 0, 0.10, 0.1, 0.1, b'1', b'0', '', ' 7 ', '12.50', '1', '2021-02-28', '2021-02-28 23:59:59', "
                + "'2021-02-28 23:59:59.999', '2021-02-28 23:59:59', '12:00:00.5', x'414243', x'4142', x'e4b8ad'");
            insert(conn, "NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL");
            String tail = "'2021-06-01', '2021-06-01 12:00:00', '2021-06-01 12:00:00.0', '2021-06-01 12:00:00', '12:00:00', x'414243', x'414243', x'414243'";
            insert(conn, "-2, -2, -2, -2, -2, -2, 2, -0.50, -0.5, -0.5, b'0', b'0', 'yes', ' 1', '2', 'true', " + tail);
            insert(conn, "-3, -3, -3, -3, -3, -3, 3, -2.50, -2.5, -2.5, b'0', b'0', '-2', '01', 'off', 'false', " + tail);
            insert(conn, "-127, -127, -127, -127, -127, -127, 7, -0.00, -0.0, -0.0, b'0', b'0', 'Y', 't', '0.0', '1', " + tail);
            insert(conn, "100, 100, 100, 100, 100, 100, 9, 0.05, 0.3, 0.3, b'1', b'0', 'TRUE', 'n', '0x10', '2', " + tail);
            insert(conn, "-4, -4, -4, -4, -4, -4, 4, 1.00, 1.0e0, 1.0e0, b'1', b'10000001', 'On', 'f', '1e2', '\"a\"', " + tail);
            insert(conn, "-5, -5, -5, -5, -5, -5, 5, 12.34, 1.0e20, 1.0e20, b'0', b'0', '2', 'x', 'true ', '1.0', " + tail);
            try (PreparedStatement statement = conn.prepareStatement("SELECT * FROM jdbc_types_probe")) {
                ResultSet rs = statement.executeQuery();
                ResultSetMetaData meta = rs.getMetaData();
                int row = 0;
                while (rs.next()) {
                    row++;
                    for (int column = 1; column <= meta.getColumnCount(); column++) {
                        for (String[] getter : GETTERS) {
                            System.out.println(row + "|" + meta.getColumnLabel(column) + "|" + meta.getColumnTypeName(column) + "|" + getter[0] + "|" + read(rs, column, getter[0]));
                        }
                    }
                }
            }
        }
    }

    static void insert(Connection conn, String values) throws SQLException {
        conn.createStatement().execute("INSERT INTO jdbc_types_probe VALUES (" + values + ")");
    }

    static String read(ResultSet rs, int column, String getter) {
        try {
            Object value;
            switch (getter) {
                case "getString": value = rs.getString(column); break;
                case "getInt": value = rs.getInt(column); break;
                case "getLong": value = rs.getLong(column); break;
                case "getDouble": value = rs.getDouble(column); break;
                case "getFloat": value = rs.getFloat(column); break;
                case "getBoolean": value = rs.getBoolean(column); break;
                case "getBigDecimal": value = rs.getBigDecimal(column); break;
                case "getTimestamp": {
                    Timestamp timestamp = rs.getTimestamp(column);
                    value = timestamp == null ? null : timestamp.toLocalDateTime();
                    break;
                }
                case "getDate": {
                    java.sql.Date date = rs.getDate(column);
                    value = date == null ? null : date.toLocalDate();
                    break;
                }
                case "getObjectLocalDateTime": value = rs.getObject(column, LocalDateTime.class); break;
                case "getObject": {
                    value = rs.getObject(column);
                    if (value != null) {
                        if (value instanceof byte[]) {
                            byte[] bytes = (byte[]) value;
                            StringBuilder hex = new StringBuilder("[B:");
                            for (byte b : bytes) hex.append(String.format("%02x", b & 0xff));
                            return "OK:" + hex;
                        }
                        if (value instanceof Timestamp) {
                            return "OK:Timestamp:" + value;
                        }
                        if (value instanceof java.sql.Time) {
                            return "OK:Time:" + ((java.sql.Time) value).toLocalTime();
                        }
                        if (value instanceof java.sql.Date) {
                            return "OK:Date:" + ((java.sql.Date) value).toLocalDate();
                        }
                        return "OK:" + value.getClass().getName() + ":" + text(value);
                    }
                    break;
                }
                case "getBytes": {
                    byte[] bytes = rs.getBytes(column);
                    if (bytes == null) { value = null; } else {
                        StringBuilder hex = new StringBuilder();
                        for (byte b : bytes) hex.append(String.format("%02x", b & 0xff));
                        value = hex.toString();
                    }
                    break;
                }
                default: throw new IllegalArgumentException(getter);
            }
            return "OK:" + text(value);
        } catch (SQLException error) {
            return "ERR:" + error.getSQLState();
        } catch (RuntimeException error) {
            return "ERR:" + error.getClass().getSimpleName();
        }
    }

    /** The value as text, the way the Python side prints it too: escapes for what is not printable ASCII. */
    static String text(Object value) {
        if (value == null) { return "null"; }
        if (value instanceof Double || value instanceof Float) { return value.toString(); }
        if (value instanceof LocalDateTime || value instanceof java.time.LocalDate || value instanceof BigDecimal || value instanceof Boolean || value instanceof Number) {
            return value.toString();
        }
        StringBuilder out = new StringBuilder();
        for (char c : value.toString().toCharArray()) {
            if (c == '\\') { out.append("\\\\"); }
            else if (c < 0x20 || c > 0x7e) { out.append(String.format("\\u%04x", (int) c)); }
            else { out.append(c); }
        }
        return out.toString();
    }
}
