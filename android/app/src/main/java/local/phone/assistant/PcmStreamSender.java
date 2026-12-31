package local.phone.assistant;

import java.io.ByteArrayOutputStream;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

/** Bounded capture-to-loopback queue. Retries retain block number and bytes. */
final class PcmStreamSender {
    private final ArrayBlockingQueue<byte[]> queue=new ArrayBlockingQueue<>(64);
    private final ByteArrayOutputStream pending=new ByteArrayOutputStream(6400);
    private final Thread thread;
    private volatile boolean cancelled,finished;
    private volatile Exception failure;
    private final byte[] end=new byte[0];
    private boolean sealed;
    PcmStreamSender(ApiClient api,String lease){
        thread=new Thread(()->{
            int sequence=0;
            try{
                while(!cancelled){
                    byte[] block=queue.poll(1,TimeUnit.SECONDS);
                    if(block==null)continue;if(block==end)break;
                    api.uploadPcmChunk(block,lease,sequence++);
                }
            }catch(Exception error){if(!cancelled)failure=error;}
            finally{finished=true;}
        },"pcm-chunk-upload");thread.start();
    }
    void add(byte[] block) throws Exception {
        if(cancelled||failure!=null)throw new Exception("分块传输失败，请返回重新录音",failure);
        pending.write(block,0,block.length);
        if(pending.size()>=6400)flush();
    }
    private void flush() throws Exception {
        if(pending.size()==0)return;
        byte[] block=pending.toByteArray();pending.reset();
        if(!queue.offer(block))throw new Exception("分块队列已满，已停止录音");
    }
    void finishAndWait() throws Exception {
        if(!sealed){flush();if(!queue.offer(end))throw new Exception("分块结束队列已满");sealed=true;}
        thread.join(12000);
        if(cancelled)throw new Exception("分块传输已取消");
        if(!finished){cancel();throw new Exception("分块传输超时，未提交录音");}
        if(failure!=null)throw new Exception("分块传输失败："+failure.getMessage(),failure);
    }
    boolean completed(){return sealed&&finished&&!cancelled&&failure==null;}
    void cancel(){cancelled=true;queue.clear();thread.interrupt();}
}
