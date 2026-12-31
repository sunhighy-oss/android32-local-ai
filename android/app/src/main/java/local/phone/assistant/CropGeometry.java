package local.phone.assistant;

/** Pure pixel geometry; no image data or Android dependencies. */
final class CropGeometry {
    private static double clamp(double v){if(Double.isNaN(v)||Double.isInfinite(v))throw new IllegalArgumentException("选择区域无效");return Math.max(0,Math.min(1,v));}
    static int[] pixels(int width,int height,double a,double b,double c,double d){
        if(width<1||height<1)throw new IllegalArgumentException("图片尺寸无效");
        double left=clamp(Math.min(a,c)),right=clamp(Math.max(a,c)),top=clamp(Math.min(b,d)),bottom=clamp(Math.max(b,d));
        if(left>=right||top>=bottom)throw new IllegalArgumentException("请框选非空区域");
        int x=Math.min(width-1,(int)Math.floor(left*width)),y=Math.min(height-1,(int)Math.floor(top*height));
        int endX=Math.min(width,Math.max(x+1,(int)Math.ceil(right*width))),endY=Math.min(height,Math.max(y+1,(int)Math.ceil(bottom*height)));
        return new int[]{x,y,endX-x,endY-y};
    }
}
