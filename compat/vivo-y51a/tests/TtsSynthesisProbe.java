package local.phone.assistant;

import android.content.Context;
import android.os.Bundle;
import android.os.Debug;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import java.io.File;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONObject;

/** File synthesis only: does not set defaults or play sound. Run via app_process. */
public final class TtsSynthesisProbe {
    static TextToSpeech tts;static Handler handler;static JSONObject report=new JSONObject();
    static long started,synthesisStart;static boolean finished;
    static void finish(String state,String error){
        if(finished)return;finished=true;
        try{report.put("state",state);report.put("error",error);report.put("elapsed_ms",SystemClock.elapsedRealtime()-started);report.put("probe_pss_kib",Debug.getPss());System.out.println("TTS_PROBE "+report.toString());}catch(Exception ignored){}
        if(tts!=null)tts.shutdown();Looper.getMainLooper().quit();
    }
    public static void main(String[] args) throws Exception{
        Looper.prepareMainLooper();handler=new Handler(Looper.getMainLooper());started=SystemClock.elapsedRealtime();
        String engine=args[0];File output=new File(args[1]);
        String sentence=args.length>2?args[2]:"你好，我是小荣。今天我们去兰州，看一看黄河。";
        report.put("requested_engine",engine);report.put("output",output.getPath());report.put("text",sentence);
        report.put("default_engine_changed",false);
        Object thread=Class.forName("android.app.ActivityThread").getMethod("systemMain").invoke(null);
        Context context=(Context)thread.getClass().getMethod("getSystemContext").invoke(thread);
        handler.postDelayed(()->finish("failed","synthesis_timeout_180s"),180000);
        tts=new TextToSpeech(context,status->{
            try{
                report.put("init_status",status);report.put("init_ms",SystemClock.elapsedRealtime()-started);
                if(status!=TextToSpeech.SUCCESS){finish("failed","engine_initialization_failed");return;}
                JSONArray engines=new JSONArray();for(TextToSpeech.EngineInfo e:tts.getEngines())engines.put(e.name);report.put("installed_engines",engines);
                if(!engines.toString().contains(engine)){finish("failed","requested_engine_not_installed");return;}
                int language=tts.setLanguage(Locale.SIMPLIFIED_CHINESE);report.put("language_status",language);
                if(language<0){finish("failed","Chinese_voice_unavailable");return;}
                Voice voice=tts.getVoice();if(voice!=null){report.put("voice",voice.getName());report.put("voice_network_required",voice.isNetworkConnectionRequired());if(voice.isNetworkConnectionRequired()){finish("failed","voice_requires_network");return;}}
                tts.setSpeechRate(1.0f);tts.setPitch(1.0f);
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                    public void onStart(String id){synthesisStart=SystemClock.elapsedRealtime();}
                    public void onDone(String id){handler.post(()->{try{report.put("synthesis_ms",SystemClock.elapsedRealtime()-synthesisStart);report.put("bytes",output.length());}catch(Exception ignored){}finish(output.length()>44?"succeeded":"failed",output.length()>44?"":"empty_audio");});}
                    public void onError(String id){handler.post(()->finish("failed","synthesis_error"));}
                });
                synthesisStart=SystemClock.elapsedRealtime();
                if(tts.synthesizeToFile(sentence,new Bundle(),output,"tts-compatibility-probe")!=TextToSpeech.SUCCESS)finish("failed","synthesis_request_rejected");
            }catch(Exception|LinkageError e){finish("failed",e.toString());}
        },engine);
        Looper.loop();
    }
}
