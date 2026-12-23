import org.springframework.boot.web.server.MimeMappings;

/** Prints Spring Boot's default MIME mappings, the table TomcatServletWebServerFactory puts on the
 * servlet context one addMimeMapping at a time; the embedded Tomcat's own MimeTypeMappings.properties
 * is never loaded (only Tomcat.addWebapp reads it, which Boot does not call).  One "extension=mime
 * type" per line, in the table's order. */
public class MimeMappingsDump {
    public static void main(String[] args) {
        for (MimeMappings.Mapping mapping : MimeMappings.DEFAULT) {
            System.out.println(mapping.getExtension() + "=" + mapping.getMimeType());
        }
    }
}
