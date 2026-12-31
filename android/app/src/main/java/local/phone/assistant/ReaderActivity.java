package local.phone.assistant;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.media.AudioManager;
import android.media.AudioAttributes;
import android.os.Bundle;
import android.os.Handler;
import android.provider.OpenableColumns;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.text.SpannableString;
import android.text.style.BackgroundColorSpan;
import android.view.View;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Verbatim TTS playback. Positions use UTF-16 offsets, matching Android's TTS callbacks. */
public class ReaderActivity extends Activity {
    private final Handler handler=new Handler();
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private final ExecutorService audioControl=Executors.newSingleThreadExecutor();
    private ApiClient audioApi;
    private String readerToken="";
    private final ReaderReadRequests catalogRequests=new ReaderReadRequests(),findRequests=new ReaderReadRequests();
    private final ExecutorService exports=Executors.newSingleThreadExecutor();
    private Button exportTextButton;
    private boolean exportingText;
    private volatile File preparingTextExport;
    private ApiClient api;
    private TextToSpeech tts;
    private AudioManager audio;
    private final AudioManager.OnAudioFocusChangeListener focus=change->{if(change<0)handler.post(()->pause("音频被其他应用占用，已暂停并保存"));};
    private SharedPreferences saved;
    private LinearLayout books;
    private TextView status,heading,progress,content,checkpoint;
    private Spinner style,voiceLanguage;
    private CheckBox characterMode;
    private Button chapterButton,addBookmarkButton,bookmarksButton,findButton;

    private boolean navigationReady;
    private String requestedBook;
    private EditText bookSearch;
    private TextView catalogState;
    private Button previousBooks,nextBooks;
    private String catalogQuery="";
    private int catalogStart,catalogTotal;
    private boolean catalogSupported;
    private boolean renameSupported,renamingBook,archiveSupported,archivingBook;
    private CheckBox archivedBooks,searchContents;
    private JSONObject book;
    private JSONArray parts=new JSONArray();
    private int position,offset,spokenOffset,spokenLength,serial,epoch;
    private String activeUtterance="",text="",section="";
    private boolean ready,playing,starting,resumed,loading;
    private volatile boolean destroyed;
    private long lastSaved,checkpointSerial;
    private final ReaderSleepTimer sleepTimer=new ReaderSleepTimer();
    private TextView timerState;
    private final Runnable timerTick=new Runnable(){public void run(){
        if(destroyed||!sleepTimer.active())return;
        if(!resumed||!sleepTimer.matches(key())){clearSleepTimer("定时已取消");return;}
        long now=android.os.SystemClock.elapsedRealtime();
        if(sleepTimer.due(key(),now)){clearSleepTimer("定时已结束");pause("定时结束，已暂停并保存进度");return;}
        long seconds=sleepTimer.remainingSeconds(now);timerState.setText("定时暂停：剩余 "+(seconds/60)+"分"+(seconds%60)+"秒");handler.postDelayed(this,1000);
    }};
    private static final String[] STYLES={"normal","lively","deep","story"};
    private static final float[] RATES={1f,1.12f,.85f,.9f},PITCHES={1f,1.15f,.75f,1f};
    private static final String[] LOCALES={"zh-CN","en-US","ja-JP","ru-RU","de-DE","fr-FR","es-ES","tr-TR","ko-KR","el-GR","he-IL","pl-PL","cs-CZ","pt-PT","fa-IR","it-IT","ar","la"};
    private final Runnable heartbeat=new Runnable(){public void run(){if(playing&&!destroyed){lease(true,()->{});handler.postDelayed(this,5000);}}};
    interface Result{void done(JSONObject value);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);api=new ApiClient(getIntent().getIntExtra("port",18765));audioApi=new ApiClient(getIntent().getIntExtra("port",18765));saved=getSharedPreferences("reading",0);requestedBook=getIntent().getStringExtra("book_id");if(requestedBook!=null&&!requestedBook.matches("[0-9a-f]{64}"))requestedBook=null;
        LinearLayout root=column();root.setPadding(dp(16),dp(14),dp(16),dp(24));root.setBackgroundColor(Color.rgb(243,246,250));
        ScrollView scroll=new ScrollView(this);scroll.addView(root);setContentView(scroll);
        root.addView(button("返回助手",v->finish()));heading=label("文件朗读",23);root.addView(heading);
        status=label("选择TXT、PDF、EPUB、DOC或DOCX，按原文顺序朗读",15);root.addView(status);
        root.addView(button("选择文件",v->chooseFile()));
        exportTextButton=button("导出当前文档正文TXT",v->prepareTextExport());exportTextButton.setEnabled(false);root.addView(exportTextButton);
        LinearLayout playback=new LinearLayout(this);
        playback.addView(button("开始 / 继续朗读",v->play()),new LinearLayout.LayoutParams(0,-2,1));
        playback.addView(button("暂停并保存",v->pause("已暂停，进度已保存")),new LinearLayout.LayoutParams(0,-2,1));root.addView(playback);
        root.addView(button("设置 / 取消定时暂停",v->chooseSleepTimer()));timerState=label("未设置定时暂停",14);root.addView(timerState);
        root.addView(label("按设置后的经过时间计时，手动暂停期间也计时；离开本页或切换文档会取消。",14));
        LinearLayout speechSettings=column();speechSettings.setVisibility(View.GONE);
        root.addView(button("朗读风格与语言",v->speechSettings.setVisibility(speechSettings.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));root.addView(speechSettings);
        style=spinner(speechSettings,"朗读风格",new String[]{"标准","活泼","深沉","讲故事"});
        voiceLanguage=spinner(speechSettings,"朗读语言（需已安装对应语音）",new String[]{"中文","英语","日语","俄语","德语","法语","西班牙语","土耳其语","韩语","希腊语","希伯来语","波兰语","捷克语","葡萄牙语","波斯语","意大利语","阿拉伯语","拉丁语"});
        voiceLanguage.setSelection(saved.getInt("language",0));
        characterMode=new CheckBox(this);characterMode.setText("逐字朗读（关闭则连贯朗读原文）");characterMode.setChecked(saved.getBoolean("characters",false));speechSettings.addView(characterMode);
        speechSettings.addView(label("风格通过语速和音调调整；实际音色由系统TTS决定。离开本页会暂停并保存进度。",14));
        LinearLayout navigation=new LinearLayout(this);
        navigation.addView(button("上一段",v->move(-1)),new LinearLayout.LayoutParams(0,-2,1));navigation.addView(button("下一段",v->move(1)),new LinearLayout.LayoutParams(0,-2,1));root.addView(navigation);
        root.addView(button("转到指定段落",v->jump()));
        findButton=button("查找文内文字",v->chooseBookFind());findButton.setEnabled(false);root.addView(findButton);
        LinearLayout places=new LinearLayout(this);
        chapterButton=button("章节目录",v->showChapters(0));addBookmarkButton=button("添加书签",v->addBookmark());bookmarksButton=button("我的书签",v->showBookmarks());
        for(Button item:new Button[]{chapterButton,addBookmarkButton,bookmarksButton}){item.setEnabled(false);places.addView(item,new LinearLayout.LayoutParams(0,-2,1));}root.addView(places);
        progress=label("尚未打开文件",15);root.addView(progress);content=label("",20);content.setTextIsSelectable(true);content.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);root.addView(content);
        checkpoint=label("阅读进度会先保存在本机，再同步到后台",14);root.addView(checkpoint);
        root.addView(button("同步当前进度到后台",v->persist(true)));
        root.addView(button("系统语音设置 / 安装语音",v->{pause("已暂停");try{startActivity(new Intent("com.android.settings.TTS_SETTINGS"));}catch(Exception error){try{startActivity(new Intent(TextToSpeech.Engine.ACTION_INSTALL_TTS_DATA));}catch(Exception ignored){status.setText("请从Android系统设置安装TTS语音数据");}}}));
        bookSearch=new EditText(this);bookSearch.setSingleLine(true);bookSearch.setHint("输入标题或正文片段（最多80字）");root.addView(bookSearch);
        LinearLayout searchTools=new LinearLayout(this);searchTools.addView(button("搜索",v->{String q=bookSearch.getText().toString().trim();if(q.length()>80){bookSearch.setError("搜索限80字");return;}catalogQuery=q;catalogStart=0;loadBooks();}),new LinearLayout.LayoutParams(0,-2,1));searchTools.addView(button("全部文档",v->{bookSearch.setText("");catalogQuery="";catalogStart=0;if(archivedBooks.isChecked())archivedBooks.setChecked(false);else loadBooks();}),new LinearLayout.LayoutParams(0,-2,1));root.addView(searchTools);
        searchContents=new CheckBox(this);searchContents.setText("同时搜索正文");searchContents.setEnabled(false);root.addView(searchContents);searchContents.setOnCheckedChangeListener((v,checked)->{catalogStart=0;loadBooks();});
        archivedBooks=new CheckBox(this);archivedBooks.setText("查看已归档文档");archivedBooks.setEnabled(false);root.addView(archivedBooks);archivedBooks.setOnCheckedChangeListener((v,checked)->{catalogStart=0;loadBooks();});
        root.addView(button("刷新书架",v->loadBooks()));catalogState=label("正在读取书架…",14);root.addView(catalogState);
        LinearLayout bookPages=new LinearLayout(this);previousBooks=button("上一页",v->{catalogStart=Math.max(0,catalogStart-50);loadBooks();});nextBooks=button("下一页",v->{if(catalogStart+50<catalogTotal){catalogStart+=50;loadBooks();}});for(Button b:new Button[]{previousBooks,nextBooks}){b.setEnabled(false);bookPages.addView(b,new LinearLayout.LayoutParams(0,-2,1));}root.addView(bookPages);books=column();root.addView(books);
        style.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int index,long id){if(playing)pause("风格已改变，请继续朗读");persist(false);}public void onNothingSelected(AdapterView<?> p){}});
        voiceLanguage.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int index,long id){if(playing)pause("语言已改变，请继续朗读");saved.edit().putInt("language",index).apply();}public void onNothingSelected(AdapterView<?> p){}});
        characterMode.setOnCheckedChangeListener((button,checked)->{if(playing)pause("模式已改变，请继续朗读");saved.edit().putBoolean("characters",checked).apply();});
        tts=new TextToSpeech(this,result->{ready=result==TextToSpeech.SUCCESS;if(!ready)status.setText("语音引擎初始化失败，请在系统设置安装语音数据");});
        audio=(AudioManager)getSystemService(AUDIO_SERVICE);
        tts.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
            public void onStart(String id){}
            public void onDone(String id){handler.post(()->completed(id));}
            public void onError(String id){handler.post(()->{if(id.equals(activeUtterance))pause("朗读失败，请检查系统TTS语音包");});}
            @Override public void onRangeStart(String id,int start,int end,int frame){handler.post(()->{
                if(!playing||!id.equals(activeUtterance))return;
                if(start<0||end<start||end>spokenLength)return;
                offset=ReaderSegments.start(text,spokenOffset+start);showText(offset,Math.min(text.length(),spokenOffset+end));
                if(System.currentTimeMillis()-lastSaved>1000)persist(false);
            });}
        });loadBooks();
    }
    private int dp(int value){return (int)(value*getResources().getDisplayMetrics().density+.5f);}
    private LinearLayout column(){LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);return box;}
    private TextView label(String value,int size){TextView view=new TextView(this);view.setText(value);view.setTextSize(size);view.setTextColor(Color.rgb(31,49,60));view.setPadding(0,dp(7),0,dp(7));return view;}
    private Button button(String value,View.OnClickListener listener){Button button=new Button(this);button.setText(value);button.setTextSize(16);button.setAllCaps(false);button.setMinHeight(dp(48));button.setOnClickListener(listener);return button;}
    private Spinner spinner(LinearLayout box,String title,String[] choices){box.addView(label(title,14));Spinner view=new Spinner(this);ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,choices);adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);view.setAdapter(adapter);box.addView(view,new LinearLayout.LayoutParams(-1,dp(48)));return view;}
    private JSONObject json(Object... pairs){JSONObject value=new JSONObject();try{for(int i=0;i<pairs.length;i+=2)value.put((String)pairs[i],pairs[i+1]);}catch(Exception error){throw new IllegalArgumentException(error);}return value;}
    private void request(String path,JSONObject value,Result callback){if(destroyed)return;final int ticket=epoch;io.execute(()->{try{JSONObject result=api.request(path,value);handler.post(()->{if(!destroyed)callback.done(result);});}catch(Exception error){handler.post(()->{if(!destroyed&&ticket==epoch){loading=false;pause("操作失败："+error.getMessage());}});}});}
    private void chooseFile(){pause("选择文件中");Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("*/*");intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(intent,100);}
    @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==101){saveTextExport(result==RESULT_OK&&data!=null?data.getData():null);return;}if(request==100&&result==RESULT_OK&&data!=null&&data.getData()!=null)importFile(data.getData());}
    private void importFile(Uri uri){
        status.setText("正在导入和解析文件，请稍候…");loading=true;
        final int importEpoch=epoch;
        io.execute(()->{File local=null;try{
            String name="";try(Cursor cursor=getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){if(cursor!=null&&cursor.moveToFirst())name=cursor.getString(0);}
            if(!name.toLowerCase(Locale.ROOT).matches(".*\\.(txt|pdf|epub|doc|docx)$"))throw new Exception("请选择TXT、PDF、EPUB、DOC或DOCX文件");
            local=File.createTempFile("reader-",".upload",getCacheDir());
            try(InputStream in=getContentResolver().openInputStream(uri);FileOutputStream out=new FileOutputStream(local)){
                if(in==null)throw new Exception("无法读取文件");byte[] buffer=new byte[65536];int count;long total=0;
                while((count=in.read(buffer))!=-1){total+=count;if(total>32*1024*1024)throw new Exception("文件超过32MB，请分卷导入");out.write(buffer,0,count);}
            }
            JSONObject result=api.uploadDocument(local,name);handler.post(()->{if(!destroyed){if(importEpoch==epoch){loading=false;open(result);}loadBooks();}});
        }catch(Exception error){handler.post(()->{if(!destroyed&&importEpoch==epoch){loading=false;status.setText("导入失败："+error.getMessage());}});}finally{if(local!=null)local.delete();}});
    }
    private void loadBooks(){
        if(destroyed)return;final int start=catalogStart;final String query=catalogQuery;final boolean archived=archivedBooks.isChecked(),body=searchContents.isChecked();
        previousBooks.setEnabled(false);nextBooks.setEnabled(false);catalogState.setText("正在读取书架…");
        catalogRequests.submit(io,ticket->{if(destroyed)return;try{
            JSONObject result=api.request("api/reader/books?q="+java.net.URLEncoder.encode(query,"UTF-8")+"&start="+start+"&limit=50&archived="+(archived?"1":"0")+"&scope="+(body?"all":"title"),null);
            handler.post(()->{if(destroyed||!catalogRequests.current(ticket))return;
                exportTextButton.setEnabled(result.optBoolean("text_export_supported"));findButton.setEnabled(result.optBoolean("book_find_supported"));searchContents.setEnabled(result.optBoolean("content_search_supported"));if(body&&!result.optBoolean("content_search_supported")){books.removeAllViews();catalogState.setText("后台尚不支持正文搜索，请更新后台；可取消正文选项使用标题搜索");searchContents.setEnabled(true);return;}
                archiveSupported=result.optBoolean("archive_supported");archivedBooks.setEnabled(archiveSupported);catalogSupported=result.optBoolean("catalog_supported");renameSupported=result.optBoolean("rename_supported");navigationReady=result.optBoolean("navigation_supported");
                for(Button item:new Button[]{chapterButton,addBookmarkButton,bookmarksButton})item.setEnabled(navigationReady);
                books.removeAllViews();JSONArray list=result.optJSONArray("books");if(list==null){catalogState.setText("书架响应无效，请刷新");return;}
                catalogStart=catalogSupported?result.optInt("start"):0;catalogTotal=catalogSupported?result.optInt("total"):list.length();
                catalogState.setText(catalogSupported?(catalogTotal==0?"没有匹配的文档":"共 "+catalogTotal+" 份 · 第 "+(catalogStart+1)+"–"+(catalogStart+list.length())+" 份")+(query.isEmpty()?"":(body?" · 标题及正文":" · 按标题搜索"))+(archived?" · 已归档":""):"后台尚不支持书架搜索和分页，请更新后台；以下为最近文档");
                previousBooks.setEnabled(catalogSupported&&catalogStart>0);nextBooks.setEnabled(catalogSupported&&catalogStart+list.length()<catalogTotal);
                String last=requestedBook==null?saved.getString("last",""):requestedBook;
                for(int i=0;i<list.length();i++){JSONObject item=list.optJSONObject(i);if(item==null)continue;String id=item.optString("id");
                    books.addView(button(item.optString("title")+" · "+item.optString("format")+" · "+item.optInt("characters")+"字",v->open(item)));
                    if(!item.optString("search_preview").isEmpty())books.addView(label("正文命中："+item.optString("search_preview"),14));else if(body&&!query.isEmpty())books.addView(label("标题命中",14));
                    if(item.has("search_position")&&item.has("search_offset"))books.addView(button("跳到命中位置",v->openSearchHit(item)));
                    LinearLayout tools=new LinearLayout(this);Button rename=button("修改标题",v->renameBook(item));rename.setEnabled(renameSupported);tools.addView(rename,new LinearLayout.LayoutParams(0,-2,1));tools.addView(button("文档信息",v->showBookInfo(item)),new LinearLayout.LayoutParams(0,-2,1));books.addView(tools);Button archive=button(item.optInt("archived")==1?"恢复到书架":"归档",v->archiveBook(item));archive.setEnabled(archiveSupported);books.addView(archive);
                    if(book==null&&!archived&&query.isEmpty()&&start==0&&id.equals(last)){requestedBook=null;open(item);}
                }
                if(requestedBook!=null){String target=requestedBook;requestedBook=null;request("api/reader/book?id="+target,null,item->{if(book==null)open(item);});}
            });
        }catch(Exception error){handler.post(()->{if(!destroyed&&catalogRequests.current(ticket)){catalogState.setText("书架读取失败："+error.getMessage()+"；请刷新重试。当前阅读未切换。");previousBooks.setEnabled(false);nextBooks.setEnabled(false);}});}});
    }
    private File pendingTextExport(){
        try{String name=saved.getString("pending_text_export","");File file=new File(getCacheDir(),name);return name.startsWith("reader-export-")&&name.endsWith(".txt")&&file.getCanonicalFile().getParentFile().equals(getCacheDir().getCanonicalFile())?file:null;}catch(Exception error){return null;}
    }
    private void prepareTextExport(){
        if(book==null){status.setText("请先打开文档");return;}if(exportingText){status.setText("正在准备或保存正文，请稍候");return;}
        final String expected=key();final int ticket=epoch,port=getIntent().getIntExtra("port",18765);exportingText=true;status.setText("正在准备已解析正文TXT…");
        exports.execute(()->{File local=null;try{
            local=File.createTempFile("reader-export-",".txt",getCacheDir());preparingTextExport=local;new ApiClient(port).downloadReaderText(expected,local);final File snapshot=local;
            handler.post(()->{preparingTextExport=null;if(destroyed||epoch!=ticket||!expected.equals(key())){snapshot.delete();exportingText=false;return;}
                File old=pendingTextExport();if(old!=null)old.delete();saved.edit().putString("pending_text_export",snapshot.getName()).apply();
                try{Intent pick=new Intent(Intent.ACTION_CREATE_DOCUMENT);pick.addCategory(Intent.CATEGORY_OPENABLE);pick.setType("text/plain");pick.putExtra(Intent.EXTRA_TITLE,"reading-"+expected.substring(0,8)+".txt");startActivityForResult(pick,101);}catch(Exception error){snapshot.delete();saved.edit().remove("pending_text_export").apply();exportingText=false;status.setText("无法打开保存位置："+error.getMessage());}
            });
        }catch(Exception error){if(local!=null)local.delete();handler.post(()->{exportingText=false;if(!destroyed&&epoch==ticket&&expected.equals(key()))status.setText("正文导出未完成："+error.getMessage());});}});
    }
    private void saveTextExport(Uri uri){
        final File snapshot=pendingTextExport();saved.edit().remove("pending_text_export").apply();
        if(uri==null){if(snapshot!=null)snapshot.delete();exportingText=false;status.setText("已取消导出，书架正文保留");return;}
        if(snapshot==null||!snapshot.isFile()){exportingText=false;status.setText("待导出正文已失效，请重新导出");return;}
        exportingText=true;status.setText("正在保存正文TXT…");exports.execute(()->{
            try{
                try(InputStream in=new java.io.FileInputStream(snapshot);java.io.OutputStream out=getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new Exception("无法写入所选位置");BackupIO.copy(in,out,ReaderTextTransfer.MAX_BYTES,null);}
                handler.post(()->{exportingText=false;if(!destroyed)status.setText("已保存UTF-8正文TXT");});
            }catch(Exception error){handler.post(()->{exportingText=false;if(!destroyed)status.setText("保存未完成，目标文件可能不完整，请删除后重试");});}finally{snapshot.delete();}
        });
    }
    private void chooseSleepTimer(){
        if(book==null){status.setText("请先打开需要朗读的文档");return;}
        final String expected=key();String[] labels={"取消定时","1分钟后暂停","5分钟后暂停","10分钟后暂停","20分钟后暂停","30分钟后暂停","60分钟后暂停"};final int[] minutes={0,1,5,10,20,30,60};
        new AlertDialog.Builder(this).setTitle("多久后暂停朗读？").setItems(labels,(dialog,index)->{
            if(!expected.equals(key()))return;if(minutes[index]==0){clearSleepTimer("定时已取消");return;}
            try{sleepTimer.set(expected,minutes[index],android.os.SystemClock.elapsedRealtime());handler.removeCallbacks(timerTick);timerTick.run();}catch(IllegalArgumentException error){status.setText(error.getMessage());}
        }).setNegativeButton("返回",null).show();
    }
    private void clearSleepTimer(String message){sleepTimer.cancel();handler.removeCallbacks(timerTick);if(timerState!=null)timerState.setText(message);}
    private void chooseBookFind(){
        if(!canNavigate())return;EditText query=new EditText(this);query.setSingleLine(true);query.setHint("文内关键词或短语，最多80字");final String expected=key();
        new AlertDialog.Builder(this).setTitle("查找当前文档").setView(query).setNegativeButton("取消",null).setPositiveButton("查找",(dialog,which)->{
            String value=query.getText().toString().trim();if(value.isEmpty()||value.length()>80){catalogState.setText("文内查找须输入1到80字");return;}if(expected.equals(key()))loadBookMatches(expected,value,-1,-1);
        }).show();
    }
    private void loadBookMatches(String expected,String query,int afterPosition,int afterOffset){
        if(destroyed)return;final int readerEpoch=epoch;catalogState.setText("正在查找文档内的匹配…");
        findRequests.submit(io,ticket->{if(destroyed)return;try{
            JSONObject result=api.request("api/reader/find?id="+expected+"&q="+java.net.URLEncoder.encode(query,"UTF-8")+"&after_position="+afterPosition+"&after_offset="+afterOffset+"&limit=20",null);
            handler.post(()->{if(destroyed||!findRequests.current(ticket)||readerEpoch!=epoch||!expected.equals(key()))return;
                JSONArray items=result.optJSONArray("items");if(items==null){catalogState.setText("文内查找响应无效，请重试");return;}
                String[] labels=new String[items.length()];for(int i=0;i<items.length();i++){JSONObject hit=items.optJSONObject(i);labels[i]=hit==null?"无效结果":"第 "+(hit.optInt("position")+1)+" 段 · "+hit.optString("preview");}
                catalogState.setText("本批找到 "+items.length()+" 处"+(result.optBoolean("has_more")?"，还有下一批":"，已到末尾"));
                AlertDialog list=new AlertDialog.Builder(this).setTitle("文内查找 · "+query).setItems(labels,(dialog,which)->{
                    if(!expected.equals(key()))return;JSONObject hit=items.optJSONObject(which);if(hit==null)return;JSONObject target=json("id",expected,"search_position",hit.optInt("position",-1),"search_offset",hit.optInt("offset",-1));openSearchHit(target);
                }).setNegativeButton("关闭",null).setNeutralButton("从头查找",(dialog,which)->{if(expected.equals(key()))loadBookMatches(expected,query,-1,-1);}).setPositiveButton("下一批",(dialog,which)->{if(expected.equals(key()))loadBookMatches(expected,query,result.optInt("next_position",-1),result.optInt("next_offset",-1));}).create();
                list.setOnShowListener(dialog->list.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(result.optBoolean("has_more")));list.show();
            });
        }catch(Exception error){handler.post(()->{if(!destroyed&&findRequests.current(ticket)&&readerEpoch==epoch&&expected.equals(key()))catalogState.setText("文内查找失败："+error.getMessage());});}});
    }
    private void openSearchHit(JSONObject item){
        final String id=item.optString("id");final int target=item.optInt("search_position",-1),within=item.optInt("search_offset",-1);
        if(!id.matches("[0-9a-f]{64}")||target<0||within<0){catalogState.setText("命中位置无效，请重新搜索");return;}
        new AlertDialog.Builder(this).setTitle("跳到命中位置？").setMessage("将更新这份文档的续读位置，不自动朗读。如需保留原位置，可取消后先添加书签。").setNegativeButton("取消",null).setPositiveButton("跳转",(dialog,which)->{
            final int ticket=epoch;final String previous=key();
            io.execute(()->{try{
                JSONObject result=api.request("api/reader/text?id="+id+"&start="+target+"&limit=1",null);JSONArray list=result.optJSONArray("parts");JSONObject part=list==null?null:list.optJSONObject(0);JSONObject meta=result.optJSONObject("book");
                if(meta==null||!id.equals(meta.optString("id"))||part==null||part.optInt("number",-1)!=target)throw new Exception("命中段落已失效，请重新搜索");
                String original=part.optString("text");if(within>original.length()||ReaderSegments.start(original,within)!=within)throw new Exception("命中字符位置无效，请重新搜索");
                handler.post(()->{if(destroyed||epoch!=ticket||!previous.equals(key()))return;open(meta);navigateTo(id,target,within);});
            }catch(Exception error){handler.post(()->{if(!destroyed&&epoch==ticket&&previous.equals(key()))new AlertDialog.Builder(this).setTitle("未跳转").setMessage(error.getMessage()).setPositiveButton("知道了",null).show();});}});
        }).show();
    }
    private void archiveBook(JSONObject item){
        if(!archiveSupported||archivingBook)return;final String id=item.optString("id");final boolean old=item.optInt("archived")==1;
        new AlertDialog.Builder(this).setTitle(old?"恢复到书架？":"归档这份文档？").setMessage(item.optString("title")+"\n正文、书签和阅读进度保留；归档只隐藏列表条目，正在阅读可继续。可在已归档文档中恢复。").setNegativeButton("取消",null).setPositiveButton(old?"恢复":"归档",(dialog,which)->{
            if(archivingBook)return;archivingBook=true;
            io.execute(()->{try{
                JSONObject data=new JSONObject();data.put("id",id);data.put("archived",!old);data.put("expected_archived",old);JSONObject result=api.request("api/reader/archive",data);
                handler.post(()->{archivingBook=false;if(destroyed)return;if(book!=null&&id.equals(key()))try{book.put("archived",result.optInt("archived"));}catch(Exception ignored){}status.setText(old?"已恢复到书架，阅读进度保留":"已归档，可在归档列表恢复");loadBooks();});
            }catch(Exception error){handler.post(()->{archivingBook=false;if(destroyed)return;new AlertDialog.Builder(this).setTitle("归档状态未确认").setMessage("请先核对书架和归档列表再重试："+error.getMessage()).setPositiveButton("知道了",null).show();loadBooks();});}});
        }).show();
    }
    private void showBookInfo(JSONObject item){
        String detail="标题："+item.optString("title")+"\n格式："+item.optString("format")+"\n文字数："+item.optInt("characters")+"\n总段落："+item.optInt("chunks")+"\n书架记录进度：第 "+(Math.min(item.optInt("position")+1,item.optInt("chunks")))+" 段，段内位置 "+item.optInt("offset")+"\n改标题不会转换文件格式，也不改变正文。";
        new AlertDialog.Builder(this).setTitle("文档信息").setMessage(detail).setPositiveButton("关闭",null).show();
    }
    private void renameBook(JSONObject item){
        if(!renameSupported){status.setText("请先更新后台，再修改书架标题");return;}if(renamingBook){status.setText("正在保存标题，请稍候");return;}
        final String id=item.optString("id"),old=item.optString("title");EditText input=new EditText(this);input.setSingleLine(true);input.setText(old);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("修改书架标题").setMessage("只修改书架名称；正文、阅读进度及书签保留。").setView(input).setNegativeButton("取消",null).setPositiveButton("保存",null).create();
        dialog.setOnShowListener(shown->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view->{
            if(renamingBook)return;final String title;try{title=ReaderBookTitle.checked(input.getText().toString());}catch(Exception error){input.setError(error.getMessage());return;}
            renamingBook=true;dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            io.execute(()->{try{
                JSONObject data=new JSONObject();data.put("id",id);data.put("title",title);data.put("expected_title",old);JSONObject result=api.request("api/reader/rename",data);
                handler.post(()->{renamingBook=false;if(destroyed)return;dialog.dismiss();
                    if(book!=null&&id.equals(key())){try{book.put("title",result.optString("title"));}catch(Exception ignored){}heading.setText(result.optString("title"));}
                    status.setText("标题已保存，阅读进度和书签保留");loadBooks();
                });
            }catch(Exception error){handler.post(()->{renamingBook=false;if(destroyed)return;dialog.dismiss();new AlertDialog.Builder(this).setTitle("标题保存未确认").setMessage("请先核对刷新后的书架再重试："+error.getMessage()).setPositiveButton("知道了",null).show();loadBooks();});}});
        }));dialog.show();
    }
    private String key(){return book==null?"":book.optString("id");}
    private void open(JSONObject value){
        if(sleepTimer.active()&&!sleepTimer.matches(value.optString("id")))clearSleepTimer("切换文档，定时已取消");
        pause("正在打开文件…");book=value;String id=key();
        if(!value.optString("warning").isEmpty())new AlertDialog.Builder(this).setTitle("文件文字提取提示").setMessage(value.optString("warning")).setPositiveButton("知道了",null).show();
        boolean local=saved.getLong(id+"-time",0)>value.optDouble("updated")*1000;
        position=local?saved.getInt(id+"-position",0):value.optInt("position");offset=local?saved.getInt(id+"-offset",0):value.optInt("offset");
        String preset=local?saved.getString(id+"-style","normal"):value.optString("style","normal");for(int i=0;i<STYLES.length;i++)if(STYLES[i].equals(preset))style.setSelection(i);
        saved.edit().putString("last",id).apply();heading.setText(value.optString("title"));parts=new JSONArray();text="";
        checkpointSerial++;checkpoint.setText(local?"已载入本机进度 · 尚未确认后台同步":"已载入后台保存的进度");
        content.setText("正在加载正文…");fetchPart(false);
    }
    private void fetchPart(boolean thenPlay){
        if(book==null)return;if(position>=book.optInt("chunks")){if(sleepTimer.active())clearSleepTimer("全文已读完，定时已结束");playing=false;offset=0;handler.removeCallbacks(heartbeat);if(audio!=null)audio.abandonAudioFocus(focus);content.setText("已读完全文");status.setText("已读完，进度已保存");persist(true);lease(false,()->{});return;}
        for(int i=0;i<parts.length();i++){JSONObject part=parts.optJSONObject(i);if(part!=null&&part.optInt("number")==position){usePart(part,thenPlay);return;}}
        final String expected=key();final int expectedPosition=position,expectedEpoch=epoch;loading=true;
        request("api/reader/text?id="+expected+"&start="+position+"&limit=20",null,result->{
            if(!ReaderSegments.current(expected,expectedPosition,expectedEpoch,key(),position,epoch))return;loading=false;parts=result.optJSONArray("parts");
            if(parts==null||parts.length()==0){pause("正文读取失败");return;}usePart(parts.optJSONObject(0),thenPlay);
        });
    }
    private void usePart(JSONObject part,boolean thenPlay){text=part.optString("text");section=part.optString("section");offset=ReaderSegments.start(text,offset);showText(offset,offset);if(thenPlay&&playing)speakPart();else status.setText("文件已就绪，点击继续朗读");}
    private void play(){
        if(sleepTimer.due(key(),android.os.SystemClock.elapsedRealtime())){clearSleepTimer("定时已结束");pause("定时结束，已暂停并保存进度");return;}
        if(book==null){status.setText("请先选择文件");return;}if(loading){status.setText("正在加载文件，请稍候");return;}if(!ready){status.setText("语音引擎尚未就绪");return;}
        if(position>=book.optInt("chunks")){status.setText("全文已读完，可转到指定段落重新朗读");return;}
        int supported=tts.setLanguage(Locale.forLanguageTag(LOCALES[voiceLanguage.getSelectedItemPosition()]));
        if(supported==TextToSpeech.LANG_MISSING_DATA||supported==TextToSpeech.LANG_NOT_SUPPORTED){status.setText("当前TTS不支持所选语言，请先安装对应语音数据");return;}
        tts.setSpeechRate(RATES[style.getSelectedItemPosition()]);tts.setPitch(PITCHES[style.getSelectedItemPosition()]);
        if(playing||starting)return;starting=true;readerToken=java.util.UUID.randomUUID().toString().replace("-","");
        final int ticket=++epoch;
        lease(true,()->{if(!resumed||ticket!=epoch){if(!starting&&!playing)lease(false,()->{});return;}starting=false;if(audio.requestAudioFocus(focus,AudioManager.STREAM_MUSIC,AudioManager.AUDIOFOCUS_GAIN)!=AudioManager.AUDIOFOCUS_REQUEST_GRANTED){lease(false,()->{});status.setText("无法取得音频播放权限，请稍后重试");return;}playing=true;handler.removeCallbacks(heartbeat);handler.postDelayed(heartbeat,5000);fetchPart(true);});
    }
    private void lease(boolean active,Runnable then){
        if(destroyed)return;final int ticket=epoch;final String token=readerToken;final boolean renew=active&&playing;if(!active)readerToken="";
        if(token.isEmpty()){if(!active)then.run();return;}
        audioControl.execute(()->{try{
            JSONObject result=audioApi.request("api/reader/session",json("active",active,"token",token,"renew",renew));
            if(active&&!result.optBoolean("session_owned"))throw new Exception("请更新并重启后台后再朗读");
            handler.post(()->{if(!destroyed&&(!active||token.equals(readerToken)))then.run();});
        }catch(Exception error){handler.post(()->{if(destroyed||ticket!=epoch)return;
            if(active&&token.equals(readerToken))pause("朗读音频状态未确认："+error.getMessage());
            else if(!active&&!playing&&!starting&&readerToken.isEmpty())status.setText("本机已暂停，后台音频释放未确认，请稍后重试");
        });}});
    }
    private void speakPart(){
        if(!playing||destroyed)return;
        if(characterMode.isChecked())while(offset<text.length()&&Character.isWhitespace(text.codePointAt(offset)))offset+=Character.charCount(text.codePointAt(offset));
        if(offset>=text.length()){position++;offset=0;persist(true);fetchPart(true);return;}
        offset=ReaderSegments.start(text,offset);spokenOffset=offset;spokenLength=ReaderSegments.end(text,offset,characterMode.isChecked())-offset;
        activeUtterance="reading-"+(++serial);String value=text.substring(offset,offset+spokenLength);
        if(tts.speak(value,TextToSpeech.QUEUE_FLUSH,new Bundle(),activeUtterance)==TextToSpeech.ERROR){pause("TTS无法朗读，请检查语音数据");return;}
        status.setText("正在朗读 · "+style.getSelectedItem());showText(offset,offset+spokenLength);
    }
    private void completed(String id){if(!playing||!id.equals(activeUtterance))return;offset=spokenOffset+spokenLength;if(offset>=text.length()){position++;offset=0;persist(true);fetchPart(true);}else{persist(false);speakPart();}}
    private void showText(int start,int end){if(book==null)return;SpannableString value=new SpannableString(text);if(start>=0&&end>start&&end<=value.length())value.setSpan(new BackgroundColorSpan(Color.rgb(255,228,143)),start,end,0);content.setText(value);progress.setText(section+" · 第"+(Math.min(position+1,book.optInt("chunks")))+" / "+book.optInt("chunks")+"段 · 段内位置"+offset);}
    private void pause(String message){boolean wasPlaying=playing||starting;epoch++;starting=false;loading=false;playing=false;activeUtterance="";handler.removeCallbacks(heartbeat);if(tts!=null)tts.stop();persist(true);if(wasPlaying){if(audio!=null)audio.abandonAudioFocus(focus);lease(false,()->{});}if(!destroyed&&status!=null)status.setText(message);}
    private void persist(boolean remote){
        if(book==null||style==null)return;String id=key(),preset=STYLES[style.getSelectedItemPosition()];lastSaved=System.currentTimeMillis();
        saved.edit().putInt(id+"-position",position).putInt(id+"-offset",offset).putString(id+"-style",preset).putLong(id+"-time",lastSaved).apply();
        final long revision=++checkpointSerial;
        if(checkpoint!=null&&!destroyed)checkpoint.setText(remote?"本机已保存 · 正在同步后台":"本机已保存 · 暂未同步本次进度");
        if(remote&&!destroyed){JSONObject value=json("id",id,"position",position,"offset",offset,"style",preset);io.execute(()->{String message;try{api.request("api/reader/progress",value);message="本机已保存 · 后台同步成功";}catch(Exception error){message="本机已保存 · 后台同步未确认，可稍后点击同步";}final String feedback=message;handler.post(()->{if(!destroyed&&id.equals(key())&&revision==checkpointSerial)checkpoint.setText(feedback);});});}
    }
    private void move(int delta){if(book==null)return;pause("已暂停");position=Math.max(0,Math.min(book.optInt("chunks")-1,position+delta));offset=0;persist(true);fetchPart(false);}
    private void jump(){if(book==null)return;pause("已暂停");EditText input=new EditText(this);input.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);input.setHint("1 到 "+book.optInt("chunks"));new AlertDialog.Builder(this).setTitle("转到段落").setView(input).setNegativeButton("取消",null).setPositiveButton("打开",(dialog,which)->{try{int value=Integer.parseInt(input.getText().toString());if(value<1||value>book.optInt("chunks"))throw new Exception();position=value-1;offset=0;persist(true);fetchPart(false);}catch(Exception error){status.setText("段落编号无效");}}).show();}
    private boolean canNavigate(){if(book==null){status.setText("请先打开文档");return false;}if(!navigationReady){status.setText("请更新并重启后台，再刷新书架");return false;}return true;}
    private void navigateTo(String expected,int target,int within){
        if(!key().equals(expected)||book==null)return;
        if(target<0||target>=book.optInt("chunks")||within<0){status.setText("位置已失效，请刷新文档");return;}
        pause("已暂停，正在跳转…");position=target;offset=within;persist(true);content.setText("正在加载所选位置…");fetchPart(false);
    }
    private void showChapters(int start){
        if(!canNavigate())return;pause("已暂停，请选择章节或分节");final String expected=key();final int ticket=epoch,expectedPosition=position;
        request("api/reader/navigation?id="+expected+"&start="+start+"&limit=50",null,result->{
            if(!ReaderSegments.current(expected,expectedPosition,ticket,key(),position,epoch))return;
            JSONArray items=result.optJSONArray("items");if(items==null||items.length()==0){status.setText("没有可用目录，可使用段落跳转或书签");return;}
            String[] labels=new String[items.length()];for(int i=0;i<labels.length;i++){JSONObject item=items.optJSONObject(i);labels[i]=item.optString("title")+" · 第"+(item.optInt("position")+1)+"段";}
            AlertDialog.Builder dialog=new AlertDialog.Builder(this).setTitle("章节 / 分节（"+(start+1)+"–"+(start+items.length())+" / "+result.optInt("total")+"）").setItems(labels,(d,w)->{JSONObject item=items.optJSONObject(w);navigateTo(expected,item.optInt("position"),item.optInt("offset"));}).setNeutralButton("关闭",null);
            if(start>0)dialog.setNegativeButton("上一页",(d,w)->showChapters(Math.max(0,start-50)));
            if(start+items.length()<result.optInt("total"))dialog.setPositiveButton("下一页",(d,w)->showChapters(start+items.length()));
            dialog.show();status.setText(result.optString("note"));
        });
    }
    private void addBookmark(){
        if(!canNavigate())return;pause("已暂停，请为当前位置添加书签");
        if(position>=book.optInt("chunks")){status.setText("全文已读完，请先转到需要标记的位置");return;}
        final String expected=key();final int at=position,within=offset;
        EditText name=new EditText(this);name.setSingleLine(true);name.setHint("可留空，最多80字");name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(80)});
        new AlertDialog.Builder(this).setTitle("当前位置 · 第"+(at+1)+"段").setView(name).setNegativeButton("取消",null).setPositiveButton("保存",(d,w)->request("api/reader/bookmark",json("action","add","book",expected,"position",at,"offset",within,"label",name.getText().toString()),r->{if(key().equals(expected))status.setText(r.optBoolean("duplicate")?"此处已有书签，可在我的书签中查看":"书签已保存到后台；可随文档库备份");})).show();
    }
    private void showBookmarks(){
        if(!canNavigate())return;pause("已暂停，正在读取书签…");final String expected=key();final int ticket=epoch;
        request("api/reader/bookmarks?id="+expected,null,result->{
            if(!key().equals(expected)||ticket!=epoch)return;
            JSONArray items=result.optJSONArray("items");if(items==null||items.length()==0){status.setText("这份文档还没有书签");return;}
            String[] labels=new String[items.length()];for(int i=0;i<labels.length;i++){JSONObject item=items.optJSONObject(i);labels[i]=item.optString("label")+" · 第"+(item.optInt("position")+1)+"段\n"+item.optString("preview");}
            new AlertDialog.Builder(this).setTitle("我的书签").setItems(labels,(d,w)->{
                JSONObject item=items.optJSONObject(w);new AlertDialog.Builder(this).setTitle(item.optString("label")).setItems(new String[]{"转到书签（不自动朗读）","重命名","删除书签"},(a,choice)->{
                    if(choice==0)navigateTo(expected,item.optInt("position"),item.optInt("offset"));
                    else if(choice==1){EditText name=new EditText(this);name.setSingleLine(true);name.setText(item.optString("label"));name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(80)});new AlertDialog.Builder(this).setTitle("重命名书签").setView(name).setNegativeButton("取消",null).setPositiveButton("保存",(x,y)->request("api/reader/bookmark",json("action","rename","book",expected,"id",item.optString("id"),"label",name.getText().toString()),r->{if(key().equals(expected))showBookmarks();})).show();}
                    else new AlertDialog.Builder(this).setMessage("删除书签“"+item.optString("label")+"”？不会删除文档。").setNegativeButton("取消",null).setPositiveButton("删除",(x,y)->request("api/reader/bookmark",json("action","delete","book",expected,"id",item.optString("id")),r->{if(key().equals(expected))showBookmarks();})).show();
                }).setNegativeButton("关闭",null).show();
            }).setNegativeButton("关闭",null).show();
        });
    }
    @Override protected void onResume(){super.onResume();resumed=true;}
    @Override protected void onPause(){resumed=false;if(sleepTimer.active())clearSleepTimer("离开朗读页，定时已取消");pause("已暂停，进度已保存，下次可继续");super.onPause();}
    @Override protected void onDestroy(){catalogRequests.invalidate();findRequests.invalidate();File unfinished=preparingTextExport;if(unfinished!=null)unfinished.delete();clearSleepTimer("定时已取消");pause("已暂停");destroyed=true;handler.removeCallbacksAndMessages(null);if(tts!=null)tts.shutdown();io.shutdown();audioControl.shutdown();exports.shutdown();super.onDestroy();}
}
