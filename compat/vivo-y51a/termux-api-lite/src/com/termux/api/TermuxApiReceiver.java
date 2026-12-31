package com.termux.api;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import com.termux.api.util.ResultReturner;
public class TermuxApiReceiver extends BroadcastReceiver {
 public void onReceive(Context context, Intent intent) {
  String method=intent.getStringExtra("api_method");
  context.getSharedPreferences("compat-status",0).edit().putString("last_method",String.valueOf(method)).putLong("received_ms",System.currentTimeMillis()).commit();
  if("TextToSpeech".equals(method)) TextToSpeechAPI.onReceive(context,intent);
  else if("MediaPlayer".equals(method)) MediaPlayerAPI.onReceive(context,intent);
  else if("MicRecorder".equals(method)) MicRecorderAPI.onReceive(context,intent);
  else ResultReturner.returnData(this,intent,out -> out.print("{\"error\":\"Unsupported API in Y51A compatibility subset\"}"));
 }
}
