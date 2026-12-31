package local.phone.assistant;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.MotionEvent;
import android.view.View;

final class PhotoCropView extends View {
    private Bitmap image;
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    private final RectF display=new RectF();
    private float left=0,top=0,right=1,bottom=1,anchorX,anchorY;
    private float[] previous;
    PhotoCropView(Context context){super(context);setBackgroundColor(Color.BLACK);setContentDescription("照片裁剪区域：拖动框选文字；不框选则使用整张照片");}
    void image(Bitmap value){image=value;previous=null;left=top=0;right=bottom=1;invalidate();}
    int[] selection(){if(image==null)throw new IllegalStateException("照片未就绪");return CropGeometry.pixels(image.getWidth(),image.getHeight(),left,top,right,bottom);}
    @Override protected void onDraw(Canvas canvas){
        super.onDraw(canvas);if(image==null||image.isRecycled())return;
        float scale=Math.min((float)getWidth()/image.getWidth(),(float)getHeight()/image.getHeight());
        float w=image.getWidth()*scale,h=image.getHeight()*scale;display.set((getWidth()-w)/2,(getHeight()-h)/2,(getWidth()+w)/2,(getHeight()+h)/2);
        paint.setStyle(Paint.Style.FILL);paint.setColor(Color.WHITE);canvas.drawBitmap(image,null,display,paint);
        float x0=display.left+left*w,y0=display.top+top*h,x1=display.left+right*w,y1=display.top+bottom*h;
        paint.setColor(0x99000000);canvas.drawRect(display.left,display.top,display.right,y0,paint);canvas.drawRect(display.left,y1,display.right,display.bottom,paint);canvas.drawRect(display.left,y0,x0,y1,paint);canvas.drawRect(x1,y0,display.right,y1,paint);
        paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(3*getResources().getDisplayMetrics().density);paint.setColor(Color.CYAN);canvas.drawRect(x0,y0,x1,y1,paint);paint.setStyle(Paint.Style.FILL);
    }
    @Override public boolean onTouchEvent(MotionEvent event){
        if(image==null||!isEnabled()||display.width()<=0)return false;
        float x=Math.max(0,Math.min(1,(event.getX()-display.left)/display.width())),y=Math.max(0,Math.min(1,(event.getY()-display.top)/display.height()));
        if(event.getAction()==MotionEvent.ACTION_DOWN){if(!display.contains(event.getX(),event.getY()))return false;previous=new float[]{left,top,right,bottom};anchorX=x;anchorY=y;getParent().requestDisallowInterceptTouchEvent(true);return true;}
        if(previous==null)return false;
        if(event.getAction()==MotionEvent.ACTION_MOVE||event.getAction()==MotionEvent.ACTION_UP){left=Math.min(x,anchorX);right=Math.max(x,anchorX);top=Math.min(y,anchorY);bottom=Math.max(y,anchorY);if(event.getAction()==MotionEvent.ACTION_UP){if((right-left)*image.getWidth()<16||(bottom-top)*image.getHeight()<16){left=previous[0];top=previous[1];right=previous[2];bottom=previous[3];}previous=null;getParent().requestDisallowInterceptTouchEvent(false);performClick();}invalidate();return true;}
        if(event.getAction()==MotionEvent.ACTION_CANCEL){left=previous[0];top=previous[1];right=previous[2];bottom=previous[3];previous=null;invalidate();return true;}return false;
    }
    @Override public boolean performClick(){super.performClick();return true;}
}
