import java.io.File;
import java.net.InetAddress;
import java.util.Arrays;
import java.util.Properties;

import oshi.SystemInfo;
import oshi.hardware.CentralProcessor;
import oshi.hardware.GlobalMemory;
import oshi.hardware.HardwareAbstractionLayer;
import oshi.software.os.OSFileStore;
import oshi.software.os.OperatingSystem;
import oshi.util.Util;

/** Reads the host the way com.fastbee.framework.web.domain.Server.copyTo() does, through the OSHI
 *  the backend ships with, and prints every raw number the Java backend turns into its JSON.
 *  One "name=value" per line; the two tick arrays are printed before and after the same second of
 *  waiting.  Compile and run with the backend's BOOT-INF/lib on the class path. */
public class ServerOracle {
    public static void main(String[] args) throws Exception {
        SystemInfo si = new SystemInfo();
        HardwareAbstractionLayer hal = si.getHardware();
        CentralProcessor processor = hal.getProcessor();
        long[] prevTicks = processor.getSystemCpuLoadTicks();
        Util.sleep(1000);
        long[] ticks = processor.getSystemCpuLoadTicks();
        System.out.println("prevTicks=" + Arrays.toString(prevTicks));
        System.out.println("ticks=" + Arrays.toString(ticks));
        System.out.println("cpuNum=" + processor.getLogicalProcessorCount());
        GlobalMemory memory = hal.getMemory();
        System.out.println("memTotal=" + memory.getTotal());
        System.out.println("memAvailable=" + memory.getAvailable());
        OperatingSystem os = si.getOperatingSystem();
        for (OSFileStore fs : os.getFileSystem().getFileStores()) {
            System.out.println("fs=" + fs.getMount() + "|" + fs.getType() + "|" + fs.getName() + "|" + fs.getUsableSpace()
                    + "|" + fs.getTotalSpace());
        }
        Properties props = System.getProperties();
        System.out.println("hostName=" + InetAddress.getLocalHost().getHostName());
        System.out.println("hostIp=" + InetAddress.getLocalHost().getHostAddress());
        System.out.println("os.name=" + props.getProperty("os.name"));
        System.out.println("os.arch=" + props.getProperty("os.arch"));
        System.out.println("user.dir=" + props.getProperty("user.dir"));
        System.out.println("totalSpace=" + new File("/").getTotalSpace());
        System.out.println("usableSpace=" + new File("/").getUsableSpace());
    }
}
