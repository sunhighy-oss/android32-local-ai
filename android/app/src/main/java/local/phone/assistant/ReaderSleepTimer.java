package local.phone.assistant;

/** Session-only deadline using elapsed time; it never starts playback. */
final class ReaderSleepTimer {
    private String owner="";
    private long deadline;
    void set(String book,int minutes,long now){
        if(book==null||book.isEmpty())throw new IllegalArgumentException("请先打开文档");
        if(minutes!=1&&minutes!=5&&minutes!=10&&minutes!=20&&minutes!=30&&minutes!=60)throw new IllegalArgumentException("定时分钟数无效");
        long duration=minutes*60000L;
        if(now<0||now>Long.MAX_VALUE-duration)throw new IllegalArgumentException("计时状态无效，请重试");
        owner=book;deadline=now+duration;
    }
    boolean active(){return !owner.isEmpty();}
    boolean matches(String book){return active()&&owner.equals(book);}
    long remainingSeconds(long now){
        if(now<0)throw new IllegalArgumentException("计时状态无效");
        if(!active()||now>=deadline)return 0;
        long remaining=deadline-now;
        return remaining/1000+(remaining%1000==0?0:1);
    }
    boolean due(String book,long now){return matches(book)&&now>=deadline;}
    void cancel(){owner="";deadline=0;}
}
