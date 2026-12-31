package local.phone.assistant;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** Package existing microphone PCM bytes as WAV; never resample or synthesize. */
final class PcmWave {
    static void write(File file,byte[] pcm) throws IOException {
        if(pcm.length<8000||pcm.length>320000||(pcm.length&1)!=0)throw new IOException("录音长度无效");
        ByteBuffer header=ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        header.put(new byte[]{82,73,70,70}).putInt(36+pcm.length).put(new byte[]{87,65,86,69});
        header.put(new byte[]{102,109,116,32}).putInt(16).putShort((short)1).putShort((short)1);
        header.putInt(16000).putInt(32000).putShort((short)2).putShort((short)16);
        header.put(new byte[]{100,97,116,97}).putInt(pcm.length);
        try(FileOutputStream stream=new FileOutputStream(file)){stream.write(header.array());stream.write(pcm);}
    }
}
