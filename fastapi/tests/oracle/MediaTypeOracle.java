import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import javax.servlet.ServletContext;
import javax.servlet.http.HttpServletRequest;
import org.apache.catalina.core.StandardContext;
import org.springframework.boot.web.server.MimeMappings;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.converter.ResourceHttpMessageConverter;
import org.springframework.web.servlet.resource.ResourceHttpRequestHandler;

/** The Content-Type a static resource goes out with, over the backend's own jars.  Spring Boot's
 *  MimeMappings.DEFAULT sit on a Tomcat context the way TomcatServletWebServerFactory puts them;
 *  getMimeType here is ApplicationContext.getMimeType restated over that context (its own
 *  constructor needs a running context), read by ResourceHttpRequestHandler.getMediaType, and where
 *  that gives nothing ResourceHttpMessageConverter's default content type answers.  Each stdin
 *  line is a base64 file name; the answer is the base64 of the media type. */
public class MediaTypeOracle extends ResourceHttpMessageConverter {
    static class Handler extends ResourceHttpRequestHandler {
        MediaType type(HttpServletRequest request, Resource resource) {
            return getMediaType(request, resource);
        }
    }

    static Resource file(String name) {
        return new ByteArrayResource(new byte[0]) {
            @Override
            public String getFilename() {
                return name;
            }
        };
    }

    static String mimeType(StandardContext context, String file) {
        int dot = file.lastIndexOf('.');
        if (dot == -1) {
            return null;
        }
        String extension = file.substring(dot + 1);
        return extension.isEmpty() ? null : context.findMimeMapping(extension.toLowerCase(java.util.Locale.ENGLISH));
    }

    static HttpServletRequest request(StandardContext context) {
        ServletContext servletContext = (ServletContext) Proxy.newProxyInstance(MediaTypeOracle.class.getClassLoader(), new Class<?>[] {ServletContext.class},
            (proxy, method, args) -> {
                if (method.getName().equals("getMimeType")) {
                    return mimeType(context, (String) args[0]);
                }
                throw new UnsupportedOperationException(method.getName());
            });
        return (HttpServletRequest) Proxy.newProxyInstance(MediaTypeOracle.class.getClassLoader(), new Class<?>[] {HttpServletRequest.class},
            (proxy, method, args) -> {
                if (method.getName().equals("getServletContext")) {
                    return servletContext;
                }
                throw new UnsupportedOperationException(method.getName());
            });
    }

    public static void main(String[] args) throws Exception {
        StandardContext context = new StandardContext();
        for (MimeMappings.Mapping mapping : MimeMappings.DEFAULT) {
            context.addMimeMapping(mapping.getExtension(), mapping.getMimeType());
        }
        Handler handler = new Handler();
        handler.setServletContext(null);
        MediaTypeOracle converter = new MediaTypeOracle();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        java.io.PrintStream out = new java.io.PrintStream(System.out, true, "UTF-8");
        for (String line; (line = in.readLine()) != null; ) {
            String name = new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
            Resource resource = file(name);
            MediaType mediaType = handler.type(request(context), resource);
            if (mediaType == null) {
                mediaType = converter.defaultType(resource);
            }
            out.println(mediaType == null ? "null" : Base64.getEncoder().encodeToString(mediaType.toString().getBytes(StandardCharsets.US_ASCII)));
        }
    }

    MediaType defaultType(Resource resource) {
        return super.getDefaultContentType(resource);
    }
}
