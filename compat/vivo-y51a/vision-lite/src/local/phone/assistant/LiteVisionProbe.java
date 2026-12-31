package local.phone.assistant;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Debug;
import org.json.JSONObject;
import java.io.File;

/** Run with app_process on the actual API22/ARMv7 phone before any APK installation. */
public final class LiteVisionProbe {
    public static void main(String[] args) throws Exception {
        System.load(args[0]);
        BitmapFactory.Options options=new BitmapFactory.Options();options.inSampleSize=2;
        Bitmap image=args[2].equals("--blank")?Bitmap.createBitmap(300,300,Bitmap.Config.ARGB_8888):BitmapFactory.decodeFile(args[2],options);
        if(image==null)throw new IllegalArgumentException("Test image decode failed");
        long started=android.os.SystemClock.elapsedRealtime();
        try(LiteObjectDetector detector=new LiteObjectDetector(new File(args[1]))){
            JSONObject result=detector.detect(image);
            result.put("load_and_inference_ms",android.os.SystemClock.elapsedRealtime()-started);
            result.put("native_heap_bytes",Debug.getNativeHeapAllocatedSize());
            result.put("process_pss_kib",Debug.getPss());
            System.out.println(result.toString());
        }finally{image.recycle();}
    }
}
