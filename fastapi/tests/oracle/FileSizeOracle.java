import java.io.BufferedReader;
import java.io.InputStreamReader;

import com.fastbee.framework.web.domain.Server;

/** com.fastbee.framework.web.domain.Server.convertFileSize() on the byte counts stdin names, one
 *  per line.  Run with the backend's BOOT-INF/lib on the class path. */
public class FileSizeOracle {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        String line;
        Server server = new Server();
        while ((line = in.readLine()) != null) {
            if (!line.isEmpty()) {
                System.out.println(server.convertFileSize(Long.parseLong(line)));
            }
        }
    }
}
