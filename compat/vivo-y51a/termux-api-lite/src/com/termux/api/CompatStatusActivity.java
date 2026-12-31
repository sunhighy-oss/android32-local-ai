package com.termux.api;
import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;
public class CompatStatusActivity extends Activity {
 protected void onCreate(Bundle state){super.onCreate(state);TextView text=new TextView(this);text.setPadding(24,40,24,24);text.setText("Y51A 语音兼容桥已启用。\n仅支持朗读、提示音播放与录音。\n请返回小荣助手继续使用。");setContentView(text);}
}
