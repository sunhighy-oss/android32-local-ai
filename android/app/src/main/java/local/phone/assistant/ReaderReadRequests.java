package local.phone.assistant;

import java.util.concurrent.Executor;
import java.util.concurrent.atomic.AtomicLong;

/** Coalesces replaceable reads only. Writes and audio ownership must retain FIFO order. */
final class ReaderReadRequests {
    interface Work { void run(long ticket); }
    private final AtomicLong version=new AtomicLong();
    void submit(Executor executor,Work work){
        final long ticket=version.incrementAndGet();
        executor.execute(()->{if(current(ticket))work.run(ticket);});
    }
    boolean current(long ticket){return version.get()==ticket;}
    void invalidate(){version.incrementAndGet();}
}
