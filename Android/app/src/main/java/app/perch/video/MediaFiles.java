package app.perch.video;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.ArrayList;

/** Content checks for publishing validated staged files and reopening MediaStore rows. */
final class MediaFiles {
    private MediaFiles() {}
    static final int HEADER_BYTES = 12;

    static String type(InputStream source) throws IOException {
        if (source == null) throw new IOException("Missing media");
        byte[] h = new byte[HEADER_BYTES];
        new DataInputStream(source).readFully(h);
        String header = new String(h, StandardCharsets.ISO_8859_1);
        if (header.startsWith("GIF89a") || header.startsWith("GIF87a")) return "image/gif";
        if (header.startsWith("RIFF") && header.endsWith("WEBP")) return "image/webp";
        if (header.startsWith("\u0089PNG\r\n\032\n")) return "image/png";
        if (header.startsWith("\u00ff\u00d8\u00ff")) return "image/jpeg";
        if (header.startsWith("ftyp", 4)) return "video/mp4";
        if (header.startsWith("PK\003\004")) return "application/zip";
        throw new IOException("Unsupported or damaged file");
    }

    static List<String> unique(Collection<String> values) throws IOException {
        List<String> result = new ArrayList<>(new LinkedHashSet<>(values));
        if (result.isEmpty() || result.contains(null) || result.contains("")) throw new IOException("Missing media");
        return result;
    }

    static String commonType(Collection<String> types) throws IOException {
        String mime = null;
        for (String type : types) {
            if (type == null) throw new IOException("Unknown file type");
            if (mime == null) mime = type;
            else if (!mime.equals(type))
                mime = mime.startsWith("image/") && type.startsWith("image/") ? "image/*" : "*/*";
        }
        if (mime == null) throw new IOException("No files selected");
        return mime;
    }

    static String archiveName(String displayName, java.util.Set<String> used) {
        String name = displayName.replaceAll("[\\\\/:\\p{Cntrl}]", "_").trim();
        if (name.isEmpty() || name.equals(".") || name.equals("..")) name = "Media";
        int split = name.lastIndexOf('.');
        if (split <= 0) split = name.length();
        String result = name;
        for (int i = 1; !used.add(result.toLowerCase(java.util.Locale.ROOT)); i++)
            result = name.substring(0, split) + " (" + i + ")" + name.substring(split);
        return result;
    }
}
