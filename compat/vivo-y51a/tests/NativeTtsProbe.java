package local.phone.assistant;

import java.lang.reflect.*;
import org.json.JSONArray;
import org.json.JSONObject;

/** Direct runtime inspection without Android system-context service binding. */
public final class NativeTtsProbe {
    public static void main(String[] args) throws Exception {
        System.load(args[0]+"/libonnxruntime.so");
        System.load(args[0]+"/libsherpa-onnx-jni.so");
        JSONObject report=new JSONObject();report.put("native_libraries_loaded",true);
        if(args.length>=3){
            Class<?> configType=Class.forName("com.k2fsa.sherpa.onnx.OfflineTtsConfig");
            Object config=configType.getConstructor().newInstance();Object model=configType.getMethod("getModel").invoke(config);
            model.getClass().getMethod("setNumThreads",int.class).invoke(model,2);
            Object vits=model.getClass().getMethod("getVits").invoke(model);Class<?> vt=vits.getClass();
            vt.getMethod("setModel",String.class).invoke(vits,args[1]+"/zh_CN-huayan-medium.onnx");
            vt.getMethod("setTokens",String.class).invoke(vits,args[1]+"/tokens.txt");
            vt.getMethod("setDataDir",String.class).invoke(vits,args[1]+"/espeak-ng-data");
            configType.getMethod("setMaxNumSentences",int.class).invoke(config,1);
            long start=android.os.SystemClock.elapsedRealtime();
            Class<?> ttsType=Class.forName("com.k2fsa.sherpa.onnx.OfflineTts");
            Object tts=ttsType.getConstructor(android.content.res.AssetManager.class,configType).newInstance(null,config);
            long loaded=android.os.SystemClock.elapsedRealtime();
            String text=args.length>3?args[3]:"你好，我是小荣。今天我们去兰州，看一看黄河。";
            try{
                Object audio=ttsType.getMethod("generate",String.class,int.class,float.class).invoke(tts,text,0,1.0f);
                long generated=android.os.SystemClock.elapsedRealtime();
                float[] samples=(float[])audio.getClass().getMethod("getSamples").invoke(audio);
                int rate=(Integer)audio.getClass().getMethod("getSampleRate").invoke(audio);
                boolean saved=(Boolean)audio.getClass().getMethod("save",String.class).invoke(audio,args[2]);
                report.put("text",text);report.put("saved",saved);report.put("model_load_ms",loaded-start);
                report.put("generation_ms",generated-loaded);report.put("audio_seconds",(double)samples.length/rate);
                report.put("sample_rate",rate);report.put("output",args[2]);report.put("process_pss_kib",android.os.Debug.getPss());
                System.out.println("NATIVE_TTS_SYNTHESIS "+report.toString());
            }finally{ttsType.getMethod("release").invoke(tts);}
            return;
        }
        for(String name:new String[]{"OfflineTtsConfig","OfflineTtsModelConfig","OfflineTtsVitsModelConfig","OfflineTts","GeneratedAudio"}){
            Class<?> type=Class.forName("com.k2fsa.sherpa.onnx."+name);JSONArray methods=new JSONArray();JSONArray constructors=new JSONArray();
            for(Method m:type.getDeclaredMethods())if(!Modifier.isNative(m.getModifiers()))methods.put(m.toString());
            for(Constructor<?> c:type.getDeclaredConstructors())constructors.put(c.toString());
            report.put(name,new JSONObject().put("methods",methods).put("constructors",constructors));
        }
        System.out.println("NATIVE_TTS_PROBE "+report.toString());
    }
}
