package local.phone.assistant;

import android.graphics.Bitmap;
import org.json.JSONArray;
import org.json.JSONObject;
import org.tensorflow.lite.DataType;
import org.tensorflow.lite.Interpreter;
import java.io.File;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

/** CPU-only quantized COCO SSD, one photo at a time. No network or text model. */
public final class LiteObjectDetector implements AutoCloseable {
    public static final float MIN_SCORE = 0.55f;
    private final Interpreter interpreter;
    public LiteObjectDetector(File model) {
        interpreter = new Interpreter(model, new Interpreter.Options().setNumThreads(2).setUseNNAPI(false));
        if (!Arrays.equals(interpreter.getInputTensor(0).shape(),new int[]{1,300,300,3})
                || interpreter.getInputTensor(0).dataType()!=DataType.UINT8) {
            interpreter.close();throw new IllegalArgumentException("辨物模型输入格式不匹配");
        }
    }
    public JSONObject detect(Bitmap original) throws Exception {
        long started=android.os.SystemClock.elapsedRealtime();
        Bitmap scaled=Bitmap.createScaledBitmap(original,300,300,true);
        ByteBuffer input=ByteBuffer.allocateDirect(300*300*3).order(ByteOrder.nativeOrder());
        int[] pixels=new int[300*300];scaled.getPixels(pixels,0,300,0,0,300,300);
        for(int pixel:pixels){input.put((byte)(pixel>>16));input.put((byte)(pixel>>8));input.put((byte)pixel);}
        if(scaled!=original)scaled.recycle();input.rewind();
        float[][][] locations=new float[1][10][4];float[][] classes=new float[1][10];
        float[][] scores=new float[1][10];float[] count=new float[1];
        Map<Integer,Object> outputs=new HashMap<>();outputs.put(0,locations);outputs.put(1,classes);outputs.put(2,scores);outputs.put(3,count);
        interpreter.runForMultipleInputsOutputs(new Object[]{input},outputs);
        JSONArray detections=new JSONArray();int limit=Math.min(10,Math.max(0,(int)count[0]));
        for(int i=0;i<limit;i++){
            if(Float.isNaN(scores[0][i])||scores[0][i]<MIN_SCORE||scores[0][i]>1)continue;
            // This exact TensorFlow COCO model uses zero-based class indices; TSV uses category IDs 1..90.
            int category=Math.round(classes[0][i])+1;
            if(category<1||category>90)continue;
            JSONObject item=new JSONObject();item.put("category_id",category);item.put("score",scores[0][i]);
            JSONArray box=new JSONArray();for(float value:locations[0][i])box.put(Math.max(0,Math.min(1,value)));
            item.put("box_yxyx",box);detections.put(item);
        }
        JSONObject result=new JSONObject();result.put("engine","ssd-mobilenet-v1-quant-cpu");
        result.put("inference_ms",android.os.SystemClock.elapsedRealtime()-started);
        result.put("minimum_score",MIN_SCORE);result.put("detections",detections);return result;
    }
    public void close(){interpreter.close();}
}
