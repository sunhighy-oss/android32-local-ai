package local.phone.assistant;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.AssetFileDescriptor;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.SystemClock;
import android.widget.*;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.util.UUID;
import org.json.JSONObject;

/** Foreground, bounded PCM capture. Microphone is released before any upload. */
public final class PcmCaptureActivity extends Activity {
    private final Handler handler=new Handler();
    private volatile boolean cancelled,stopRequested,captureActive;
    private volatile long deadline=Long.MAX_VALUE,started,firstPcm,windowOpened,captureEnded,captureEndedUnix,startCueMs;
    private volatile String source="VOICE_RECOGNITION";
    private volatile String cancelReason="用户取消";
    private volatile AudioRecord recorder;
    private boolean finished,uploading,startCueOk,stopCueOk;
    private long stopCueMs;
    private MediaPlayer cue;
    private TextView status;
    private Button stop,retry;
    private File audioFile;
    private String lease;
    private ApiClient api;
    private boolean autoStop,streaming;
    private volatile PcmStreamSender streamSender;
    private volatile String stopReason="window_timeout";
    private final PcmEndpoint endpoint=new PcmEndpoint();

    @Override public void onCreate(Bundle state){
        super.onCreate(state);setResult(RESULT_CANCELED);
        lease=getIntent().getStringExtra("lease");api=new ApiClient(getIntent().getIntExtra("port",18765));
        autoStop=getIntent().getBooleanExtra("auto_stop",false);streaming=getIntent().getBooleanExtra("streaming",false);
        LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(24,24,24,24);
        TextView title=new TextView(this);title.setText(streaming?"PCM边录边识别 · Vosk核对":"原生PCM录音 · Vosk核对");title.setTextSize(22);page.addView(title);
        TextView note=new TextView(this);note.setText(autoStop?"单响后说话；检测到声音后安静约1.2秒自动结束，最长6秒。双响表示录音结束。文字先核对。":"单响后说话，最多6秒；双响表示录音结束。识别文字先核对，不自动执行。");page.addView(note);
        status=new TextView(this);status.setTextSize(20);status.setText("正在准备麦克风，请等待提示音…");page.addView(status);
        stop=new Button(this);stop.setText("说完了，提前结束");stop.setEnabled(false);stop.setOnClickListener(v->{stopReason="manual";stopRequested=true;stop.setEnabled(false);status.setText("正在结束录音…");});page.addView(stop);
        retry=new Button(this);retry.setText("重试上传已有录音");retry.setVisibility(android.view.View.GONE);retry.setOnClickListener(v->upload());page.addView(retry);
        Button cancel=new Button(this);cancel.setText("取消并返回");cancel.setOnClickListener(v->cancelCapture());page.addView(cancel);setContentView(page);
        getSharedPreferences("pcm_capture_diagnostic",MODE_PRIVATE).edit().clear().putString("phase","preparing").putLong("client_started_ms",getIntent().getLongExtra("client_started_ms",SystemClock.elapsedRealtime())).apply();
        if(lease==null||!lease.matches("[0-9a-f]{32}")){failure("会话无效，请返回重新录音");return;}
        if(Build.VERSION.SDK_INT>=23&&checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){failure("没有麦克风权限");return;}
        handler.post(()->{if(!finished&&!cancelled)new Thread(this::capture,"pcm-capture").start();});
    }
    private AudioRecord create(int audioSource,int buffer){
        AudioRecord value=new AudioRecord(audioSource,16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,buffer);
        if(value.getState()!=AudioRecord.STATE_INITIALIZED){value.release();return null;}
        return value;
    }
    private void capture(){
        captureActive=true;started=SystemClock.elapsedRealtime();ByteArrayOutputStream bytes=new ByteArrayOutputStream(240000);
        String error=null;
        try{
            if(cancelled)throw new Exception(cancelReason);
            if(streaming)streamSender=new PcmStreamSender(api,lease);
            int minimum=AudioRecord.getMinBufferSize(16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT);
            if(minimum<=0)throw new Exception("此设备不支持16kHz单声道PCM，请使用原录音入口");
            int buffer=Math.max(minimum,32000);
            try{recorder=create(MediaRecorder.AudioSource.VOICE_RECOGNITION,buffer);}catch(IllegalArgumentException unsupported){recorder=null;}
            if(recorder==null){source="MIC";recorder=create(MediaRecorder.AudioSource.MIC,buffer);}
            if(recorder==null)throw new Exception("麦克风初始化失败");
            if(cancelled)throw new Exception(cancelReason);
            if(recorder.getSampleRate()!=16000||recorder.getChannelCount()!=1||recorder.getAudioFormat()!=AudioFormat.ENCODING_PCM_16BIT)throw new Exception("设备实际PCM格式与请求不一致，未继续录音");
            recorder.startRecording();if(recorder.getRecordingState()!=AudioRecord.RECORDSTATE_RECORDING)throw new Exception("麦克风未进入录音状态");
            short[] samples=new short[320];
            while(!cancelled&&!stopRequested&&SystemClock.elapsedRealtime()<deadline){
                if(SystemClock.elapsedRealtime()-started>12000)throw new Exception("PCM录音超时，已停止");
                int count=recorder.read(samples,0,samples.length);
                if(count<=0){if(cancelled)break;throw new Exception("读取麦克风失败："+count);}
                if(firstPcm==0){firstPcm=SystemClock.elapsedRealtime();handler.post(this::ready);}
                byte[] block=new byte[count*2];
                for(int i=0;i<count;i++){block[i*2]=(byte)(samples[i]&255);block[i*2+1]=(byte)((samples[i]>>8)&255);}
                bytes.write(block,0,block.length);if(streamSender!=null)streamSender.add(block);
                if(autoStop&&windowOpened>0&&SystemClock.elapsedRealtime()>=windowOpened&&endpoint.accept(samples,count)){
                    stopReason="silence";break;
                }
                if(bytes.size()>320000)throw new Exception("录音超过10秒上限");
                if(deadline==Long.MAX_VALUE&&SystemClock.elapsedRealtime()-firstPcm>4000)throw new Exception("开始提示音未完成，已停止录音");
            }
            if(cancelled)throw new Exception(cancelReason);
        }catch(Exception problem){error=problem.getMessage();}
        finally{
            AudioRecord current=recorder;recorder=null;
            if(current!=null){try{if(current.getRecordingState()==AudioRecord.RECORDSTATE_RECORDING)current.stop();}catch(RuntimeException ignored){}try{current.release();}catch(RuntimeException ignored){}}
            captureEnded=SystemClock.elapsedRealtime();captureEndedUnix=System.currentTimeMillis();captureActive=false;
        }
        if(error!=null){if(streamSender!=null)streamSender.cancel();final String detail=error;handler.post(()->failure(detail));return;}
        try{
            audioFile=new File(getCacheDir(),"pcm-"+UUID.randomUUID()+".wav");PcmWave.write(audioFile,bytes.toByteArray());
            handler.post(()->{if(finished){if(audioFile!=null)audioFile.delete();return;}if(cancelled){failure("用户取消");return;}stop.setEnabled(false);status.setText("录音已结束，麦克风已释放…");long before=SystemClock.elapsedRealtime();playCue("record-stop.wav",()->{stopCueOk=true;stopCueMs=SystemClock.elapsedRealtime()-before;upload();},()->{stopCueMs=SystemClock.elapsedRealtime()-before;status.setText("录音已结束，结束提示音未完成；正在上传");upload();});});
        }catch(Exception problem){handler.post(()->failure(problem.getMessage()));}
    }
    private void ready(){
        if(cancelled||finished||!captureActive)return;
        long before=SystemClock.elapsedRealtime();
        playCue("record-start.wav",()->{if(cancelled||!captureActive)return;startCueOk=true;startCueMs=SystemClock.elapsedRealtime()-before;windowOpened=SystemClock.elapsedRealtime();deadline=windowOpened+6000;stop.setEnabled(true);status.setText(autoStop?"请说话 · 停顿约1.2秒自动结束（最长6秒）":"请说话 · 正在录音（最多6秒）");},()->{cancelReason="开始提示音播放失败";cancelled=true;stopRecorder();status.setText("开始提示音失败，已取消本次录音");});
    }
    private void releaseCue(){MediaPlayer current=cue;cue=null;if(current!=null){try{current.release();}catch(RuntimeException ignored){}}}
    private void playCue(String name,Runnable complete,Runnable error){
        releaseCue();MediaPlayer player=new MediaPlayer();cue=player;
        try{
            player.setAudioStreamType(AudioManager.STREAM_MUSIC);
            try(AssetFileDescriptor asset=getAssets().openFd("audio/"+name)){player.setDataSource(asset.getFileDescriptor(),asset.getStartOffset(),asset.getLength());}
            player.setOnCompletionListener(p->{if(cue==p){releaseCue();complete.run();}});
            player.setOnErrorListener((p,what,extra)->{if(cue==p){releaseCue();error.run();}return true;});
            player.prepare();
            if(cancelled||(name.equals("record-start.wav")&&!captureActive)){releaseCue();error.run();return;}
            player.start();handler.postDelayed(()->{if(cue==player){releaseCue();error.run();}},3000);
        }catch(Exception problem){releaseCue();error.run();}
    }
    private JSONObject metrics(){
        JSONObject value=new JSONObject();try{
            value.put("session_ms",captureEnded-started+stopCueMs);value.put("ready_ms",firstPcm-started);
            value.put("speech_window_ms",Math.max(0,captureEnded-windowOpened));value.put("start_cue_ms",startCueMs);value.put("stop_cue_ms",stopCueMs);
            value.put("capture_ended_unix_ms",captureEndedUnix);value.put("streaming_enabled",streaming);value.put("auto_stop_enabled",autoStop);value.put("speech_detected",endpoint.speechDetected());value.put("endpoint_threshold_rms",endpoint.thresholdRms());value.put("stop_reason",stopReason);
            value.put("source",source);value.put("start_cue_ok",startCueOk);value.put("stop_cue_ok",stopCueOk);
        }catch(Exception ignored){}return value;
    }
    private void upload(){
        if(finished||uploading)return;if(cancelled){failure("用户取消");return;}
        uploading=true;retry.setVisibility(android.view.View.GONE);status.setText("录音已停止，正在提交离线识别…");
        JSONObject info=metrics();long before=SystemClock.elapsedRealtime();
        new Thread(()->{
            try{
                if(streamSender!=null)streamSender.finishAndWait();
                JSONObject result=api.uploadPcm(audioFile,lease,info);
                handler.post(()->{uploading=false;if(finished){if(audioFile!=null)audioFile.delete();return;}finished=true;
                    getSharedPreferences("pcm_capture_diagnostic",MODE_PRIVATE).edit().putString("phase","queued").putString("task_id",result.optString("id")).putString("capture_metrics",info.toString()).putLong("upload_ms",SystemClock.elapsedRealtime()-before).apply();
                    if(audioFile!=null)audioFile.delete();setResult(RESULT_OK,new Intent().putExtra("lease",lease).putExtra("task_id",result.optString("id")));finish();});
            }catch(Exception problem){handler.post(()->{uploading=false;if(finished){if(audioFile!=null)audioFile.delete();return;}if(streamSender!=null&&!streamSender.completed()){status.setText("分块传输未完成："+problem.getMessage()+"。请取消后重新录音，或选择录完后识别。");retry.setVisibility(android.view.View.GONE);}else{status.setText("提交未确认："+problem.getMessage()+"。可重试上传，无需重新录音。");retry.setVisibility(android.view.View.VISIBLE);}getSharedPreferences("pcm_capture_diagnostic",MODE_PRIVATE).edit().putString("phase","upload_failed").putString("error",TermuxResultReceiver.limited(problem.toString())).apply();});}
        },"pcm-upload").start();
    }
    private void stopRecorder(){AudioRecord current=recorder;if(current!=null)try{current.stop();}catch(RuntimeException ignored){}}
    private void cancelCapture(){if(streamSender!=null)streamSender.cancel();cancelled=true;stopRequested=true;releaseCue();stopRecorder();if(!captureActive)failure("用户取消");}
    private void failure(String message){
        if(finished)return;finished=true;releaseCue();
        if(audioFile!=null&&!uploading)audioFile.delete();
        getSharedPreferences("pcm_capture_diagnostic",MODE_PRIVATE).edit().putString("phase","failed").putString("error",message==null?"录音失败":message).apply();
        setResult(RESULT_CANCELED,new Intent().putExtra("lease",lease).putExtra("pcm_error",message));finish();
    }
    @Override public void onBackPressed(){cancelCapture();}
    @Override protected void onPause(){super.onPause();if(!finished&&!uploading){if(streamSender!=null)streamSender.cancel();cancelReason="录音页面离开前台，已取消";cancelled=true;stopRequested=true;releaseCue();stopRecorder();if(!captureActive)failure(cancelReason);}}
    @Override protected void onDestroy(){if(streamSender!=null)streamSender.cancel();cancelled=true;stopRecorder();releaseCue();super.onDestroy();}
}
