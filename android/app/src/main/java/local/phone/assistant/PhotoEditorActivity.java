package local.phone.assistant;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import java.io.InputStream;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.util.Base64;
import android.view.View;
import android.widget.*;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Edits a local copy only; the source task photo is never overwritten. */
public class PhotoEditorActivity extends Activity {
    private final Handler handler=new Handler();
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final ArrayList<Button> buttons=new ArrayList<>();
    private PhotoCropView crop;private TextView status;private Bitmap original,working;
    private volatile boolean destroyed;private boolean busy,submitting;private ApiClient api;private String parent;
    private JSONObject defaults;
    private Button button(String label,View.OnClickListener action){Button b=new Button(this);b.setText(label);b.setAllCaps(false);b.setOnClickListener(action);buttons.add(b);return b;}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(12,12,12,12);root.setBackgroundColor(Color.rgb(243,246,250));setContentView(root);
        root.addView(button("返回（不覆盖原照片）",v->onBackPressed()));status=new TextView(this);status.setText("正在读取照片…");status.setTextSize(16);root.addView(status);
        crop=new PhotoCropView(this);root.addView(crop,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout tools=new LinearLayout(this);tools.addView(button("旋转90°",v->rotate()),new LinearLayout.LayoutParams(0,-2,1));tools.addView(button("重置整图",v->reset()),new LinearLayout.LayoutParams(0,-2,1));root.addView(tools);
        LinearLayout actions=new LinearLayout(this);actions.addView(button("读字",v->submit("ocr",false)),new LinearLayout.LayoutParams(0,-2,1));actions.addView(button("翻译",v->submit("translate",false)),new LinearLayout.LayoutParams(0,-2,1));actions.addView(button("外文译中文",v->submit("translate",true)),new LinearLayout.LayoutParams(0,-2,1));root.addView(actions);
        setBusy(true);
        try{
            String path=getIntent().getStringExtra("image_path");Uri imported=getIntent().getData();
            if(imported!=null){if(!"content".equals(imported.getScheme())||path!=null)throw new Exception("图片来源无效");}
            else {if(path==null||!path.matches("/api/files/[0-9a-f]{32}/capture\\.jpg"))throw new Exception("照片来源无效");parent=path.split("/")[3];}
            defaults=new JSONObject(getIntent().getStringExtra("options"));api=new ApiClient(getIntent().getIntExtra("port",18765));
            worker.execute(()->{Bitmap decoded=null;try{
                byte[] jpeg;
                if(imported==null)jpeg=api.image(path);
                else try(InputStream stream=getContentResolver().openInputStream(imported)){jpeg=ImageInput.read(stream);}
                BitmapFactory.Options bounds=new BitmapFactory.Options();bounds.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(jpeg,0,jpeg.length,bounds);
                if(bounds.outWidth<1||bounds.outHeight<1||(long)bounds.outWidth*bounds.outHeight>100000000L)throw new Exception("照片尺寸无法处理");
                int edge=Runtime.getRuntime().maxMemory()>=128L*1024*1024?1920:1280;BitmapFactory.Options options=new BitmapFactory.Options();options.inSampleSize=1;
                while(Math.max(bounds.outWidth,bounds.outHeight)/options.inSampleSize>edge)options.inSampleSize*=2;
                decoded=BitmapFactory.decodeByteArray(jpeg,0,jpeg.length,options);if(decoded==null)throw new Exception("照片无法解码");final Bitmap result=decoded;
                handler.post(()->{if(destroyed){result.recycle();return;}original=result;working=result;crop.image(working);setBusy(false);status.setText("先旋转到正向，再拖动框选区域；不框选使用整图。提交会生成新副本。");});
            }catch(Exception error){if(decoded!=null)decoded.recycle();message("照片读取失败："+error.getMessage());}catch(OutOfMemoryError error){if(decoded!=null)decoded.recycle();message("内存不足，请返回后重拍较小范围");}});
        }catch(Exception error){status.setText(error.getMessage());}
    }
    private void setBusy(boolean value){busy=value;for(Button b:buttons)b.setEnabled(!value);buttons.get(0).setEnabled(true);crop.setEnabled(!value);}
    private void message(String value){handler.post(()->{if(!destroyed){setBusy(original==null);status.setText(value);}});}
    private void rotate(){if(working==null||busy)return;try{Matrix matrix=new Matrix();matrix.postRotate(90);Bitmap rotated=Bitmap.createBitmap(working,0,0,working.getWidth(),working.getHeight(),matrix,true);Bitmap previous=working;working=rotated;crop.image(working);if(previous!=original&&previous!=working)previous.recycle();status.setText("已旋转，请重新框选；识别方向以预览为准。");}catch(OutOfMemoryError error){status.setText("内存不足，未旋转；可返回后重拍");}}
    private void reset(){if(original==null||busy)return;Bitmap previous=working;working=original;crop.image(working);if(previous!=original)previous.recycle();status.setText("已恢复原图；源照片未改变。");}
    private void submit(String action,boolean reverse){
        if(working==null||busy)return;Bitmap selected=null;
        try{
            int[] rect=crop.selection();selected=Bitmap.createBitmap(working,rect[0],rect[1],rect[2],rect[3]);
            if(selected==working)selected=working.copy(Bitmap.Config.ARGB_8888,false);
            if(selected==null)throw new Exception("无法创建编辑副本");final Bitmap job=selected;
            JSONObject options=new JSONObject();options.put("action",action);options.put("target_language",reverse?"zh":defaults.optString("target_language","auto"));options.put("source_language",defaults.optString("source_language","auto"));options.put("psm",defaults.optInt("psm",3));options.put("rotation",0);if(parent!=null)options.put("edited_from",parent);else options.put("image_origin","file_import");
            submitting=true;setBusy(true);status.setText("正在提交编辑副本；源文件保留。返回不会保证取消已提交任务。");
            worker.execute(()->{try{
                ByteArrayOutputStream out=new ByteArrayOutputStream();if(!job.compress(Bitmap.CompressFormat.JPEG,90,out))throw new Exception("照片编码失败");byte[] jpeg=out.toByteArray();if(jpeg.length>5*1024*1024)throw new Exception("编辑后的照片过大，请缩小框选范围");
                if(destroyed||Thread.currentThread().isInterrupted())return;
                options.put("image",Base64.encodeToString(jpeg,Base64.NO_WRAP));JSONObject task=api.request("api/camera/upload",options);
                handler.post(()->{if(!destroyed){setResult(RESULT_OK,new Intent().putExtra("task_id",task.optString("id")));finish();}});
            }catch(Exception error){message("提交未确认，请先返回任务列表检查，避免重复提交："+error.getMessage());}catch(OutOfMemoryError error){message("内存不足，提交未确认；请返回任务列表检查");}finally{job.recycle();}});
        }catch(Exception error){if(selected!=null&&selected!=working)selected.recycle();status.setText("未提交："+error.getMessage());}catch(OutOfMemoryError error){if(selected!=null&&selected!=working)selected.recycle();status.setText("内存不足，未提交；可返回后重拍");}
    }
    @Override public void onBackPressed(){if(submitting)setResult(RESULT_CANCELED,new Intent().putExtra("submission_may_continue",true));super.onBackPressed();}
    @Override protected void onDestroy(){destroyed=true;worker.shutdownNow();crop.image(null);if(working!=null&&working!=original)working.recycle();if(original!=null)original.recycle();super.onDestroy();}
}
