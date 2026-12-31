package local.phone.assistant;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;

/** Private, one-shot PendingIntent destination; never executes received commands. */
public final class TermuxResultReceiver extends BroadcastReceiver {
    static final String PREFS = "termux_bridge";
    static String limited(String value) {
        if(value==null)return "";
        return value.length()>2500?value.substring(0,2500):value;
    }
    @Override public void onReceive(Context context, Intent intent) {
        if(intent==null||intent.getData()==null)return;
        SharedPreferences prefs=context.getSharedPreferences(PREFS,Context.MODE_PRIVATE);
        String id=intent.getData().getLastPathSegment();
        if(id==null||!id.equals(prefs.getString("request_id",""))||!prefs.getString("state","").equals("pending"))return;
        Bundle result=intent.getBundleExtra("result");
        if(result==null)return;
        int error=result.getInt("err",0),exit=result.getInt("exitCode",-1);
        boolean success=error==-1&&exit==0;
        String details=limited(result.getString("errmsg",""));
        String stderr=limited(result.getString("stderr",""));
        if(!stderr.isEmpty())details+=(details.isEmpty()?"":"\n")+stderr;
        prefs.edit().putString("state",success?"command_ok":"failed")
            .putInt("exit_code",exit).putInt("termux_error",error)
            .putString("details",limited(details)).putLong("finished_at",System.currentTimeMillis()).apply();
    }
}
