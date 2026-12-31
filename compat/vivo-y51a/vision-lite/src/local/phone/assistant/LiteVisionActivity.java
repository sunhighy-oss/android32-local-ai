package local.phone.assistant;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.*;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** Self-contained on-device detection; never sends photos to the text/translation backend. */
public final class LiteVisionActivity extends Activity {
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private CameraPreview preview;private TextView status,result;private ImageView photo;
    private Button capture,pick,read;private Bitmap displayed;
    private volatile boolean destroyed,busy;private boolean cameraOn,ttsReady,foreground;
    private TextToSpeech tts;private String spoken="",pendingSpeech="";
    private static final int PICK_PHOTO=76;
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private Button button(String text,View.OnClickListener click){Button b=new Button(this);b.setText(text);b.setAllCaps(false);b.setMinHeight(dp(48));b.setOnClickListener(click);return b;}
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        ScrollView scroll=new ScrollView(this);LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(dp(14),dp(10),dp(14),dp(20));scroll.addView(page);setContentView(scroll);
        page.addView(button("返回手机助手",v->finish()));
        TextView title=new TextView(this);title.setText("离线拍照辨物 · 试用");title.setTextSize(23);page.addView(title);
        TextView hint=new TextView(this);hint.setText("识别80类常见物品，如杯子、手机、椅子、猫和狗。请对准主体拍照；结果是模型推测，也可能认错或认不出。\n名称和简介均在手机本地生成。");hint.setTextSize(15);page.addView(hint);
        status=new TextView(this);status.setText("点击开启取景，对准目标后拍照。");status.setTextSize(16);page.addView(status);
        preview=new CameraPreview(this,new CameraPreview.Listener(){
            public void message(String text){if(!destroyed)status.setText(text);}
            public void captured(byte[] jpeg){cameraOn=false;preview.stop();process(jpeg,null);}
        });
        page.addView(preview,new LinearLayout.LayoutParams(-1,dp(220)));
        page.addView(button("开启取景",v->startCamera()));
        capture=button("拍照辨物",v->{if(busy)return;if(!cameraOn){startCamera();status.setText("取景已开启，请对准主体，再点击拍照辨物。");return;}preview.capture();});page.addView(capture);
        pick=button("选择一张照片辨物",v->{if(busy)return;preview.stop();cameraOn=false;try{Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.setType("image/*");i.addCategory(Intent.CATEGORY_OPENABLE);i.putExtra(Intent.EXTRA_LOCAL_ONLY,true);i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(i,PICK_PHOTO);}catch(Exception e){status.setText("无法打开文件选择器："+e.getMessage());}});page.addView(pick);
        photo=new ImageView(this);photo.setAdjustViewBounds(true);photo.setMaxHeight(dp(240));page.addView(photo,new LinearLayout.LayoutParams(-1,-2));
        result=new TextView(this);result.setTextSize(20);result.setTextIsSelectable(true);page.addView(result);
        read=button("朗读名称与简介",v->speak(spoken));read.setEnabled(false);page.addView(read);
        tts=new TextToSpeech(this,code->{if(destroyed)return;if(code==TextToSpeech.SUCCESS){int language=tts.setLanguage(Locale.SIMPLIFIED_CHINESE);ttsReady=language>=TextToSpeech.LANG_AVAILABLE;if(ttsReady){tts.setSpeechRate(1.0f);if(!pendingSpeech.isEmpty())speak(pendingSpeech);}else status.setText("当前语音引擎不支持中文，辨物文字仍可查看。");}else status.setText("语音初始化未完成，辨物文字仍可查看；请检查系统语音设置。");});
        if(saved!=null){spoken=saved.getString("spoken","");result.setText(spoken);read.setEnabled(!spoken.isEmpty());}
    }
    private void startCamera(){if(!busy){cameraOn=true;preview.start();}}
    private void speak(String text){
        if(text==null||text.isEmpty()||destroyed||!foreground)return;
        if(!ttsReady){pendingSpeech=text;status.setText("结果已显示，正在准备朗读；首次加载语音模型可能较慢。");return;}
        pendingSpeech="";if(tts.speak(text,TextToSpeech.QUEUE_FLUSH,new Bundle(),"lite-vision-result")==TextToSpeech.ERROR)status.setText("朗读未启动，文字已保留；请检查系统语音设置。");
    }
    @Override protected void onActivityResult(int request,int code,Intent data){
        super.onActivityResult(request,code,data);
        if(request==PICK_PHOTO&&code==RESULT_OK&&data!=null&&data.getData()!=null)process(null,data.getData());
    }
    private void process(byte[] jpeg,android.net.Uri uri){
        if(destroyed||busy)return;busy=true;capture.setEnabled(false);pick.setEnabled(false);read.setEnabled(false);
        if(tts!=null)tts.stop();pendingSpeech="";spoken="";result.setText("");status.setText("正在手机本地辨物……");
        worker.execute(()->{
            Bitmap image=null;File staged=null,model=null;
            try{
                staged=File.createTempFile("vision-input-",".jpg",getCacheDir());
                try(InputStream in=jpeg==null?getContentResolver().openInputStream(uri):new ByteArrayInputStream(jpeg);OutputStream out=new FileOutputStream(staged)){
                    if(in==null)throw new IOException("无法读取照片");byte[] buf=new byte[8192];int n,total=0;
                    while((n=in.read(buf))!=-1){total+=n;if(total>12*1024*1024)throw new IOException("照片超过12MB，请选择较小的照片");out.write(buf,0,n);}
                }
                image=decode(staged);if(destroyed){image.recycle();return;}
                model=copyModel();JSONObject diagnostic;
                try(LiteObjectDetector detector=new LiteObjectDetector(model)){diagnostic=detector.detect(image);}
                Map<Integer,String[]> labels=labels();JSONArray detections=diagnostic.getJSONArray("detections");
                Set<Integer> used=new HashSet<>();StringBuilder summary=new StringBuilder();int shown=0;
                for(int i=0;i<detections.length()&&shown<5;i++){
                    int id=detections.getJSONObject(i).getInt("category_id");String[] label=labels.get(id);
                    if(label==null||!used.add(id))continue;
                    if(shown++==0)summary.append("可能识别到：\n");else summary.append("\n\n");
                    summary.append(label[0]).append("。\n").append(label[1]);
                }
                if(shown==0)summary.append("暂时无法可靠识别。请让主体更清晰、改善光线后重拍；它也可能不在当前支持的80类常见物品中。");
                diagnostic.put("shown_categories",shown);diagnostic.put("network_used",false);
                getSharedPreferences("vision-lite-diagnostic",0).edit().putString("last_result",diagnostic.toString()).apply();
                String text=summary.toString();Bitmap ready=image;image=null;
                runOnUiThread(()->{
                    if(destroyed){ready.recycle();return;}
                    photo.setImageBitmap(ready);if(displayed!=null&&displayed!=ready)displayed.recycle();displayed=ready;
                    spoken=text;result.setText(text);status.setText("本地辨物完成 · 仅供参考");read.setEnabled(true);speak(text);
                });
            }catch(Exception|LinkageError error){
                String message="辨物未完成："+(error.getMessage()==null?error.getClass().getSimpleName():error.getMessage());
                getSharedPreferences("vision-lite-diagnostic",0).edit().putString("last_error",message).apply();
                runOnUiThread(()->{if(!destroyed){status.setText(message);result.setText("请保留错误信息，可返回使用拍照读字与翻译。");}});
            }finally{
                if(image!=null)image.recycle();if(staged!=null)staged.delete();if(model!=null)model.delete();
                runOnUiThread(()->{busy=false;if(!destroyed){capture.setEnabled(true);pick.setEnabled(true);}});
            }
        });
    }
    private Map<Integer,String[]> labels() throws Exception{
        Map<Integer,String[]> labels=new HashMap<>();
        try(BufferedReader reader=new BufferedReader(new InputStreamReader(getAssets().open("vision-lite/categories.tsv"),"UTF-8"))){String line;while((line=reader.readLine())!=null){String[] fields=line.split("\t",3);if(fields.length==3)labels.put(Integer.parseInt(fields[0]),new String[]{fields[1],fields[2]});}}
        return labels;
    }
    private File copyModel() throws Exception{
        // Always copy the packaged, build-verified model; never reuse stale external files.
        File file=File.createTempFile("vision-model-",".tflite",getCacheDir());
        try(InputStream in=getAssets().open("vision-lite/detect.tflite");OutputStream out=new FileOutputStream(file)){byte[] buffer=new byte[16384];int n;while((n=in.read(buffer))!=-1)out.write(buffer,0,n);}
        return file;
    }
    private Bitmap decode(File file) throws Exception{
        BitmapFactory.Options bounds=new BitmapFactory.Options();bounds.inJustDecodeBounds=true;BitmapFactory.decodeFile(file.getPath(),bounds);
        if(bounds.outWidth<=0||bounds.outHeight<=0)throw new IOException("图片格式无法解码");
        BitmapFactory.Options options=new BitmapFactory.Options();options.inSampleSize=1;
        while(Math.max(bounds.outWidth,bounds.outHeight)/options.inSampleSize>1280)options.inSampleSize*=2;
        Bitmap image=BitmapFactory.decodeFile(file.getPath(),options);if(image==null)throw new IOException("图片解码失败");
        int orientation=ExifInterface.ORIENTATION_NORMAL;
        try{orientation=new ExifInterface(file.getPath()).getAttributeInt(ExifInterface.TAG_ORIENTATION,ExifInterface.ORIENTATION_NORMAL);}catch(IOException ignored){}
        Matrix matrix=new Matrix();
        switch(orientation){
            case ExifInterface.ORIENTATION_ROTATE_90:matrix.postRotate(90);break;
            case ExifInterface.ORIENTATION_ROTATE_180:matrix.postRotate(180);break;
            case ExifInterface.ORIENTATION_ROTATE_270:matrix.postRotate(270);break;
            case ExifInterface.ORIENTATION_FLIP_HORIZONTAL:matrix.postScale(-1,1);break;
            case ExifInterface.ORIENTATION_FLIP_VERTICAL:matrix.postScale(1,-1);break;
            case ExifInterface.ORIENTATION_TRANSPOSE:matrix.postRotate(90);matrix.postScale(-1,1);break;
            case ExifInterface.ORIENTATION_TRANSVERSE:matrix.postRotate(270);matrix.postScale(-1,1);break;
        }
        if(!matrix.isIdentity()){Bitmap rotated=Bitmap.createBitmap(image,0,0,image.getWidth(),image.getHeight(),matrix,true);if(rotated!=image)image.recycle();image=rotated;}
        return image;
    }
    @Override protected void onSaveInstanceState(Bundle state){state.putString("spoken",spoken);super.onSaveInstanceState(state);}
    @Override protected void onResume(){super.onResume();foreground=true;}
    @Override protected void onPause(){foreground=false;super.onPause();cameraOn=false;if(preview!=null)preview.stop();pendingSpeech="";if(tts!=null)tts.stop();}
    @Override protected void onDestroy(){destroyed=true;worker.shutdown();if(tts!=null){tts.stop();tts.shutdown();}if(displayed!=null)displayed.recycle();super.onDestroy();}
}
