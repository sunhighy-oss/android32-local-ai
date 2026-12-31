package local.phone.assistant;

import android.Manifest;
import android.app.Activity;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.provider.Settings;
import android.speech.RecognitionListener;
import android.speech.RecognitionService;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.widget.*;
import java.util.ArrayList;
import java.util.List;

/** Foreground, single utterance experiment. No vendor/private APIs or cloud fallback. */
public final class NativeSpeechActivity extends Activity implements RecognitionListener {
    private final Handler handler=new Handler();
    private final List<ComponentName> providers=new ArrayList<>();
    private final List<String> labels=new ArrayList<>();
    private Spinner provider;
    private TextView state;
    private Button start,stop;
    private SpeechRecognizer recognizer;
    private boolean active,finished,ready,requireDisconnected;
    private String inventoryError="";
    private long startedAt;
    private final Runnable networkGuard=new Runnable(){public void run(){
        if(!active)return;
        if(requireDisconnected&&connected()){fail("network_connected","检测到联网连接，已结束本次离线试验。请断开网络后重试。");return;}
        handler.postDelayed(this,400);
    }};
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        setResult(RESULT_CANCELED);
        LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(24,24,24,24);
        TextView title=new TextView(this);title.setText("原生语音服务 · 单次离线试验");title.setTextSize(22);page.addView(title);
        TextView note=new TextView(this);note.setText("这是手机提供的标准语音服务，不一定与输入法相同。识别后先核对文字，不自动执行。旧系统试验需先关闭Wi-Fi和移动数据；不自动切换云端。请等待“请说话”再开口。");page.addView(note);
        discover();
        provider=new Spinner(this);provider.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,labels));page.addView(provider);
        state=new TextView(this);state.setTextSize(18);state.setText(providers.isEmpty()?"未发现可供App调用的标准识别服务，请返回使用输入法或Whisper。"+inventoryError:"选择服务后点击开始；服务可见不代表可用或识别准确。");page.addView(state);
        start=new Button(this);start.setText("开始单次识别");start.setEnabled(!providers.isEmpty());start.setOnClickListener(v->begin());page.addView(start);
        stop=new Button(this);stop.setText("结束说话，等待结果");stop.setEnabled(false);stop.setOnClickListener(v->{if(active&&recognizer!=null){stop.setEnabled(false);state.setText("正在识别，请等待结果…");try{recognizer.stopListening();}catch(RuntimeException error){fail("stop_failed",error.toString());}}});page.addView(stop);
        Button cancel=new Button(this);cancel.setText("取消并返回");cancel.setOnClickListener(v->fail("cancelled","用户取消"));page.addView(cancel);
        ScrollView scroll=new ScrollView(this);scroll.addView(page);setContentView(scroll);
        getSharedPreferences("native_speech_diagnostic",MODE_PRIVATE).edit().clear().putInt("sdk",Build.VERSION.SDK_INT).putInt("discovered_providers",providers.size()).putString("build_fingerprint",Build.FINGERPRINT).putString("state","inventory").putString("inventory_error",inventoryError).apply();
    }
    private void discover(){
        if(Build.VERSION.SDK_INT>=31){
            try{if(SpeechRecognizer.isOnDeviceRecognitionAvailable(this)){providers.add(null);labels.add("系统端侧识别（Android 12及以上）");}}catch(RuntimeException ignored){}
        }
        ComponentName preferred=null;
        try{String setting=Settings.Secure.getString(getContentResolver(),"voice_recognition_service");if(setting!=null)preferred=ComponentName.unflattenFromString(setting);}catch(RuntimeException ignored){}
        List<ResolveInfo> services;
        try{services=getPackageManager().queryIntentServices(new Intent(RecognitionService.SERVICE_INTERFACE),0);}catch(RuntimeException error){inventoryError=" 查询失败："+error.getMessage();return;}
        for(ResolveInfo resolved:services){
            ServiceInfo info=resolved.serviceInfo;
            if(info==null||!info.enabled||!info.applicationInfo.enabled||!info.exported)continue;
            ComponentName component=new ComponentName(info.packageName,info.name);
            if(providers.contains(component))continue;
            String label=resolved.loadLabel(getPackageManager())+"\n"+component.flattenToShortString();
            int position=component.equals(preferred)&&!(Build.VERSION.SDK_INT>=31&&providers.contains(null))?0:providers.size();
            providers.add(position,component);labels.add(position,label);
        }
    }
    private boolean connected(){
        try{
            ConnectivityManager manager=(ConnectivityManager)getSystemService(Context.CONNECTIVITY_SERVICE);
            android.net.NetworkInfo info=manager.getActiveNetworkInfo();
            return info!=null&&info.isConnected();
        }catch(RuntimeException error){return true;} // Unknown network state cannot pass this experiment's gate.
    }
    private void begin(){
        if(active||finished)return;
        if(Build.VERSION.SDK_INT>=23&&checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){state.setText("尚未获得麦克风权限，请返回助手后重新授权。");return;}
        int position=provider.getSelectedItemPosition();if(position<0||position>=providers.size())return;
        ComponentName component=providers.get(position);
        requireDisconnected=component!=null;
        if(requireDisconnected&&connected()){state.setText("此服务的离线能力尚未验证。请先关闭Wi-Fi和移动数据，再点击开始；助手不会修改网络设置。");return;}
        startedAt=android.os.SystemClock.elapsedRealtime();ready=false;active=true;
        start.setEnabled(false);provider.setEnabled(false);stop.setEnabled(false);state.setText("正在连接服务，请等待…");
        getSharedPreferences("native_speech_diagnostic",MODE_PRIVATE).edit().putString("provider",component==null?"android_on_device":component.flattenToString()).putString("state","starting").putBoolean("requires_disconnected_network",requireDisconnected).putBoolean("network_connected_before",connected()).putBoolean("offline_hint_requested",Build.VERSION.SDK_INT>=23).putLong("created_ms",System.currentTimeMillis()).apply();
        try{
            if(component==null){
                if(Build.VERSION.SDK_INT<31)throw new IllegalStateException("当前系统不支持端侧识别API");
                recognizer=SpeechRecognizer.createOnDeviceSpeechRecognizer(this);
            }else{
                android.content.pm.PackageInfo info=getPackageManager().getPackageInfo(component.getPackageName(),0);
                ServiceInfo service=getPackageManager().getServiceInfo(component,0);
                getSharedPreferences("native_speech_diagnostic",MODE_PRIVATE).edit().putString("provider_version",info.versionName).putString("service_permission",service.permission==null?"":service.permission).apply();
                recognizer=SpeechRecognizer.createSpeechRecognizer(this,component);
            }
            recognizer.setRecognitionListener(this);
            Intent intent=new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE,"zh-CN");intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS,5);
            if(Build.VERSION.SDK_INT>=23)intent.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE,true);
            recognizer.startListening(intent);
            handler.post(networkGuard);
            handler.postDelayed(()->{if(active&&!ready)fail("ready_timeout","服务10秒内没有就绪。可返回使用输入法或Whisper。");},10000);
            handler.postDelayed(()->{if(active)fail("result_timeout","单次识别超过30秒，已取消并释放麦克风。");},30000);
        }catch(Exception error){fail("start_failed",error.toString());}
    }
    private long elapsed(){return android.os.SystemClock.elapsedRealtime()-startedAt;}
    private void cleanup(){
        active=false;handler.removeCallbacksAndMessages(null);
        if(recognizer!=null){SpeechRecognizer current=recognizer;recognizer=null;try{current.cancel();}catch(RuntimeException ignored){}try{current.destroy();}catch(RuntimeException ignored){}}
    }
    private void fail(String code,String message){
        if(finished)return;finished=true;cleanup();
        getSharedPreferences("native_speech_diagnostic",MODE_PRIVATE).edit().putString("state","failed").putString("error",code).putString("message",TermuxResultReceiver.limited(message)).putLong("elapsed_ms",startedAt==0?0:elapsed()).apply();
        setResult(RESULT_CANCELED,new Intent().putExtra("native_error",message).putExtra("native_error_code",code));finish();
    }
    @Override public void onReadyForSpeech(Bundle params){if(!active)return;ready=true;state.setText("请说话 · 正在录音");stop.setEnabled(true);getSharedPreferences("native_speech_diagnostic",MODE_PRIVATE).edit().putBoolean("ready_callback",true).putLong("ready_ms",elapsed()).apply();}
    @Override public void onBeginningOfSpeech(){if(active)state.setText("正在录音，请说完整句子…");}
    @Override public void onEndOfSpeech(){if(active){state.setText("说话窗口已结束，正在识别…");stop.setEnabled(false);}}
    @Override public void onResults(Bundle result){
        if(!active||finished)return;
        if(requireDisconnected&&connected()){fail("network_connected","收到结果时检测到网络连接，本次离线试验不通过。");return;}
        ArrayList<String> words=result==null?null:result.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        if(words==null||words.isEmpty()||words.get(0)==null||words.get(0).trim().isEmpty()){fail("empty_result","服务没有返回识别文字。");return;}
        finished=true;cleanup();getSharedPreferences("native_speech_diagnostic",MODE_PRIVATE).edit().putString("state","completed").putInt("candidate_count",words.size()).putLong("elapsed_ms",elapsed()).apply();
        setResult(RESULT_OK,new Intent().putStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS,words));finish();
    }
    @Override public void onError(int error){if(active)fail("recognizer_"+error,"原生识别失败（代码"+error+"）："+NativeSpeechErrors.describe(error));}
    @Override public void onRmsChanged(float value){}
    @Override public void onBufferReceived(byte[] data){}
    @Override public void onPartialResults(Bundle result){}
    @Override public void onEvent(int type,Bundle params){}
    @Override public void onBackPressed(){fail("cancelled","用户取消");}
    @Override protected void onPause(){super.onPause();if(!finished)fail("backgrounded","试用页面离开前台，已取消录音。");}
    @Override protected void onDestroy(){cleanup();super.onDestroy();}
}
