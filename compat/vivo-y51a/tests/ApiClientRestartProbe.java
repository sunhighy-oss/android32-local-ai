package local.phone.assistant;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import org.json.JSONObject;
import org.json.JSONArray;
public class ApiClientRestartProbe {
 public static void main(String[] args)throws Exception {
  File root=new File("/data/data/com.termux/files/home/phone-assistant-y51a");
  File go=new File(root,"auth-probe-go"),ready=new File(root,"auth-probe-ready");go.delete();ready.delete();
  ApiClient api=new ApiClient(18765);api.request("api/diagnostics",null);
  try(FileOutputStream out=new FileOutputStream(ready)){out.write(1);}
  System.out.println("AUTH_TOKEN_CACHED_WAITING_RESTART");
  long end=System.currentTimeMillis()+120000;
  while(!go.exists()&&System.currentTimeMillis()<end)Thread.sleep(200);
  if(!go.exists())throw new Exception("Restart probe timed out before signal");
  Bitmap bitmap=Bitmap.createBitmap(800,200,Bitmap.Config.ARGB_8888);Canvas canvas=new Canvas(bitmap);canvas.drawColor(Color.WHITE);Paint paint=new Paint();paint.setColor(Color.BLACK);paint.setTextSize(80);canvas.drawText("Y51A AUTH TEST",30,120,paint);
  ByteArrayOutputStream image=new ByteArrayOutputStream();bitmap.compress(Bitmap.CompressFormat.JPEG,85,image);bitmap.recycle();
  JSONObject body=new JSONObject();body.put("image",Base64.encodeToString(image.toByteArray(),Base64.NO_WRAP));body.put("action","photo");
  JSONObject task=api.request("api/camera/upload",body);String id=task.getString("id");
  end=System.currentTimeMillis()+45000;
  while(System.currentTimeMillis()<end){
   JSONArray tasks=api.request("api/status",null).getJSONArray("tasks");
   for(int i=0;i<tasks.length();i++){
    JSONObject t=tasks.getJSONObject(i);if(!id.equals(t.optString("id")))continue;
    if("succeeded".equals(t.optString("state"))){System.out.println("AUTH_RESTART_PHOTO_UPLOAD_PASSED "+id);return;}
    if("failed".equals(t.optString("state")))throw new Exception(t.optString("error"));
   }
   Thread.sleep(500);
  }
  throw new Exception("Photo upload task did not finish");
 }
}
