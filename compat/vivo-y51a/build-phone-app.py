#!/usr/bin/env python3
"""Build an isolated Y51A compatibility APK without modifying the frozen app."""
import importlib.util,tempfile,shutil,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]

def patch_main(s):
 s=s.replace('/data/data/com.termux/files/home/phone-assistant-base/','/data/data/com.termux/files/home/phone-assistant-y51a/')
 s=s.replace('LIVE+"smoke/config.json"','LIVE+"config.json"')
 lines=s.splitlines()
 remove=['buttons(page,new String[]{"开启唤醒"','page.addView(button("原生语音服务（离线试验）"','page.addView(button("系统识别窗口（旧兼容入口）"','page.addView(button("输入法语音：打开键盘"','hint(page,"也可点输入框','hint(page,"Vosk是可选试用入口','hint(page,"勾选后只做识别','hint(page,"说“小荣小荣”','page.addView(button("拍照辨物：名称和简介"','card.addView(button("识别这张照片的物品"']
 s='\n'.join(line for line in lines if not any(x in line for x in remove))+'\n'
 # The installed ARMv7 server lacks --mmproj. Keep a visible, explanation-only entry.
 anchor='page.addView(button("拍照外文译中文",v->take("translate_zh")));'
 assert s.count(anchor)==1
 s=s.replace(anchor,anchor+'''\n        page.addView(button("拍照辨物 · 暂未启用",v->showVisionLimitation()));''')
 anchor='    private void makeCamera() {'
 assert s.count(anchor)==1
 s=s.replace(anchor,'''    private void showVisionLimitation(){
        new AlertDialog.Builder(this).setTitle("拍照辨物暂未启用")
            .setMessage("拍照辨物用于识别物品的名称并介绍其用途。\\n\\n本机为约2GB内存的32位旧版Android手机，目前的离线运行环境尚不支持辨物，也未部署视觉模型，因此暂时保留此入口。\\n\\n您仍可使用拍照读字和文字翻译。点击本按钮不会拍照、提交翻译或启动辨物任务。")
            .setPositiveButton("知道了",null).show();
    }
    private void makeCamera() {''')
 s=s.replace('page.addView(wakeState);','page.addView(wakeState);wakeState.setVisibility(View.GONE);hint(page,"Y51A低资源模式：请用PCM离线录音，核对文字后发送。持续唤醒与图片辨物暂未部署。");')
 s=s.replace('page.addView(reviewVoice);','page.addView(reviewVoice);reviewVoice.setVisibility(View.GONE);')
 s=s.replace('page.addView(record);','page.addView(record);record.setVisibility(View.GONE);')
 s=s.replace('page.addView(recordVosk);','page.addView(recordVosk);recordVosk.setVisibility(View.GONE);')
 s=s.replace('page.addView(recordMusic);','page.addView(recordMusic);recordMusic.setVisibility(View.GONE);hint(page,"语音找歌请在对话页用PCM录音，核对后发送播放指令。");')
 s=s.replace('● 原生PCM录音（提速试用）','● PCM离线录音（先核对）')
 old='card.addView(button("翻译原文 · "'
 assert old in s
 s=s.replace(old,'''card.addView(button("选择翻译目标",v->chooseTranslationTarget()));
            card.addView(button("翻译原文 · "''')
 old='private String source(){'
 assert old in s
 s=s.replace(old,'''private void chooseTranslationTarget(){
        new AlertDialog.Builder(this).setTitle("将中文 / 原文翻译为")
            .setSingleChoiceItems(LANG_NAMES,language.getSelectedItemPosition(),(dialog,which)->{
                language.setSelection(which);
                getPreferences(0).edit().putInt("language",which).apply();
                notice.setText("翻译目标已设为："+LANG_NAMES[which]+"。请核对原文后点击翻译。");
                lastSignature="";dialog.dismiss();poll();
            }).setNegativeButton("取消",null).show();
    }
    private String source(){''')
 old='private void translateText(String value,boolean reverse){post("api/translate",json("text",value,"target_language",reverse?"zh":target(),"source_language",source()));}'
 assert old in s
 s=s.replace(old,'''private void translateText(String value,boolean reverse){
        if(value==null || value.trim().isEmpty()){
            notice.setText("还没有待翻译文字。请先输入或粘贴原文；翻译照片文字时，请在识字结果卡片中点击“翻译原文”。");
            toast("原文为空，请先填写待翻译文字");return;
        }
        if(value.length()>4000){notice.setText("原文超过4000字，请分段翻译。");return;}
        post("api/translate",json("text",value,"target_language",reverse?"zh":target(),"source_language",source()));
    }''')
 old='card.addView(button("原文外文译中文",'
 assert old in s
 s=s.replace(old,'''card.addView(button("恢复识别原文",v->{editor.setText(original);notice.setText("已恢复识别原文，请核对后点击翻译。");}));
            card.addView(button("原文外文译中文",''')
 return s

def patch_api(s):
 old='if ((data != null || path.equals("api/diagnostics")) && token.isEmpty()) token = exchange("api/bootstrap", null).getString("token");'
 assert old in s
 s=s.replace(old,'// Refresh before mutations: API22 streamed POST may throw before exposing HTTP401.\n        if (data != null || path.equals("api/diagnostics")) token = exchange("api/bootstrap", null).getString("token");')
 old='''        } finally { conn.disconnect(); }
    }
    byte[] image'''
 new='''        } catch (java.net.HttpRetryException error) {
            if(error.responseCode()==401)throw new ExpiredToken();
            throw error;
        } finally { conn.disconnect(); }
    }
    byte[] image'''
 assert old in s;s=s.replace(old,new)
 return s

def main():
 out=ROOT/'dist/vivo-y51a';out.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='y51a-phone-app-') as tmp:
  root=Path(tmp)
  shutil.copytree(ROOT/'android/app/src',root/'android/app/src')
  gradle=(ROOT/'android/app/build.gradle').read_text().replace('versionCode 4','versionCode 8').replace("versionName '0.4.0'","versionName '0.4.3-y51a'")
  (root/'android/app/build.gradle').write_text(gradle)
  for name in ['.android-tools','assistant','assets']:(root/name).symlink_to(ROOT/name,target_is_directory=True)
  (root/'dist').mkdir();(root/'dist/phone-assistant-debug.apk').symlink_to(ROOT/'dist/phone-assistant-debug.apk')
  java=root/'android/app/src/main/java/local/phone/assistant'
  for name,fn in [('MainActivity.java',patch_main),('ApiClient.java',patch_api)]:
   p=java/name;p.write_text(fn(p.read_text()))
  p=root/'android/app/src/main/AndroidManifest.xml';p.write_text(p.read_text().replace('android:label="小荣本地助手"','android:label="小荣助手 · Y51A"'))
  spec=importlib.util.spec_from_file_location('builder',ROOT/'scripts/build-apk-offline.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.ROOT=root
  import sys
  old=sys.argv;sys.argv=['build','--output',str(out/'phone-assistant-y51a.apk')]
  try:m.main()
  finally:sys.argv=old
  overlay=Path(__file__).parent/'phone-app-overlay';overlay.mkdir(exist_ok=True)
  for name in ['MainActivity.java','ApiClient.java']:shutil.copy2(java/name,overlay/name)
 print('Y51A-only APK built; frozen source and APK unchanged.')

if __name__=='__main__':main()
