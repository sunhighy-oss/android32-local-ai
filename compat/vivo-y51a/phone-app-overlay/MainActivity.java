package local.phone.assistant;

import android.Manifest;
import android.app.Activity;
import android.app.PendingIntent;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.SharedPreferences;
import android.speech.RecognizerIntent;
import android.content.ActivityNotFoundException;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.content.Context;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Native UI: local HTTP is a service protocol, no browser or WebView is involved. */
public class MainActivity extends Activity {
    private static final int INK = Color.rgb(31,49,60), ACCENT = Color.rgb(32,91,125), BACKGROUND = Color.rgb(243,246,250);
    private static final String LIVE = "/data/data/com.termux/files/home/phone-assistant-y51a/";
    private static final String[] LANG_CODES = {"auto","zh","en","ja","ru","de","fr","es","tr","ko","el","he","pl","cs","pt","fa","it","ar","la"};
    private static final String[] LANG_NAMES = {"自动：中文译英文，其他译中文","中文","英文","日文","俄文","德文","法文","西班牙文","土耳其文","韩文","希腊文","希伯来语","波兰语","捷克语","葡萄牙语","波斯语","意大利语","阿拉伯语","拉丁语"};
    private final Handler handler = new Handler();
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final ExecutorService controls = Executors.newSingleThreadExecutor();
    private final ExecutorService backupTransfers = Executors.newSingleThreadExecutor();
    private static final int BACKUP_EXPORT=3100,BACKUP_IMPORT=3101;
    private static final int DIAGNOSTIC_EXPORT=3102;
    private static final int PHOTO_EDIT=3103,OCR_TEXT_EXPORT=3104,PHOTO_IMPORT=3105;
    private final Map<String,String> drafts = new HashMap<>();
    private LocalTextDrafts textDrafts=new LocalTextDrafts();
    private boolean draftsDirty,draftStorageBlocked;
    private final java.util.Set<String> draftWarnings=new java.util.HashSet<>();
    private final Runnable saveDraftSnapshot=()->flushTextDrafts();
    private final LinearLayout[] pages = new LinearLayout[4], feeds = new LinearLayout[3];
    private final ScrollView[] scrolls = new ScrollView[4];
    private final Button[] tabs = new Button[4];
    private LinearLayout body;
    private TextView connection, wakeState, notice, cameraState, libraryState, playerState, bridgeState;
    private String pendingLaunchAction;
    private boolean checkingBridge;
    private EditText input, query, artist, album, genre, year, format, portField, projectField, configField, linuxField;
    private CheckBox linux;
    private CheckBox reviewVoice,streamReply;
    private Spinner language, sourceLanguage, rotation, layout, replyStyle;
    private EditText translationText;
    private CameraPreview preview;
    private Button record, recordMusic, recordVosk, recordPcm;
    private ApiClient api;
    private boolean destroyed, resumed, polling, cameraWanted;
    private int selectedTab;
    private byte[] captured;
    private JSONObject lastStatus;
    private String lastSignature = "", shotAction = "photo";
    private final Runnable pollLoop = new Runnable() { @Override public void run() { if (resumed && !destroyed) { poll(); checkTermuxResult(); handler.postDelayed(this,2500); } } };
    interface Response { void received(JSONObject result); }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);loadTextDrafts();
        api = new ApiClient(getPreferences(0).getInt("port",18765));
        getWindow().setStatusBarColor(INK); getWindow().setNavigationBarColor(INK);
        LinearLayout root = column(); root.setBackgroundColor(BACKGROUND);
        LinearLayout header = column(); header.setPadding(dp(18),dp(12),dp(18),dp(10)); header.setBackgroundColor(INK);
        TextView title = text("小荣 · 本地助手",22); title.setTextColor(Color.WHITE); title.setTypeface(null,Typeface.BOLD); header.addView(title);
        connection = text("连接本机后台…",14); connection.setTextColor(Color.rgb(195,220,235)); header.addView(connection); root.addView(header);
        notice = text("",14); notice.setPadding(dp(16),dp(5),dp(16),dp(5)); notice.setTextColor(ACCENT); root.addView(notice);
        root.addView(button("停止任务与播放",v->{
            final int port=getPreferences(0).getInt("port",18765);
            controls.execute(()->{try{JSONObject result=new ApiClient(port).request("api/stop",json());handler.post(()->{if(!destroyed){notice.setText(result.optString("note"));poll();}});}catch(Exception error){handler.post(()->toast("停止失败："+error.getMessage()));}});
        }));
        body = column(); root.addView(body,new LinearLayout.LayoutParams(-1,0,1));
        for (int i=0;i<4;i++) {
            pages[i] = column(); pages[i].setPadding(dp(16),dp(12),dp(16),dp(18));
            scrolls[i] = new ScrollView(this); scrolls[i].setFillViewport(true); scrolls[i].addView(pages[i]);
        }
        makeChat(); makeMusic(); makeCamera(); makeSettings();
        LinearLayout navigation = row(); navigation.setBackgroundColor(Color.WHITE);
        String[] names={"对话","音乐","镜头","设置"};
        for (int i=0;i<4;i++) { final int index=i; tabs[i]=button(names[i],v -> showTab(index)); navigation.addView(tabs[i],new LinearLayout.LayoutParams(0,dp(56),1)); }
        root.addView(navigation); setContentView(root); showTab(0);
    }
    private int dp(int value) { return (int)(value*getResources().getDisplayMetrics().density+0.5f); }
    private LinearLayout column() { LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);return box; }
    private LinearLayout row() { LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.HORIZONTAL);box.setGravity(Gravity.CENTER_VERTICAL);return box; }
    private TextView text(String value,int size) { TextView view=new TextView(this);view.setText(value);view.setTextSize(size);view.setTextColor(INK);view.setPadding(0,dp(4),0,dp(4));return view; }
    private void heading(LinearLayout parent,String value) { TextView view=text(value,21);view.setTypeface(null,Typeface.BOLD);parent.addView(view); }
    private void hint(LinearLayout parent,String value) { TextView view=text(value,14);view.setTextColor(Color.rgb(88,109,124));parent.addView(view); }
    private Button button(String value,View.OnClickListener listener) { Button button=new Button(this);button.setText(value);button.setTextSize(15);button.setAllCaps(false);button.setMinHeight(dp(48));button.setOnClickListener(listener);return button; }
    private void buttons(LinearLayout parent,String[] labels,View.OnClickListener... actions) {
        LinearLayout row=row(); for(int i=0;i<labels.length;i++)row.addView(button(labels[i],actions[i]),new LinearLayout.LayoutParams(0,-2,1));parent.addView(row);
    }
    private EditText field(LinearLayout parent,String hint,boolean multiline) {
        EditText field=new EditText(this);field.setTextSize(16);field.setHint(hint);field.setSingleLine(!multiline);field.setTextColor(INK);
        if(multiline){field.setMinLines(2);field.setMaxLines(5);field.setGravity(Gravity.TOP);}
        parent.addView(field,new LinearLayout.LayoutParams(-1,-2));return field;
    }
    private Spinner spinner(LinearLayout parent,String title,String[] entries) {
        parent.addView(text(title,14));Spinner spinner=new Spinner(this);
        ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,entries);adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(adapter);parent.addView(spinner,new LinearLayout.LayoutParams(-1,dp(48)));return spinner;
    }
    private static JSONObject json(Object... pairs) {
        JSONObject object=new JSONObject();try{for(int i=0;i<pairs.length;i+=2)object.put((String)pairs[i],pairs[i+1]);}catch(Exception error){throw new IllegalArgumentException(error);}return object;
    }
    private static final int SYSTEM_SPEECH = 41;
    private static final int NATIVE_SPEECH = 42;
    private static final int PCM_CAPTURE = 43;
    private int pendingMicMode=1;
    private boolean systemSpeechPending;
    private void systemSpeech() {systemSpeech(false);}
    private void systemSpeech(boolean nativeService) {beginSpeechInput(nativeService?1:0);}
    private void beginSpeechInput(int kind) {
        if(systemSpeechPending)return;
        if(kind==2&&(lastStatus==null||!lastStatus.optBoolean("pcm_capture_supported")||!lastStatus.optBoolean("vosk_preview_ready"))){toast("原生PCM试用入口尚未就绪，请更新后台并检测连接");return;}
        if(!getPreferences(0).getString("asr_token","").isEmpty()) {
            new AlertDialog.Builder(this).setTitle("恢复系统语音会话")
                .setMessage("请先确认系统录音窗口已经关闭，再释放后台麦克风会话。")
                .setPositiveButton("窗口已关闭，释放",(d,w)->releaseSystemSpeech()).setNegativeButton("取消",null).show();return;
        }
        if(kind!=0&&Build.VERSION.SDK_INT>=23&&checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){pendingMicMode=kind;requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},3);return;}
        Runnable begin=()->{long started=android.os.SystemClock.elapsedRealtime();systemSpeechPending=true;request("api/wake",json("enabled",false),r->awaitSystemMic(0,kind,started));};
        if(kind==2){
            new AlertDialog.Builder(this).setTitle("PCM录音方式")
                .setItems(new String[]{"说完自动结束（录完后识别）","固定6秒（录完后识别）","边录边识别＋自动结束（试用）"},(d,choice)->{
                    boolean streaming=choice==2;
                    if(streaming&&(lastStatus==null||!lastStatus.optBoolean("pcm_stream_supported"))){toast("请先更新并重启后台，再使用边录边识别");return;}
                    getPreferences(0).edit().putBoolean("pcm_auto_stop",choice!=1).putBoolean("pcm_streaming",streaming).apply();begin.run();
                }).setNegativeButton("取消",null).show();return;
        }
        new AlertDialog.Builder(this).setTitle(kind==1?"原生语音服务试用":"系统语音窗口")
            .setMessage(kind==1?"直接调用已声明的标准服务，不代表调用输入法引擎。旧服务试验需断开联网连接。助手会关闭后台唤醒并等待麦克风释放；结束后请按需重新开启。结果先核对后发送。":"使用手机配置的识别窗口，可能联网。助手会先关闭后台唤醒；结束后可手动重新开启。识别文字先放入输入框供核对。")
            .setPositiveButton("继续",(d,w)->begin.run())
            .setNegativeButton("取消",null).show();
    }
    private void awaitSystemMic(int attempt,int kind,long started) {
        request("api/audio/status",null,state->{
            if(!state.optBoolean("idle",false)) {
                if(attempt<20)handler.postDelayed(()->{if(!destroyed)awaitSystemMic(attempt+1,kind,started);},250);
                else {systemSpeechPending=false;toast("麦克风仍在使用，请等待任务结束后重试");}
                return;
            }
            String lease=java.util.UUID.randomUUID().toString().replace("-","");
            getPreferences(0).edit().putString("asr_token",lease).apply();
            request("api/system-asr/begin",json("token",lease),leaseState->{
            if(kind==2){
                try{startActivityForResult(new Intent(this,PcmCaptureActivity.class).putExtra("lease",lease).putExtra("port",getPreferences(0).getInt("port",18765)).putExtra("client_started_ms",started).putExtra("auto_stop",getPreferences(0).getBoolean("pcm_auto_stop",false)).putExtra("streaming",getPreferences(0).getBoolean("pcm_streaming",false)),PCM_CAPTURE);}
                catch(RuntimeException error){systemSpeechPending=false;releaseSystemSpeech(lease);toast("PCM录音页面无法启动："+error.getMessage());}
                return;
            }
            if(kind==1){
                try{startActivityForResult(new Intent(this,NativeSpeechActivity.class),NATIVE_SPEECH);}
                catch(RuntimeException error){systemSpeechPending=false;releaseSystemSpeech();offerKeyboardSpeech("原生试用页面无法启动："+error.getMessage());}
                return;
            }
            Intent intent=new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE,"zh-CN");
            intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS,5);
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT,"请按系统提示说话，识别后可校正文字");
            try {systemSpeechPending=true;startActivityForResult(intent,SYSTEM_SPEECH);}
            catch(RuntimeException error){systemSpeechPending=false;releaseSystemSpeech();offerKeyboardSpeech("系统识别窗口无法打开。识别服务与输入法语音不是同一个入口。");}
            });
        });
    }
    private void releaseSystemSpeech() {
        String token=getPreferences(0).getString("asr_token","");
        releaseSystemSpeech(token);
    }
    private void releaseSystemSpeech(String token) {
        if(token!=null&&!token.isEmpty())request("api/system-asr/end",json("token",token),r->{if(token.equals(getPreferences(0).getString("asr_token","")))getPreferences(0).edit().remove("asr_token").apply();});
    }
    private void offerKeyboardSpeech(String reason) {
        new AlertDialog.Builder(this).setTitle("改用输入法语音")
            .setMessage(reason+"\n可打开键盘，点击输入法自带的麦克风。识别文字先核对，再发送；是否联网由输入法决定。")
            .setPositiveButton("打开键盘",(d,w)->openVoiceKeyboard())
            .setNegativeButton("关闭",null).show();
    }
    private void openVoiceKeyboard() {
        showTab(0);input.requestFocus();
        notice.setText("请点击键盘上的麦克风，识别后核对文字再发送；输入法可能联网。后台监听开启时，请先停止监听。");
        input.postDelayed(()->((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).showSoftInput(input,InputMethodManager.SHOW_IMPLICIT),250);
    }
    @Override protected void onActivityResult(int code,int result,Intent data) {
        super.onActivityResult(code,result,data);
        if(code==PHOTO_IMPORT){
            if(result!=RESULT_OK||data==null||data.getData()==null){toast("已取消图片选择");return;}
            Uri uri=data.getData();if(!"content".equals(uri.getScheme())){toast("请选择系统文件选择器中的图片");return;}
            startActivityForResult(new Intent(this,PhotoEditorActivity.class).setData(uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION).putExtra("port",getPreferences(0).getInt("port",18765)).putExtra("options",imageOptions("ocr").toString()),PHOTO_EDIT);return;
        }
        if(code==PHOTO_EDIT){showTab(2);toast(result==RESULT_OK?"编辑副本已提交，原照片保留":data!=null&&data.getBooleanExtra("submission_may_continue",false)?"请求可能仍在处理，请先查看任务列表再重试":"已返回，原照片未改变");poll();return;}
        if(code==OCR_TEXT_EXPORT){finishTextExport(result==RESULT_OK&&data!=null?data.getData():null);return;}
        if(code==DIAGNOSTIC_EXPORT){if(result==RESULT_OK&&data!=null&&data.getData()!=null)exportDiagnostics(data.getData());else toast("已取消诊断导出");return;}
        if(code==BACKUP_EXPORT||code==BACKUP_IMPORT){
            String id=getPreferences(0).getString("backup_export_id","");
            if(code==BACKUP_EXPORT)getPreferences(0).edit().remove("backup_export_id").apply();
            if(result==RESULT_OK&&data!=null&&data.getData()!=null)transferBackup(data.getData(),code==BACKUP_EXPORT,id);
            else toast("已取消备份文件选择，现有数据未改变");
            return;
        }
        if(code==PCM_CAPTURE){
            systemSpeechPending=false;String returned=data==null?null:data.getStringExtra("lease");
            if(result==RESULT_OK&&data!=null){
                if(returned!=null&&returned.equals(getPreferences(0).getString("asr_token","")))getPreferences(0).edit().remove("asr_token").apply();
                showTab(0);notice.setText("PCM录音已提交Vosk，识别后请在结果卡片核对并发送；后台唤醒已关闭");poll();
            }else{releaseSystemSpeech(returned);toast(data==null?"PCM录音返回中断，请确认录音已停止后恢复会话":data.getStringExtra("pcm_error"));}
            return;
        }
        if(code==SYSTEM_SPEECH||code==NATIVE_SPEECH){systemSpeechPending=false;releaseSystemSpeech();
            if(result==RESULT_OK&&data!=null){java.util.ArrayList<String> words=data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
                if(words!=null&&!words.isEmpty()){input.setText(words.get(0));showTab(0);notice.setText((code==NATIVE_SPEECH?"原生服务":"系统窗口")+"识别结果，请核对后发送；后台唤醒已关闭");}
                else offerKeyboardSpeech("系统识别窗口没有返回文字。");}
            else if(code==NATIVE_SPEECH&&data!=null&&("cancelled".equals(data.getStringExtra("native_error_code"))||"backgrounded".equals(data.getStringExtra("native_error_code"))))toast("原生识别已取消，后台唤醒保持关闭");
            else offerKeyboardSpeech(code==NATIVE_SPEECH?(data==null?"原生服务未返回文字。":data.getStringExtra("native_error")):"系统识别窗口已取消或未能完成识别。");
        }
    }
    private void makeChat() {
        LinearLayout page=pages[0];heading(page,"和小荣聊一聊");page.addView(button("本机文字草稿",v->showTextDrafts()));
        wakeState=text("正在读取唤醒状态",15);page.addView(wakeState);wakeState.setVisibility(View.GONE);hint(page,"Y51A低资源模式：请用PCM离线录音，核对文字后发送。持续唤醒未启用；拍照辨物请进入镜头页。");
        page.addView(button("文件朗读 / 继续阅读",v->startActivity(new Intent(this,ReaderActivity.class).putExtra("port",getPreferences(0).getInt("port",18765)))));
        streamReply=new CheckBox(this);streamReply.setText("边生成边播报（试用，普通回答更简短）");
        streamReply.setChecked(getPreferences(0).getBoolean("stream_reply",false));
        streamReply.setOnCheckedChangeListener((button,checked)->getPreferences(0).edit().putBoolean("stream_reply",checked).apply());page.addView(streamReply);
        replyStyle=spinner(page,"回答篇幅（边生成边播报）",new String[]{"简短：先说重点，可详细展开","详细：按要求展开"});
        replyStyle.setEnabled(false);replyStyle.setSelection(getPreferences(0).getString("reply_style","brief").equals("detailed")?1:0);
        replyStyle.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener(){public void onItemSelected(android.widget.AdapterView<?> p,View v,int index,long id){getPreferences(0).edit().putString("reply_style",index==1?"detailed":"brief").apply();}public void onNothingSelected(android.widget.AdapterView<?> p){}});
        input=field(page,"输入问题或指令",true);
        buttons(page,new String[]{"发送","清空对话"},v->{String value=input.getText().toString().trim();if(!value.isEmpty()){command(value,"text");input.setText("");hideKeyboard();}},v->command("清空对话","text"));
        reviewVoice=new CheckBox(this);reviewVoice.setText("手动本地对话：识别后先核对文字");
        reviewVoice.setChecked(getPreferences(0).getBoolean("review_voice",true));
        reviewVoice.setOnCheckedChangeListener((button,checked)->getPreferences(0).edit().putBoolean("review_voice",checked).apply());page.addView(reviewVoice);reviewVoice.setVisibility(View.GONE);
        record=button("● 本地录音对话（6秒）",v->command("","voice"));page.addView(record);record.setVisibility(View.GONE);
        recordVosk=button("● Vosk离线录音（先核对）",v->command("","voice_vosk"));recordVosk.setEnabled(false);page.addView(recordVosk);recordVosk.setVisibility(View.GONE);
        recordPcm=button("● PCM离线录音（先核对）",v->beginSpeechInput(2));recordPcm.setEnabled(false);page.addView(recordPcm);
        feeds[0]=column();page.addView(feeds[0]);
    }
    private void makeMusic() {
        LinearLayout page=pages[1];heading(page,"我的音乐");
        playerState=text("正在读取播放状态",15);page.addView(playerState);
        buttons(page,new String[]{"上一首","暂停","继续"},v->command("上一首","text"),v->command("暂停","text"),v->command("继续播放","text"));
        buttons(page,new String[]{"下一首","停止","刷新"},v->command("下一首","text"),v->command("停止音乐","text"),v->refreshMusic());
        query=field(page,"曲名、歌手、专辑、歌词或描述",false);
        buttons(page,new String[]{"搜索曲库","更新媒体库"},v->searchMusic(),v->post("api/music/scan",json()));
        recordMusic=button("● 语音找歌 / 说出曲目编号",v->command("","voice_music"));page.addView(recordMusic);recordMusic.setVisibility(View.GONE);hint(page,"语音找歌请在对话页用PCM录音，核对后发送播放指令。");
        libraryState=text("",14);page.addView(libraryState);
        LinearLayout filters=column();filters.setVisibility(View.GONE);
        page.addView(button("展开 / 收起高级检索",v->filters.setVisibility(filters.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));
        artist=field(filters,"歌手",false);album=field(filters,"专辑",false);genre=field(filters,"流派",false);year=field(filters,"年份",false);format=field(filters,"格式，如 mp3",false);
        buttons(filters,new String[]{"清理相同副本","恢复上次清理"},v->confirm("将完全相同的音乐副本移至可恢复目录？",()->command("清理重复音乐","text")),v->command("恢复重复音乐","text"));page.addView(filters);
        filters.addView(button("完整重读曲目标签",v->post("api/music/scan",json("force",true))));
        hint(filters,"更新媒体库会跳过未变曲目的标签读取；完整重读适用于标签显示异常，耗时较长。移除失效索引不会删除音乐原文件。");
        feeds[1]=column();page.addView(feeds[1]);
    }
    private void showVisionLimitation(){
        new AlertDialog.Builder(this).setTitle("拍照辨物暂未启用")
            .setMessage("拍照辨物用于识别物品的名称并介绍其用途。\n\n本机为约2GB内存的32位旧版Android手机，目前的离线运行环境尚不支持辨物，也未部署视觉模型，因此暂时保留此入口。\n\n您仍可使用拍照读字和文字翻译。点击本按钮不会拍照、提交翻译或启动辨物任务。")
            .setPositiveButton("知道了",null).show();
    }
    private void makeCamera() {
        LinearLayout page=pages[2];heading(page,"看见，再拍照");page.addView(button("本机文字草稿",v->showTextDrafts()));
        language=spinner(page,"翻译目标",LANG_NAMES);language.setSelection(getPreferences(0).getInt("language",0));
        language.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int position,long id){getPreferences(0).edit().putInt("language",position).apply();lastSignature="";}public void onNothingSelected(AdapterView<?> p){}});
        cameraState=text("点击开启取景，对准目标后拍照",15);page.addView(cameraState);
        preview=new CameraPreview(this,new CameraPreview.Listener(){
            public void message(String value){cameraState.setText(value);}
            public void captured(byte[] jpeg){captured=jpeg;cameraState.setText("照片已拍好，可保存、读字或翻译");upload(shotAction);}
        });
        android.widget.FrameLayout frame=new android.widget.FrameLayout(this);frame.setBackgroundColor(Color.BLACK);
        frame.addView(preview,new android.widget.FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));page.addView(frame,new LinearLayout.LayoutParams(-1,dp(Math.min(300,Math.max(180,(int)(getResources().getDisplayMetrics().heightPixels/getResources().getDisplayMetrics().density*.32))))));
        buttons(page,new String[]{"开启取景","切换镜头","关闭"},v->startCamera(),v->{cameraWanted=true;preview.switchLens();startCamera();},v->{cameraWanted=false;preview.stop();cameraState.setText("取景已关闭");});
        buttons(page,new String[]{"拍照","拍照读字","拍照翻译"},v->take("photo"),v->take("ocr"),v->take("translate"));
        page.addView(button("从相册 / 文件选择图片",v->{
            if(lastStatus==null||!lastStatus.optBoolean("photo_editor_supported")){toast("请先连接更新后的本机后台");return;}
            cameraWanted=false;preview.stop();cameraState.setText("取景已关闭，请选择本机图片");
            try{Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT);pick.addCategory(Intent.CATEGORY_OPENABLE);pick.setType("image/*");pick.putExtra(Intent.EXTRA_LOCAL_ONLY,true);pick.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(pick,PHOTO_IMPORT);}catch(Exception error){toast("无法打开文件选择器，请检查系统文件应用");}
        }));
        page.addView(button("拍照外文译中文",v->take("translate_zh")));
        page.addView(button("拍照辨物 · 离线试用",v->startActivity(new Intent(this,LiteVisionActivity.class))));
        page.addView(button("重试提交刚拍的照片",v->{if(captured==null)toast("还没有拍照");else upload(shotAction);}));
        hint(page,"需要裁剪时，先拍照，再从照片卡片选择“裁剪 / 旋转后识别”。原照片保留，编辑后生成新任务。");
        LinearLayout options=column();options.setVisibility(View.GONE);
        page.addView(button("识别选项",v->options.setVisibility(options.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));
        String[] sources=LANG_NAMES.clone();sources[0]="自动（照片使用默认OCR语言）";
        sourceLanguage=spinner(options,"原文语言 / 照片OCR语言",sources);
        sourceLanguage.setSelection(getPreferences(0).getInt("source_language",0));
        sourceLanguage.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int position,long id){getPreferences(0).edit().putInt("source_language",position).apply();}public void onNothingSelected(AdapterView<?> p){}});
        rotation=spinner(options,"识别前旋转",new String[]{"不旋转","顺时针90度","180度","逆时针90度"});
        layout=spinner(options,"文字版面",new String[]{"自动版面","整块文本","分散文字"});
        options.addView(button("检查OCR环境",v->request("api/capabilities",null,result->{JSONObject ocr=result.optJSONObject("ocr");toast(ocr==null?result.toString():ocr.toString());})));page.addView(options);
        LinearLayout textTranslation=column();textTranslation.setVisibility(View.GONE);
        page.addView(button("文字翻译 / 外文译中文",v->textTranslation.setVisibility(textTranslation.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));
        translationText=field(textTranslation,"输入或粘贴待翻译文字（最多4000字）",true);
        translationText.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(4000)});
        buttons(textTranslation,new String[]{"译为所选语言","外文译中文"},v->translateText(translationText.getText().toString(),false),v->translateText(translationText.getText().toString(),true));page.addView(textTranslation);
        hint(page,"外文译中文固定输出中文。外文照片请在识别选项中选择原文语言，并安装对应OCR语言包；文字输入可自动识别原文语言。");
        feeds[2]=column();page.addView(feeds[2]);
    }
    private void makeSettings() {
        LinearLayout page=pages[3];heading(page,"后台与设置");
        hint(page,"App负责界面和取景；模型、曲库、语音识别及播报继续使用手机现有Termux后台。");
        bridgeState=text("后台启动结果将在这里显示",14);page.addView(bridgeState);
        buttons(page,new String[]{"启动后台","重启后台"},v->launch("start"),v->launch("restart"));
        buttons(page,new String[]{"停止后台","检测连接"},v->confirm("停止后台与语音唤醒？",()->post("api/shutdown",json())),v->poll());
        page.addView(button("打开Termux",v->openTermux()));
        heading(page,"运行诊断");
        buttons(page,new String[]{"生成诊断快照","导出最近诊断"},v->collectDiagnostics(),v->chooseDiagnosticExport());
        hint(page,"只查看运行与资源指标，不调用模型或录音。导出不附带对话、文档、曲名、路径及原始日志；一次快照不能证明长期稳定。");
        heading(page,"数据维护");
        hint(page,"备份保存在手机本机，含配置、曲库索引、文档文字及阅读进度；不含模型、原音乐、录音、照片或App设置。清理只处理7天前且不在当前任务列表中的任务目录。");
        page.addView(button("创建本机备份",v->request("api/maintenance",json("action","backup"),r->toast("备份完成："+r.optString("id")))));
        page.addView(button("备份列表 / 导出与恢复说明",v->showBackups()));
        page.addView(button("从ZIP导入备份（不自动恢复）",v->chooseBackupImport()));
        hint(page,"在备份列表中可导出ZIP。备份未加密，含配置及文档文字；请保留到可信位置。只放在手机内部不能防止手机损坏后丢失。");
        page.addView(button("预览可清理的旧录音与照片",v->previewCleanup()));
        portField=field(page,"后台端口",false);portField.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);portField.setText(String.valueOf(getPreferences(0).getInt("port",18765)));
        projectField=field(page,"Termux项目绝对路径",true);projectField.setText(getPreferences(0).getString("project",LIVE+"phone-assistant"));
        configField=field(page,"配置文件绝对路径",true);configField.setText(getPreferences(0).getString("config",LIVE+"config.json"));
        linux=new CheckBox(this);linux.setText("使用Linux Deploy（root）");linux.setChecked(getPreferences(0).getBoolean("linux",false));page.addView(linux);
        linuxField=field(page,"Linux根目录挂载路径",false);linuxField.setText(getPreferences(0).getString("chroot",""));
        page.addView(button("保存设置",v->saveSettings()));
        page.addView(button("授权Termux运行命令",v->requestTermuxPermission()));
        page.addView(button("Android应用权限设置",v->startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+getPackageName())))));
        page.addView(button("备用网页界面",v->{try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(api.base())));}catch(Exception error){toast(error.getMessage());}}));
        hint(page,"当前验收手机端口为18765。其他部署通常为8765，请按实际配置修改。启动后台需Termux允许外部应用运行命令。App不重复下载模型或扫描曲库。");
    }
    private void showTab(int index) {
        if(selectedTab==2 && index!=2){preview.stop();cameraWanted=false;}
        selectedTab=index;body.removeAllViews();body.addView(scrolls[index],new LinearLayout.LayoutParams(-1,-1));
        for(int i=0;i<tabs.length;i++){if(tabs[i]!=null){tabs[i].setTextColor(i==index?ACCENT:INK);tabs[i].setTypeface(null,i==index?Typeface.BOLD:Typeface.NORMAL);}}
        if(lastStatus!=null)render(lastStatus,true);
    }
    private void toast(String value){if(!destroyed){notice.setText(value==null?"操作失败":value);Toast.makeText(this,value==null?"操作失败":value,Toast.LENGTH_LONG).show();}}
    private void confirm(String value,Runnable action){new AlertDialog.Builder(this).setMessage(value).setNegativeButton("取消",null).setPositiveButton("确定",(dialog,which)->action.run()).show();}
    private String sizeLabel(long bytes){return String.format(java.util.Locale.ROOT,"%.2f MB",bytes/1048576.0);}
    private JSONObject nativeHealth(){
        JSONObject result=json("sdk",Build.VERSION.SDK_INT);
        try{result.put("app_version",getPackageManager().getPackageInfo(getPackageName(),0).versionName);}catch(Exception ignored){}
        try{
            android.app.ActivityManager.MemoryInfo info=new android.app.ActivityManager.MemoryInfo();((android.app.ActivityManager)getSystemService(ACTIVITY_SERVICE)).getMemoryInfo(info);
            result.put("system_available_bytes",info.availMem);result.put("system_total_bytes",info.totalMem);result.put("system_low_memory",info.lowMemory);
        }catch(Exception ignored){}
        try{
            Intent battery=registerReceiver(null,new android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if(battery!=null){int level=battery.getIntExtra("level",-1),scale=battery.getIntExtra("scale",-1),temp=battery.getIntExtra("temperature",Integer.MIN_VALUE);
                if(level>=0&&scale>0)result.put("battery_percent",Math.min(100,Math.round(level*100f/scale)));
                if(temp!=Integer.MIN_VALUE)result.put("battery_temperature_c",temp/10.0);
                result.put("power_connected",battery.getIntExtra("plugged",0)!=0);
            }
        }catch(Exception ignored){}
        try{result.put("app_microphone_permission",getPackageManager().checkPermission(Manifest.permission.RECORD_AUDIO,getPackageName())==PackageManager.PERMISSION_GRANTED);result.put("app_camera_permission",getPackageManager().checkPermission(Manifest.permission.CAMERA,getPackageName())==PackageManager.PERMISSION_GRANTED);}catch(Exception ignored){}
        return result;
    }
    private void collectDiagnostics(){
        final JSONObject client=nativeHealth();final int port=getPreferences(0).getInt("port",18765);notice.setText("正在读取运行快照，不调用模型、不录音拍照…");
        controls.execute(()->{
            JSONObject backend;
            try{backend=new ApiClient(port).request("api/diagnostics",null);}catch(Exception error){backend=json("backend_available",false,"reason","unreachable_or_unsupported");}
            final JSONObject report=json("schema_version",1,"backend",backend,"client",client);
            handler.post(()->{if(!destroyed){getPreferences(0).edit().putString("last_diagnostics",report.toString()).apply();showDiagnostics(report);}});
        });
    }
    private String memoryLabel(JSONObject object,String key){return object!=null&&object.has(key)?sizeLabel(object.optLong(key)):"未读取到";}
    private void showDiagnostics(JSONObject report){
        JSONObject backend=report.optJSONObject("backend"),client=report.optJSONObject("client");StringBuilder text=new StringBuilder();
        if(backend!=null&&backend.optBoolean("backend_available")){
            JSONObject runtime=backend.optJSONObject("runtime"),memory=backend.optJSONObject("memory"),disk=backend.optJSONObject("disk"),startup=backend.optJSONObject("startup");
            long seconds=runtime==null?0:(long)runtime.optDouble("uptime_s");text.append("后台已运行：").append(seconds/3600).append("小时 ").append(seconds%3600/60).append("分钟\n");
            text.append("系统可用内存：").append(memoryLabel(memory==null?null:memory.optJSONObject("system"),"MemAvailable")).append("\n");
            text.append("后台常驻内存：").append(memoryLabel(memory==null?null:memory.optJSONObject("backend"),"VmRSS")).append("\n");
            text.append("存储可用空间：").append(memoryLabel(disk,"free_bytes")).append("\n");
            if(runtime!=null)text.append("当前任务：").append(runtime.optBoolean("task_active")?"处理中":"空闲").append("；录音会话：").append(runtime.optBoolean("microphone_session_active")?"占用":"未占用").append("\n");
            text.append("自启动脚本：").append(startup!=null&&startup.optBoolean("boot_script_present")&&startup.optBoolean("launcher_present")?"存在":"未确认齐全").append("（不等于开机验收通过）\n");
            JSONArray warnings=backend.optJSONArray("warnings");if(warnings!=null)for(int i=0;i<warnings.length();i++){String code=warnings.optString(i);if(code.equals("storage_low"))text.append("提示：可用空间少于512MB，可先预览清理。\n");if(code.equals("memory_low"))text.append("提示：本次可用内存少于256MB，请结合连续记录观察。\n");if(code.equals("owned_model_exited"))text.append("提示：自建模型进程已退出；本次检查未重新启动它。\n");}
        }else text.append("后台未连接或尚不支持诊断，可在设置检查启动与端口。\n");
        if(client!=null){text.append("App版本：").append(client.optString("app_version","未知")).append("；Android SDK：").append(client.optInt("sdk")).append("\n");if(client.has("battery_percent"))text.append("电量：").append(client.optInt("battery_percent")).append("%\n");if(client.has("battery_temperature_c"))text.append("电池温度：").append(client.optDouble("battery_temperature_c")).append("℃（不是CPU温度）\n");}
        text.append("\n这是一次快照，不会调用模型、录音或相机，也不能证明长期稳定。完整报告只含必要指标，不附带内容与原始日志。");
        new AlertDialog.Builder(this).setTitle("运行诊断快照").setMessage(text.toString()).setPositiveButton("导出JSON",(d,w)->chooseDiagnosticExport()).setNeutralButton("查看报告",(d,w)->{try{TextView view=text(report.toString(2),13);view.setTextIsSelectable(true);ScrollView scroll=new ScrollView(this);scroll.addView(view);new AlertDialog.Builder(this).setTitle("诊断报告预览").setView(scroll).setPositiveButton("关闭",null).show();}catch(Exception ignored){}}).setNegativeButton("关闭",null).show();
    }
    private void chooseDiagnosticExport(){
        String report=getPreferences(0).getString("last_diagnostics","");if(report.isEmpty()){toast("请先生成诊断快照");return;}
        getPreferences(0).edit().putString("pending_diagnostic_export",report).apply();
        Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("application/json");intent.putExtra(Intent.EXTRA_TITLE,"phone-assistant-diagnostics.json");
        try{startActivityForResult(intent,DIAGNOSTIC_EXPORT);}catch(Exception error){toast("无法选择导出位置："+error.getMessage());}
    }
    private void exportDiagnostics(Uri uri){
        final String report=getPreferences(0).getString("pending_diagnostic_export","");if(report.isEmpty()){toast("没有待导出的诊断");return;}
        backupTransfers.execute(()->{
            try{
                try(java.io.OutputStream out=getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new Exception("目标不可写");out.write(report.getBytes("UTF-8"));out.flush();}
                handler.post(()->toast("诊断JSON已导出，不包含对话、文档、路径或原始日志"));
            }catch(Exception error){handler.post(()->toast("诊断导出未完成，目标文件可能不完整，请删除后重试"));}
        });
    }
    private boolean backupTransferReady(){
        if(lastStatus==null||!lastStatus.optBoolean("backup_transfer_supported")){toast("请更新并重启后台，检测连接后再传输备份");return false;}return true;
    }
    private void chooseBackupImport(){
        if(!backupTransferReady())return;
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("*/*");
        try{startActivityForResult(intent,BACKUP_IMPORT);}catch(Exception error){toast("无法打开文件选择器："+error.getMessage());}
    }
    private void chooseBackupExport(String id){
        if(!backupTransferReady())return;
        Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("application/zip");intent.putExtra(Intent.EXTRA_TITLE,"phone-assistant-"+id);
        getPreferences(0).edit().putString("backup_export_id",id).apply();
        try{startActivityForResult(intent,BACKUP_EXPORT);}catch(Exception error){getPreferences(0).edit().remove("backup_export_id").apply();toast("无法选择保存位置："+error.getMessage());}
    }
    private void transferBackup(Uri uri,boolean exporting,String id){
        final int port=getPreferences(0).getInt("port",18765);
        notice.setText(exporting?"正在下载并校验备份，然后写入所选位置…":"正在校验导入备份，不会覆盖现有数据…");
        backupTransfers.execute(()->{
            java.io.File local=null;
            try{
                local=java.io.File.createTempFile("backup-",".zip",getCacheDir());ApiClient client=new ApiClient(port);String message;
                if(exporting){
                    client.downloadBackup(id,local);
                    if(destroyed||Thread.currentThread().isInterrupted())throw new Exception("传输已中止");
                    try(java.io.InputStream in=new java.io.FileInputStream(local);java.io.OutputStream out=getContentResolver().openOutputStream(uri,"w")){
                        if(out==null)throw new Exception("无法写入所选位置");BackupIO.copy(in,out,BackupIO.MAX_BYTES,null);
                    }
                    message="备份导出完成。若保存在手机内部，请再复制到电脑或移动存储设备。";
                }else{
                    try(java.io.InputStream in=getContentResolver().openInputStream(uri);java.io.OutputStream out=new java.io.FileOutputStream(local)){
                        if(in==null)throw new Exception("无法读取所选文件");BackupIO.copy(in,out,BackupIO.MAX_BYTES,null);
                    }
                    JSONObject imported=client.uploadBackup(local);message="备份已导入并校验："+imported.optString("id")+"；现有数据未覆盖。可在备份列表查看恢复说明。";
                }
                final String feedback=message;handler.post(()->toast(feedback));
            }catch(Exception error){handler.post(()->toast((exporting?"导出未完成，目标位置可能留下不完整ZIP，请删除后重试：":"导入未确认，请先查看备份列表再决定是否重试：")+error.getMessage()));}
            finally{if(local!=null)local.delete();}
        });
    }
    private void showRestoreInstructions(String id){
                request("api/maintenance",json("action","restore_preview","id",id),result->{
                    TextView instructions=text("备份校验通过。恢复会覆盖其中的配置、曲库索引及文档库，须先停止后台。在Termux项目目录执行下列命令。先运行不带 --apply 的版本预览；确认后加 --apply 执行。执行前会自动保存当前状态的备份。完成后重新启动后台。\n\npython scripts/maintain-local.py --config '"+getPreferences(0).getString("config",LIVE+"config.json").replace("'","'\\''")+"' --restore "+id+"\n\n执行时追加： --apply",14);instructions.setTextIsSelectable(true);
                    ScrollView scroll=new ScrollView(this);scroll.addView(instructions);new AlertDialog.Builder(this).setTitle("离线恢复说明").setView(scroll).setPositiveButton("关闭",null).show();
                });
    }
    private void showBackups(){
        request("api/maintenance",json("action","list"),r->{
            JSONArray list=r.optJSONArray("backups");if(list==null||list.length()==0){toast("尚无本机备份");return;}
            String[] names=new String[list.length()];for(int i=0;i<names.length;i++){JSONObject item=list.optJSONObject(i);names[i]=item.optString("id")+" · "+sizeLabel(item.optLong("bytes"));}
            new AlertDialog.Builder(this).setTitle("选择本机备份").setItems(names,(d,w)->{
                String selected=list.optJSONObject(w).optString("id");
                new AlertDialog.Builder(this).setTitle(selected).setItems(new String[]{"导出ZIP到所选位置","校验并查看恢复说明"},(dialog,choice)->{if(choice==0)chooseBackupExport(selected);else showRestoreInstructions(selected);}).setNegativeButton("取消",null).show();
            }).setNegativeButton("关闭",null).show();
        });
    }
    private void previewCleanup(){
        request("api/maintenance",json("action","cleanup_preview"),r->{
            JSONArray folders=r.optJSONArray("folders");if(folders==null||folders.length()==0){toast("没有符合条件的旧任务文件");return;}
            StringBuilder details=new StringBuilder(r.optString("note")).append("\n\n共 ").append(folders.length()).append(" 个目录，文件大小合计 ").append(sizeLabel(r.optLong("bytes"))).append("。删除后无法通过本机备份恢复这些录音和照片。\n");
            for(int i=0;i<folders.length();i++){JSONObject item=folders.optJSONObject(i);details.append("\n").append(item.optString("id")).append(" · ").append(sizeLabel(item.optLong("bytes")));}
            confirm(details.toString(),()->request("api/maintenance",json("action","cleanup_apply","confirmation",r.optString("confirmation")),done->toast("已清理 "+done.optInt("deleted_folders")+" 个旧任务目录，文件大小合计 "+sizeLabel(done.optLong("bytes")))));
        });
    }
    private void hideKeyboard(){((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(input.getWindowToken(),0);input.clearFocus();}
    private void request(String path,JSONObject data,Response callback) { request(path,data,callback,false); }
    private void request(String path,JSONObject data,Response callback,boolean quiet) {
        if(destroyed)return;
        network.execute(()->{
            try{JSONObject result=api.request(path,data);handler.post(()->{if(!destroyed)callback.received(result);});}
            catch(Exception error){if(!quiet)handler.post(()->{if(path.startsWith("api/system-asr")||path.equals("api/audio/status")||path.equals("api/wake"))systemSpeechPending=false;toast("操作失败："+error.getMessage());});}
        });
    }
    private void post(String path,JSONObject data){request(path,data,result->{notice.setText(result.has("id")?"已提交，结果显示在当前功能的任务列表":"操作已完成");poll();});}
    private JSONObject confirmationPayload(String id,String value){
        JSONObject data=json("source",id,"text",value,"stream_response",streamReply.isChecked());
        if(streamReply.isChecked()&&lastStatus!=null&&lastStatus.optBoolean("reply_style_supported"))try{data.put("reply_style",replyStyle.getSelectedItemPosition()==1?"detailed":"brief");}catch(Exception error){throw new IllegalArgumentException(error);}
        return data;
    }
    private void chooseReplyFocus(JSONObject task){
        if(!streamReply.isChecked()){toast("请开启边生成边播报，再按角度补充");return;}
        JSONArray topics=task.optJSONArray("expansion_topics");
        final String[] labels=new String[topics==null?3:Math.min(6,topics.length())];
        String[] choices=new String[labels.length+1];String[] fallback={"补充背景","举例说明","解释细节"};
        for(int i=0;i<labels.length;i++){
            JSONObject item=topics==null?null:topics.optJSONObject(i);
            labels[i]=item==null?fallback[i%fallback.length]:item.optString("label");
            choices[i]=labels[i]+(item!=null&&!item.isNull("task")?"（已提交）":"");
        }
        choices[labels.length]="自定义角度…";
        new AlertDialog.Builder(this).setTitle("想进一步了解哪方面？").setItems(choices,(dialog,index)->{
            if(index<labels.length){submitReplyFocus(task.optString("id"),labels[index]);return;}
            EditText angle=new EditText(this);angle.setSingleLine(true);angle.setHint("写下想深入了解的具体方面");angle.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(30)});
            new AlertDialog.Builder(this).setTitle("自定义补充角度（最多30字）").setView(angle).setNegativeButton("取消",null).setPositiveButton("补充",(d,w)->{String value=angle.getText().toString().trim();if(value.isEmpty()){toast("请填写补充角度");return;}submitReplyFocus(task.optString("id"),value);}).show();
        }).setNegativeButton("取消",null).show();
    }
    private void submitReplyFocus(String source,String focus){
        request("api/reply/expand",json("source",source,"focus",focus),r->{
            notice.setText("已提交角度："+focus+"；同一卡片的相同角度不会重复提交");poll();
            if(r.optString("state").equals("succeeded"))new AlertDialog.Builder(this).setTitle("该角度已回答").setMessage(r.optString("result")).setPositiveButton("关闭",null).show();
        });
    }
    private void command(String value,String mode){
        if(mode.equals("voice_vosk")){
            if(lastStatus==null||!lastStatus.optBoolean("vosk_preview_supported")||!lastStatus.optBoolean("vosk_preview_ready")){toast("Vosk试用资源尚未就绪，请完成配置并重启后台");return;}
            long started=android.os.SystemClock.elapsedRealtime();
            getSharedPreferences("termux_vosk_latency",MODE_PRIVATE).edit().clear().putLong("client_started_ms",started).putString("phase","submitting").apply();
            request("api/command",json("text",value,"mode","voice","asr_engine","vosk","review_transcript",true),r->{getSharedPreferences("termux_vosk_latency",MODE_PRIVATE).edit().putString("task_id",r.optString("id")).putString("phase","queued").apply();notice.setText("Vosk录音已提交，请等待结果");poll();});return;
        }
        JSONObject data=json("text",value,"mode",mode);if((mode.equals("text")||mode.equals("voice"))&&streamReply.isChecked()){if(lastStatus==null||!lastStatus.optBoolean("stream_reply_supported")){toast("请先更新并重启后台，再使用边生成边播报");return;}try{data.put("stream_response",true);if(lastStatus.optBoolean("reply_style_supported"))data.put("reply_style",replyStyle.getSelectedItemPosition()==1?"detailed":"brief");}catch(Exception error){throw new IllegalArgumentException(error);}}if(mode.equals("voice")&&reviewVoice.isChecked()){if(lastStatus==null||!lastStatus.optBoolean("voice_review_supported")){toast("当前后台尚未确认支持文字核对，请更新并重启后台后检测连接");return;}try{data.put("review_transcript",true);}catch(Exception error){throw new IllegalArgumentException(error);}}post("api/command",data);
    }
    private void searchMusic(){JSONObject filters=new JSONObject();EditText[] fields={artist,album,genre,year,format};String[] names={"artist","album","genre","year","format"};try{for(int i=0;i<fields.length;i++){String value=fields[i].getText().toString().trim();if(!value.isEmpty())filters.put(names[i],value);}}catch(Exception ignored){}post("api/music/search",json("query",query.getText().toString(),"filters",filters));}
    private void poll(){
        if(destroyed||polling)return;polling=true;
        network.execute(()->{
            try{JSONObject result=api.request("api/status",null);handler.post(()->{polling=false;if(!destroyed){connection.setText("本机后台在线 · "+activityLabel(result));lastStatus=result;render(result,false);}});}
            catch(Exception error){handler.post(()->{polling=false;if(!destroyed)connection.setText("后台未连接 · 请在设置中启动或检查端口");});}
        });
        if(selectedTab==1)refreshMusic();
    }
    private void refreshMusic(){
        request("api/music/info",null,result->{JSONObject scan=result.optJSONObject("last_scan");String details=scan==null?"":"\n上次更新：新增 "+scan.optInt("added")+"，更新 "+scan.optInt("updated")+"，移除失效 "+scan.optInt("removed")+"，未变 "+scan.optInt("unchanged")+"；读取异常 "+scan.optInt("error_count");libraryState.setText("媒体库 "+result.optInt("count")+" 首 · "+result.optString("root")+details);},true);
        request("api/music/queue",null,result->{String path=result.optString("path","");playerState.setText(path.isEmpty()?"当前没有播放":(result.optBoolean("paused")?"已暂停 · ":"正在播放 · ")+path.substring(path.lastIndexOf('/')+1));},true);
    }
    private String phase(String value){
        if(value.startsWith("preparing_recording_"))return "准备录音，请等待就绪";
        if(value.startsWith("finalizing_recording_"))return "正在结束录音，暂勿继续说话";
        switch(value){case "recording_wake":return "正在录制唤醒词";case "recording_command":return "请说指令，正在录音";case "recognizing_wake":return "识别唤醒词中，暂未收音";case "recognizing_command":return "识别指令中，暂未收音";case "preparing_wake":return "准备监听唤醒词";case "preparing_command":return "准备录制指令";case "music_paused_listener":return "音乐播放中，暂停监听";case "reading_paused_listener":return "文件朗读中，暂停唤醒采音";case "busy":return "正在处理任务";case "error":return "监听异常";default:return value;}
    }
    private String modelReadyLabel(JSONObject state){
        JSONObject preparation=state.optJSONObject("llm_preparation");String value=preparation==null?"":preparation.optString("phase");
        if(value.equals("scheduled")||value.equals("preparing"))return "模型准备中";
        if(value.equals("ready"))return "待命 · 模型已就绪";
        if(value.equals("error"))return "待命 · 模型准备失败，可重试";
        if(value.equals("on_demand"))return "待命 · 模型按需加载";
        return "待命";
    }
    private String taskLabel(JSONObject task){if(task.optBoolean("cancel_requested")&&(task.optString("state").equals("running")||task.optString("state").equals("queued")))return "正在停止 · 请稍候";return TaskPresentation.label(task.optString("state"),task.optString("stage"),task.optString("tts_status"),task.optBoolean("transcript_only"),task.has("confirmed_task"),task.optBoolean("response_truncated"));}
    private String activityLabel(JSONObject state){
        if(state.optBoolean("maintenance_active"))return "数据维护中 · 请等待完成";
        if(state.optBoolean("system_asr_active"))return "录音会话进行中，请查看录音窗口";
        JSONArray tasks=state.optJSONArray("tasks");String current=state.optString("current_task","");
        if(tasks!=null){
            for(int i=tasks.length()-1;i>=0;i--){JSONObject task=tasks.optJSONObject(i);if(task!=null&&task.optString("id").equals(current))return taskLabel(task);}
            for(int i=tasks.length()-1;i>=0;i--){JSONObject task=tasks.optJSONObject(i);if(task!=null&&task.optString("state").equals("queued"))return "任务排队中";}
            for(int i=tasks.length()-1;i>=0;i--){JSONObject task=tasks.optJSONObject(i);if(task!=null&&task.optBoolean("transcript_only")&&task.optString("state").equals("succeeded")&&!task.has("confirmed_task"))return "等待核对识别文字 · 尚未执行";}
        }
        return modelReadyLabel(state);
    }
    private void render(JSONObject state,boolean force){
        replyStyle.setEnabled(state.optBoolean("reply_style_supported"));
        JSONObject wake=state.optJSONObject("wake");if(wake!=null)wakeState.setText((wake.optBoolean("enabled")?"唤醒已开启 · ":"唤醒已关闭 · ")+phase(wake.optString("phase"))+(wake.optString("error").isEmpty()?"":" · "+wake.optString("error")));
        boolean busy=state.optBoolean("maintenance_active")||state.optBoolean("system_asr_active",false)||!state.isNull("current_task");record.setEnabled(!busy);recordMusic.setEnabled(!busy);recordVosk.setEnabled(!busy&&state.optBoolean("vosk_preview_supported")&&state.optBoolean("vosk_preview_ready"));
        recordPcm.setEnabled(!busy&&state.optBoolean("pcm_capture_supported")&&state.optBoolean("vosk_preview_ready"));
        JSONArray tasks=state.optJSONArray("tasks");if(tasks==null)return;
        for(int i=0;i<tasks.length();i++){
            JSONObject task=tasks.optJSONObject(i);if(task==null)continue;String terminal=task.optString("state");
            if(!terminal.equals("succeeded")&&!terminal.equals("failed")&&!terminal.equals("cancelled"))continue;
            String prefsName=task.optString("mode").equals("voice_pcm")?"pcm_capture_diagnostic":"termux_vosk_latency";
            SharedPreferences timing=getSharedPreferences(prefsName,MODE_PRIVATE);
            if(task.optString("id").equals(timing.getString("task_id",""))&&!timing.contains("preview_latency_ms")){
                long duration=android.os.SystemClock.elapsedRealtime()-timing.getLong("client_started_ms",0);
                if(duration>=0&&duration<600000)timing.edit().putLong("preview_latency_ms",duration).putString("phase",terminal.equals("succeeded")?"preview_ready":"failed").putString("task_error",task.optString("error")).apply();
            }
        }
        String signature=tasks.toString();if(!force&&signature.equals(lastSignature))return;
        View focus=getCurrentFocus();if(focus instanceof EditText && focus!=input && focus!=query && selectedTab!=3)return;
        lastSignature=signature;
        for(LinearLayout feed:feeds)feed.removeAllViews();
        int[] count={0,0,0};
        for(int i=tasks.length()-1;i>=0;i--){JSONObject task=tasks.optJSONObject(i);if(task==null)continue;
            String mode=task.optString("mode"),value=task.optString("text");
            boolean image=mode.equals("camera")||mode.equals("translate_text")||task.has("image")||task.has("original")||value.startsWith("拍照")||value.equals("读字");
            boolean music=task.has("music_candidates")||mode.equals("voice_music")||mode.equals("library")||mode.equals("music_retry")||value.contains("音乐")||value.startsWith("@music-");
            if(count[0]++<8)addTask(feeds[0],task);
            if(music&&count[1]++<8)addTask(feeds[1],task);
            if(image&&count[2]++<5)addTask(feeds[2],task);
        }
    }
    private void addTask(LinearLayout parent,JSONObject task){
        String id=task.optString("id"),state=task.optString("state");
        LinearLayout card=column();card.setPadding(dp(12),dp(12),dp(12),dp(12));card.setBackgroundColor(Color.WHITE);
        LinearLayout.LayoutParams space=new LinearLayout.LayoutParams(-1,-2);space.topMargin=dp(12);parent.addView(card,space);
        String status=taskLabel(task);
        card.addView(text(status+" · "+task.optString("text","语音输入"),14));
        if(task.optString("asr_engine_effective").equals("vosk"))hint(card,"Vosk离线识别结果，请核对后执行");
        if(task.optBoolean("transcript_only")&&state.equals("succeeded")){
            hint(card,"识别文字，尚未执行。请特别核对地名、人名和曲名。");
            EditText editor=field(card,"核对后的指令",true);editor.setText(drafts.containsKey(id)?drafts.get(id):task.optString("text"));
            editor.addTextChangedListener(new TextWatcher(){public void beforeTextChanged(CharSequence s,int start,int count,int after){}public void onTextChanged(CharSequence s,int start,int before,int count){rememberTextDraft(id,"voice",s.toString(),task.optString("text"));}public void afterTextChanged(Editable e){}});
            Button send=button(task.has("confirmed_task")?"已发送核对文字":"发送核对后的文字",null);send.setEnabled(!task.has("confirmed_task"));
            send.setOnClickListener(v->{if(streamReply.isChecked()&&(lastStatus==null||!lastStatus.optBoolean("stream_reply_supported"))){toast("请先更新后台，或关闭边生成边播报");return;}String value=editor.getText().toString().trim();if(value.isEmpty()){toast("请先填写指令");return;}send.setEnabled(false);
                request("api/voice/confirm",confirmationPayload(id,value),r->{hideKeyboard();input.requestFocus();notice.setText("核对文字已提交");poll();});
                handler.postDelayed(()->{if(!destroyed&&send.getText().toString().equals("发送核对后的文字"))send.setEnabled(true);},5000);
            });card.addView(send);
        }
        String result=task.optString("result"),error=task.optString("error"),warning=task.optString("warning");
        if(!result.isEmpty()){TextView answer=text(result,18);answer.setTextIsSelectable(true);answer.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);card.addView(answer);}
        JSONObject imageOptions=task.optJSONObject("options");String imageAction=imageOptions==null?"":imageOptions.optString("action");
        if(!result.isEmpty()&&(task.has("original")||task.optString("mode").equals("translate_text")||imageAction.equals("describe"))){buttons(card,new String[]{"复制结果","保存结果TXT"},v->copyText(result),v->chooseTextExport(result,"ocr-result.txt"));card.addView(button("将结果加入书架",v->addTextToBooks(result,"识别或翻译结果")));}
        if(task.has("edited_from"))hint(card,"此结果来自编辑后的照片副本，原照片保留。");
        if(!error.isEmpty()){card.addView(text("原因："+error,16));hint(card,TaskPresentation.recovery(error,!result.isEmpty()));}if(!warning.isEmpty())hint(card,warning);
        JSONObject scanReport=task.optJSONObject("catalog");
        if(scanReport!=null&&scanReport.optInt("error_count")>0){
            card.addView(button("查看曲库读取异常",v->{
                JSONArray errors=scanReport.optJSONArray("metadata_errors");StringBuilder details=new StringBuilder("本次读取异常 "+scanReport.optInt("error_count")+" 项，最多显示20项。原有标签尽量保留，下次更新会重试标签读取。\n");
                if(errors!=null)for(int i=0;i<errors.length();i++){JSONObject item=errors.optJSONObject(i);if(item!=null)details.append("\n").append(item.optString("file")).append("：").append(item.optString("error")).append("\n");}
                new AlertDialog.Builder(this).setTitle("曲库读取异常").setMessage(details.toString()).setPositiveButton("关闭",null).show();
            }));
        }
        JSONObject policy=task.optJSONObject("reply_policy");
        if(state.equals("succeeded")&&task.optBoolean("response_streaming")&&policy!=null&&lastStatus!=null&&lastStatus.optBoolean("reply_expand_supported")){
            if(lastStatus.optBoolean("reply_focus_supported")){
                card.addView(button("选择补充角度",v->chooseReplyFocus(task)));
            }else{
                String label=task.has("expanded_task")?"已提交补充":policy.optString("mode").equals("brief")?"详细展开":"继续补充";
                Button expand=button(label,v->{
                    if(!streamReply.isChecked()){toast("请开启边生成边播报，再补充完整句内容");return;}
                    v.setEnabled(false);request("api/reply/expand",json("source",id),r->{notice.setText("已提交补充");poll();});
                    handler.postDelayed(()->{if(!destroyed&&!task.has("expanded_task"))v.setEnabled(true);},5000);
                });expand.setEnabled(!task.has("expanded_task"));card.addView(expand);
            }
        }
        JSONArray candidates=task.optJSONArray("music_candidates");
        if(candidates!=null){
            hint(card,"命中 "+task.optInt("music_total",candidates.length())+" 首，显示最多10首；可点击或说出编号选择。");
            card.addView(button("播放列表全部",v->post("api/music/select",json("source",id,"choice","all"))));
            for(int i=0;i<Math.min(10,candidates.length());i++){JSONObject item=candidates.optJSONObject(i);if(item==null)continue;final String number=String.valueOf(i+1);
                card.addView(button(number+". "+item.optString("title")+" · "+item.optString("artist"),v->post("api/music/select",json("source",id,"choice",number))));
                card.addView(button("设置检索别名",v->{EditText aliases=new EditText(this);aliases.setText(item.optString("aliases"));new AlertDialog.Builder(this).setTitle("多个别名用 | 分隔").setView(aliases).setNegativeButton("取消",null).setPositiveButton("保存",(dialog,which)->post("api/music/alias",json("source",id,"track_id",item.optString("id"),"aliases",aliases.getText().toString()))).show();}));
            }
        }
        String original=task.optString("original");
        if(!original.isEmpty()){
            hint(card,"识别原文（可修改后再翻译）");EditText editor=field(card,"待翻译原文",true);editor.setText(drafts.containsKey(id)?drafts.get(id):original);
            editor.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);
            editor.addTextChangedListener(new TextWatcher(){public void beforeTextChanged(CharSequence s,int start,int count,int after){}public void onTextChanged(CharSequence s,int start,int before,int count){rememberTextDraft(id,"ocr",s.toString(),original);}public void afterTextChanged(Editable e){}});
            card.addView(button("选择翻译目标",v->chooseTranslationTarget()));
            card.addView(button("翻译原文 · "+LANG_NAMES[language.getSelectedItemPosition()],v->{editor.clearFocus();translateText(editor.getText().toString(),false);}));
            card.addView(button("恢复识别原文",v->{editor.setText(original);notice.setText("已恢复识别原文，请核对后点击翻译。");}));
            card.addView(button("原文外文译中文",v->{editor.clearFocus();translateText(editor.getText().toString(),true);}));
            buttons(card,new String[]{"复制当前原文","保存当前原文TXT"},v->copyText(editor.getText().toString()),v->chooseTextExport(editor.getText().toString(),"ocr-original.txt"));
            card.addView(button("将当前原文加入书架",v->addTextToBooks(editor.getText().toString(),"识别文字")));
            hint(card,"修改会保存在本机草稿；原始识别记录保留。长期留存可保存TXT或加入书架。");
        }
        if(task.has("image")){
            card.addView(button("查看照片",v->showImage(task.optString("image"))));
            card.addView(button("裁剪 / 旋转后识别",v->{if(lastStatus==null||!lastStatus.optBoolean("photo_editor_supported")){toast("请更新并重启后台，再使用照片编辑");return;}startActivityForResult(new Intent(this,PhotoEditorActivity.class).putExtra("port",getPreferences(0).getInt("port",18765)).putExtra("image_path",task.optString("image")).putExtra("options",imageOptions("ocr").toString()),PHOTO_EDIT);}));
            card.addView(button("重新取景拍照",v->{showTab(2);startCamera();cameraState.setText("请对准目标，再选择拍照；旧照片保留。");}));
            buttons(card,new String[]{"读这张照片","翻译这张照片"},v->photoAction("ocr",id),v->photoAction("translate",id));
            card.addView(button("这张照片外文译中文",v->photoAction("translate_zh",id)));
        }
        if(modeIsVoice(task))card.addView(button("完整窗口重新找歌（较慢）",v->post("api/music/retry",json("source",id))));
        if(state.equals("running")||state.equals("queued"))card.addView(button("取消任务",v->post("api/cancel",json("task_id",id))));
    }
    private boolean modeIsVoice(JSONObject task){String mode=task.optString("mode");return !task.optBoolean("transcript_only")&&(mode.equals("voice")||mode.equals("voice_music")||mode.equals("music_retry"));}
    private void refreshTextDraftCards(){View focus=getCurrentFocus();if(focus instanceof EditText)focus.clearFocus();hideKeyboard();lastSignature="";poll();}
    private void loadTextDrafts(){
        try{String snapshot=getSharedPreferences("text-drafts",0).getString("snapshot","");if(snapshot.length()>1500000)throw new Exception("草稿缓存过大");textDrafts=LocalTextDrafts.decode(android.util.Base64.decode(snapshot,android.util.Base64.DEFAULT));for(LocalTextDrafts.Entry e:textDrafts.entries())drafts.put(e.id,e.text);}
        catch(Exception error){draftStorageBlocked=true;handler.post(()->{if(!destroyed)toast("本机草稿读取失败，原缓存保留；请在草稿箱查看处理");});}
    }
    private void flushTextDrafts(){
        handler.removeCallbacks(saveDraftSnapshot);if(!draftsDirty||draftStorageBlocked)return;
        try{String snapshot=android.util.Base64.encodeToString(textDrafts.encode(),android.util.Base64.NO_WRAP);getSharedPreferences("text-drafts",0).edit().putString("snapshot",snapshot).apply();draftsDirty=false;}
        catch(Exception error){draftStorageBlocked=true;toast("草稿自动保存未完成，请保存TXT留存修改");}
    }
    private void rememberTextDraft(String id,String kind,String value,String original){
        drafts.put(id,value);
        if(draftStorageBlocked){if(draftWarnings.add(id))toast("草稿自动保存暂停，请保存TXT留存修改");return;}
        if(value.equals(original)){textDrafts.remove(id);drafts.remove(id);}
        else if(!textDrafts.put(id,kind,value,Math.max(0,System.currentTimeMillis()))){if(draftWarnings.add(id))toast("草稿超出数量或文字上限，未保存本次修改；请保存TXT或整理草稿箱");return;}
        draftWarnings.remove(id);draftsDirty=true;handler.removeCallbacks(saveDraftSnapshot);handler.postDelayed(saveDraftSnapshot,1000);
    }
    private void showTextDrafts(){
        flushTextDrafts();final java.util.List<LocalTextDrafts.Entry> entries=textDrafts.entries();String[] labels=new String[entries.size()];
        for(int i=0;i<entries.size();i++){LocalTextDrafts.Entry e=entries.get(i);int end=e.text.offsetByCodePoints(0,Math.min(32,e.text.codePointCount(0,e.text.length())));labels[i]=(e.kind.equals("voice")?"语音核对":"识别原文")+" · "+new java.text.SimpleDateFormat("MM-dd HH:mm",java.util.Locale.CHINA).format(new java.util.Date(e.modified))+"\n"+(e.text.isEmpty()?"（空白草稿）":e.text.substring(0,end));}
        AlertDialog.Builder dialog=new AlertDialog.Builder(this).setTitle("本机草稿 · "+entries.size()+" / 10");
        if(entries.isEmpty())dialog.setMessage(draftStorageBlocked?"草稿缓存读取失败，已保留原缓存。可确认清空后重新启用自动保存。":"语音核对或OCR修改后自动保留。不会自动发送；长期材料建议保存TXT或加入书架。");
        else dialog.setItems(labels,(d,w)->useTextDraft(entries.get(w)));
        dialog.setNegativeButton("关闭",null).setPositiveButton("清空草稿",(d,w)->new AlertDialog.Builder(this).setTitle("清空本机文字草稿？").setMessage("将移除本机草稿；书架、原任务和原照片保留。需要的内容请先保存TXT。").setNegativeButton("取消",null).setPositiveButton("清空",(confirm,which)->{textDrafts=new LocalTextDrafts();drafts.clear();draftStorageBlocked=false;draftWarnings.clear();draftsDirty=true;flushTextDrafts();refreshTextDraftCards();toast("本机草稿已清空");}).show()).show();
    }
    private void useTextDraft(LocalTextDrafts.Entry entry){
        String[] actions={"编辑草稿","填入对话框（不发送）","复制文字","保存TXT","加入书架","移除这份草稿"};
        new AlertDialog.Builder(this).setTitle("文字草稿").setItems(actions,(d,choice)->{
            if(choice==0){EditText editor=new EditText(this);editor.setMinLines(4);editor.setText(entry.text);editor.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);AlertDialog edit=new AlertDialog.Builder(this).setTitle("编辑本机草稿").setView(editor).setNegativeButton("取消",null).setPositiveButton("保存",null).create();edit.setOnShowListener(shown->edit.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String value=editor.getText().toString();if(draftStorageBlocked||!textDrafts.put(entry.id,entry.kind,value,Math.max(0,System.currentTimeMillis()))){editor.setError("未保存，请缩短文字或整理草稿箱；也可先保存TXT");return;}drafts.put(entry.id,value);draftsDirty=true;flushTextDrafts();refreshTextDraftCards();edit.dismiss();}));edit.show();}
            else if(choice==1){if(entry.text.length()>4000){toast("文字超过对话上限，请编辑需要的段落或保存TXT");return;}showTab(0);input.setText(entry.text);input.requestFocus();notice.setText("已填入草稿，核对后请手动发送");}
            else if(choice==2)copyText(entry.text);else if(choice==3)chooseTextExport(entry.text,"text-draft.txt");else if(choice==4)addTextToBooks(entry.text,"本机文字草稿");
            else new AlertDialog.Builder(this).setTitle("移除这份本机草稿？").setMessage("原任务识别文字和书架内容保留。").setNegativeButton("取消",null).setPositiveButton("移除",(confirm,which)->{textDrafts.remove(entry.id);drafts.remove(entry.id);draftsDirty=true;flushTextDrafts();refreshTextDraftCards();}).show();
        }).setNegativeButton("关闭",null).show();
    }
    private boolean readerTextImporting;
    private void addTextToBooks(String value,String defaultTitle){
        if(readerTextImporting){toast("正在加入书架，请稍候");return;}
        final byte[] snapshot;
        try{snapshot=ReaderTextDocument.encode(value);}catch(Exception error){toast(error.getMessage());return;}
        EditText title=new EditText(this);title.setSingleLine(true);title.setText(defaultTitle);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("将当前文字加入书架").setMessage("保存点击时的文字；同样内容复用已有条目和进度。加入后不会自动朗读。").setView(title).setNegativeButton("取消",null).setPositiveButton("加入书架",null).create();
        dialog.setOnShowListener(d->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            if(readerTextImporting){toast("正在加入书架，请稍候");return;}
            final String name;try{name=ReaderTextDocument.name(title.getText().toString());}catch(Exception error){title.setError(error.getMessage());return;}
            final int port=getPreferences(0).getInt("port",18765);readerTextImporting=true;dialog.dismiss();toast("正在加入书架…");
            backupTransfers.execute(()->{java.io.File file=null;try{
                file=java.io.File.createTempFile("reader-text-",".txt",getCacheDir());try(java.io.OutputStream out=new java.io.FileOutputStream(file)){out.write(snapshot);}
                JSONObject added=new ApiClient(port).uploadDocument(file,name);String id=added.getString("id");if(!id.matches("[0-9a-f]{64}"))throw new Exception("书架响应无效");
                handler.post(()->{readerTextImporting=false;if(destroyed)return;new AlertDialog.Builder(this).setTitle("文字已在书架中").setMessage(added.optString("title")+"\n可继续使用书签和阅读进度。").setNegativeButton("稍后阅读",null).setPositiveButton("打开朗读页",(opened,which)->startActivity(new Intent(this,ReaderActivity.class).putExtra("port",port).putExtra("book_id",id))).show();});
            }catch(Exception error){handler.post(()->{readerTextImporting=false;if(!destroyed)toast("加入未确认，请先查看书架再重试："+error.getMessage());});}finally{if(file!=null)file.delete();}});
        }));dialog.show();
    }
    private void copyText(String value){
        if(value.isEmpty()){toast("没有可复制的文字");return;}if(value.length()>50000){toast("文字较长，请使用保存TXT；不会截断复制");return;}
        try{((android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(android.content.ClipData.newPlainText("识别文字",value));toast("当前文字已复制");}catch(Exception error){toast("复制未完成，可改用保存TXT");}
    }
    private java.io.File pendingTextFile(){
        try{String name=getPreferences(0).getString("pending_ocr_text","");java.io.File file=new java.io.File(getCacheDir(),name);if(!name.startsWith("ocr-export-")||!name.endsWith(".txt")||!file.getCanonicalFile().getParentFile().equals(getCacheDir().getCanonicalFile()))return null;return file;}catch(Exception error){return null;}
    }
    private void chooseTextExport(String value,String name){
        java.io.File staged=null;
        try{
            byte[] content=PlainTextExport.encode(value);staged=java.io.File.createTempFile("ocr-export-",".txt",getCacheDir());
            try(java.io.OutputStream out=new java.io.FileOutputStream(staged)){out.write(content);}
            java.io.File old=pendingTextFile();if(old!=null)old.delete();getPreferences(0).edit().putString("pending_ocr_text",staged.getName()).apply();
            Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("text/plain");intent.putExtra(Intent.EXTRA_TITLE,name);startActivityForResult(intent,OCR_TEXT_EXPORT);
        }catch(Exception error){if(staged!=null)staged.delete();getPreferences(0).edit().remove("pending_ocr_text").apply();toast("未保存："+error.getMessage());}
    }
    private void finishTextExport(Uri uri){
        final java.io.File file=pendingTextFile();getPreferences(0).edit().remove("pending_ocr_text").apply();
        if(uri==null){if(file!=null)file.delete();toast("已取消保存，原始识别结果未改变");return;}
        if(file==null||!file.isFile()){toast("待保存文字已失效，请重新选择保存TXT");return;}
        backupTransfers.execute(()->{
            try{
                try(java.io.InputStream in=new java.io.FileInputStream(file);java.io.OutputStream out=getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new Exception("无法写入目标");BackupIO.copy(in,out,PlainTextExport.MAX_BYTES,null);}
                handler.post(()->toast("当前文字已保存为UTF-8 TXT"));
            }catch(Exception error){handler.post(()->toast("保存未完成，目标可能不完整，请删除后重试"));}finally{file.delete();}
        });
    }
    private void showImage(String path){
        network.execute(()->{try{byte[] bytes=api.image(path);BitmapFactory.Options options=new BitmapFactory.Options();options.inSampleSize=2;Bitmap bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.length,options);if(bitmap==null)throw new Exception("照片无法解码");handler.post(()->{if(destroyed){bitmap.recycle();return;}ImageView image=new ImageView(this);image.setImageBitmap(bitmap);image.setAdjustViewBounds(true);AlertDialog dialog=new AlertDialog.Builder(this).setTitle("拍摄照片").setView(image).setPositiveButton("关闭",null).create();dialog.setOnDismissListener(d->{image.setImageDrawable(null);bitmap.recycle();});dialog.show();});}catch(Exception error){handler.post(()->toast(error.getMessage()));}});
    }
    private void chooseTranslationTarget(){
        new AlertDialog.Builder(this).setTitle("将中文 / 原文翻译为")
            .setSingleChoiceItems(LANG_NAMES,language.getSelectedItemPosition(),(dialog,which)->{
                language.setSelection(which);
                getPreferences(0).edit().putInt("language",which).apply();
                notice.setText("翻译目标已设为："+LANG_NAMES[which]+"。请核对原文后点击翻译。");
                lastSignature="";dialog.dismiss();poll();
            }).setNegativeButton("取消",null).show();
    }
    private String source(){int index=sourceLanguage.getSelectedItemPosition();return LANG_CODES[index<0?0:index];}
    private void translateText(String value,boolean reverse){
        if(value==null || value.trim().isEmpty()){
            notice.setText("还没有待翻译文字。请先输入或粘贴原文；翻译照片文字时，请在识字结果卡片中点击“翻译原文”。");
            toast("原文为空，请先填写待翻译文字");return;
        }
        if(value.length()>4000){notice.setText("原文超过4000字，请分段翻译。");return;}
        post("api/translate",json("text",value,"target_language",reverse?"zh":target(),"source_language",source()));
    }
    private String target(){int position=language.getSelectedItemPosition();return LANG_CODES[position<0?0:position];}
    private JSONObject imageOptions(String action){return json("action",action.equals("translate_zh")?"translate":action,"target_language",action.equals("translate_zh")?"zh":target(),"source_language",source(),"rotation",rotation.getSelectedItemPosition()*90,"psm",new int[]{3,6,11}[layout.getSelectedItemPosition()]);}
    private void photoAction(String action,String source){JSONObject options=imageOptions(action);try{options.put("source_image",source);}catch(Exception ignored){}post("api/camera/action",options);}
    private void startCamera(){
        cameraWanted=true;
        if(Build.VERSION.SDK_INT>=23 && checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED){requestPermissions(new String[]{Manifest.permission.CAMERA},2);return;}
        preview.start();
    }
    private void take(String action){if(preview.isTaking()){toast("正在处理照片，请稍候");return;}shotAction=action;if(!cameraWanted){startCamera();cameraState.setText("请先查看取景画面，再点击拍照");return;}preview.capture();}
    private void upload(String action){if(captured==null)return;if(captured.length>6*1024*1024){toast("照片超过6MB，请重拍");return;}JSONObject options=imageOptions(action);try{options.put("image",Base64.encodeToString(captured,Base64.NO_WRAP));}catch(Exception ignored){}post("api/camera/upload",options);}
    private boolean saveSettings(){
        try{int port=Integer.parseInt(portField.getText().toString().trim());String project=projectField.getText().toString().trim(),config=configField.getText().toString().trim();if(!project.startsWith("/")||!config.startsWith("/"))throw new Exception("项目和配置须为绝对路径");api.setPort(port);getPreferences(0).edit().putInt("port",port).putString("project",project).putString("config",config).putBoolean("linux",linux.isChecked()).putString("chroot",linuxField.getText().toString().trim()).apply();notice.setText("设置已保存");return true;}catch(Exception error){toast("设置无效："+error.getMessage());return false;}
    }
    private String quote(String value){return "'"+value.replace("'","'\\''")+"'";}
    private void launch(String action){
        if(!saveSettings())return;
        final String shell="export ASSISTANT_CONFIG="+quote(configField.getText().toString().trim())+"; exec bash "+quote(projectField.getText().toString().trim()+"/scripts/service.sh")+" "+action;
        if(linux.isChecked()){
            String mount=linuxField.getText().toString().trim();if(!mount.matches("/[a-zA-Z0-9_./-]+")||mount.contains("..")){toast("Linux挂载目录无效");return;}
            controls.execute(()->{try{Process process=new ProcessBuilder("su","-c","chroot "+quote(mount)+" /bin/bash -lc "+quote(shell)).redirectErrorStream(true).start();handler.postDelayed(process::destroy,30000);try(java.io.InputStream stream=process.getInputStream()){byte[] buffer=new byte[4096];while(stream.read(buffer)!=-1){}}int code=process.waitFor();handler.post(()->toast(code==0?"Linux启动命令完成":"Linux启动失败，请检查后台日志"));}catch(Exception error){handler.post(()->toast(error.getMessage()));}});
        }else{
            if(Build.VERSION.SDK_INT>=23&&checkSelfPermission("com.termux.permission.RUN_COMMAND")!=PackageManager.PERMISSION_GRANTED){pendingLaunchAction=action;requestTermuxPermission();return;}
            sendTermuxCommand(action,shell);
        }
        for(int delay:new int[]{1500,4000,9000,16000})handler.postDelayed(this::poll,delay);
    }
    private SharedPreferences bridgePrefs(){return getSharedPreferences(TermuxResultReceiver.PREFS,MODE_PRIVATE);}
    private void sendTermuxCommand(String action,String shell) {
        SharedPreferences prefs=bridgePrefs();
        if(prefs.getString("state","").equals("pending")&&System.currentTimeMillis()-prefs.getLong("started_at",0)<45000){toast("已有启动命令正在等待结果，请勿重复点击");return;}
        ComponentName component=new ComponentName("com.termux","com.termux.app.RunCommandService");
        try {
            android.content.pm.ServiceInfo info=getPackageManager().getServiceInfo(component,0);
            if(!info.enabled||!info.applicationInfo.enabled||!info.exported)throw new Exception("Termux命令服务未启用或不允许外部调用");
        }catch(Exception error){showBridgeFailure("无法使用Termux命令服务："+error.getMessage()+"。请检查Termux版本及启用状态。");return;}
        String id=java.util.UUID.randomUUID().toString();
        prefs.edit().putString("request_id",id).putString("state","pending").putString("action",action).putString("details","").putLong("started_at",System.currentTimeMillis()).apply();
        bridgeState.setText("正在提交Termux命令，等待执行结果…");
        network.execute(()->{
            String before="";
            try{before=api.request("api/health",null).optString("instance_id","");}catch(Exception ignored){}
            final String previous=before;
            handler.post(()->{
                if(destroyed||!id.equals(prefs.getString("request_id","")))return;
                prefs.edit().putString("before_instance",previous).apply();
                Intent callback=new Intent(this,TermuxResultReceiver.class).setData(Uri.parse("phoneassistant://termux/"+id));
                int flags=PendingIntent.FLAG_ONE_SHOT|(Build.VERSION.SDK_INT>=31?PendingIntent.FLAG_MUTABLE:0);
                PendingIntent result=PendingIntent.getBroadcast(this,0,callback,flags);
                Intent intent=new Intent("com.termux.RUN_COMMAND").setComponent(component);
                intent.putExtra("com.termux.RUN_COMMAND_PATH","/data/data/com.termux/files/usr/bin/bash");
                // Avoid login profiles triggering another autostart while restarting.
                intent.putExtra("com.termux.RUN_COMMAND_ARGUMENTS",new String[]{"-c",shell});
                intent.putExtra("com.termux.RUN_COMMAND_WORKDIR","/data/data/com.termux/files/home");
                intent.putExtra("com.termux.RUN_COMMAND_BACKGROUND",true);
                intent.putExtra("com.termux.RUN_COMMAND_PENDING_INTENT",result);
                try{
                    if(startService(intent)==null)throw new Exception("系统没有找到命令服务");
                    notice.setText("启动请求已发送，尚未确认成功；请查看设置中的执行结果");
                }catch(Exception error){result.cancel();prefs.edit().putString("state","failed").putString("details",error.toString()).apply();showBridgeFailure(error.toString());}
            });
        });
    }
    private void showBridgeFailure(String detail) {
        bridgeState.setText("后台启动未完成："+detail);
        new AlertDialog.Builder(this).setTitle("Termux启动未完成")
            .setMessage(detail+"\n\n需同时满足：助手获准运行Termux命令；Termux的 ~/.termux/termux.properties 中 allow-external-apps=true。可先打开Termux手动启动。")
            .setPositiveButton("打开Termux",(d,w)->openTermux())
            .setNeutralButton("复制重启命令",(d,w)->{
                String command="ASSISTANT_CONFIG="+quote(configField.getText().toString().trim())+" bash "+quote(projectField.getText().toString().trim()+"/scripts/service.sh")+" restart";
                ((android.content.ClipboardManager)getSystemService(Context.CLIPBOARD_SERVICE)).setPrimaryClip(android.content.ClipData.newPlainText("在Termux重启助手",command));toast("已复制，请在Termux粘贴执行");
            }).setNegativeButton("关闭",null).show();
    }
    private void checkTermuxResult() {
        SharedPreferences prefs=bridgePrefs();String state=prefs.getString("state","");
        if(state.equals("failed")){bridgeState.setText("Termux执行失败："+prefs.getString("details","")+"（退出码 "+prefs.getInt("exit_code",-1)+"）");return;}
        if(state.equals("verified")){bridgeState.setText(prefs.getString("details",""));return;}
        if(state.equals("pending")){
            if(System.currentTimeMillis()-prefs.getLong("started_at",0)>45000)bridgeState.setText("未收到Termux执行回执，不能确认重启。请检查Termux错误通知、外部命令开关及版本（回执需0.109以上）。可重新尝试。");
            return;
        }
        if(!state.equals("command_ok")||checkingBridge)return;
        checkingBridge=true;String id=prefs.getString("request_id","");
        network.execute(()->{
            String message;boolean verified=false;
            try{
                JSONObject health=api.request("api/health",null);
                if(!health.optBoolean("ready")||!health.optString("service").equals("phone-assistant"))throw new Exception("后台尚未就绪");
                String before=prefs.getString("before_instance",""),after=health.optString("instance_id","");
                if(prefs.getString("action","").equals("restart")&&(before.isEmpty()||after.isEmpty()||before.equals(after)))message="命令完成且后台可连接；尚不能确认运行实例已更换，请检查后台版本。";
                else{verified=true;message="后台"+(prefs.getString("action","").equals("restart")?"重启":"启动")+"成功，执行回执与连接检查通过。";}
            }catch(Exception error){message="Termux命令完成，但后台连接未通过："+error.getMessage();}
            final String result=message;final boolean ok=verified;
            handler.post(()->{checkingBridge=false;if(destroyed||!id.equals(prefs.getString("request_id","")))return;bridgeState.setText(result);if(ok)prefs.edit().putString("state","verified").putString("details",result).apply();});
        });
    }
    private void requestTermuxPermission(){if(Build.VERSION.SDK_INT>=23){requestPermissions(new String[]{"com.termux.permission.RUN_COMMAND"},1);}else{toast("请在Android权限设置授予Termux运行命令权限");}}
    private void openTermux(){Intent intent=getPackageManager().getLaunchIntentForPackage("com.termux");if(intent==null)toast("尚未安装Termux");else startActivity(intent);}
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){super.onRequestPermissionsResult(code,permissions,results);if(code==1){String action=pendingLaunchAction;pendingLaunchAction=null;if(results.length>0&&results[0]==PackageManager.PERMISSION_GRANTED){if(action!=null)launch(action);else toast("Termux运行命令权限已授予");}else showBridgeFailure("助手未获准运行Termux命令，请在Android应用权限设置中授权。");}if(code==3){if(results.length>0&&results[0]==PackageManager.PERMISSION_GRANTED)beginSpeechInput(pendingMicMode);else toast("麦克风权限未授予，可继续使用输入法语音或Whisper");}if(code==2){if(results.length>0&&results[0]==PackageManager.PERMISSION_GRANTED){if(resumed&&selectedTab==2&&cameraWanted)preview.start();}else{cameraWanted=false;cameraState.setText("未开启相机，可在应用权限设置中允许");}}}
    @Override protected void onResume(){super.onResume();resumed=true;handler.removeCallbacks(pollLoop);handler.post(pollLoop);if(cameraWanted&&selectedTab==2)startCamera();}
    @Override protected void onPause(){flushTextDrafts();resumed=false;handler.removeCallbacks(pollLoop);if(preview!=null)preview.stop();super.onPause();}
    @Override public void onBackPressed(){if(selectedTab!=0){showTab(0);return;}super.onBackPressed();}
    @Override protected void onDestroy(){flushTextDrafts();destroyed=true;handler.removeCallbacksAndMessages(null);if(preview!=null)preview.stop();network.shutdownNow();controls.shutdownNow();backupTransfers.shutdownNow();captured=null;super.onDestroy();}
}
