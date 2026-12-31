#!/usr/bin/env python3
"""Build an isolated Y51A app with the verified ARMv7 TensorFlow Lite runtime."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,shutil,sys,tempfile,types,zipfile

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
PINNED={
 'tensorflow-lite-2.4.0.aar':'c413be419ee33eb9d8ada9564f086c2f858748f3e70cd024363f0756e3c42c2c',
 'ssd-mobilenet.zip':'a809cd290b4d6a2e8a9d5dad076e0bd695b8091974e0eed1052b480b2f21b6dc'
}


def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
 p=argparse.ArgumentParser();p.add_argument('--resources',type=Path,default=ROOT/'.android-tools/y51a-vision-lite');args=p.parse_args()
 resources=args.resources
 for name,sha in PINNED.items():
  if digest(resources/name)!=sha:raise ValueError('Resource checksum mismatch: '+name)
 aar=zipfile.ZipFile(resources/'tensorflow-lite-2.4.0.aar');modelzip=zipfile.ZipFile(resources/'ssd-mobilenet.zip')
 labels=modelzip.read('labelmap.txt').decode().splitlines()
 categories={int(parts[0]):parts[1] for parts in (line.split('\t') for line in (HERE/'vision-lite/categories.tsv').read_text().splitlines())}
 if len(categories)!=80 or any(labels[n]=='???' for n in categories):raise ValueError('COCO category mapping mismatch')
 out=ROOT/'dist/vivo-y51a';out.mkdir(parents=True,exist_ok=True)
 spec=importlib.util.spec_from_file_location('variant',HERE/'build-phone-app.py');variant=importlib.util.module_from_spec(spec);spec.loader.exec_module(variant)
 with tempfile.TemporaryDirectory(prefix='y51a-vision-app-') as tmp:
  root=Path(tmp);shutil.copytree(ROOT/'android/app/src',root/'android/app/src')
  gradle=(ROOT/'android/app/build.gradle').read_text()
  assert 'versionCode 4' in gradle and "versionName '0.4.0'" in gradle
  (root/'android/app/build.gradle').write_text(gradle.replace('versionCode 4','versionCode 10').replace("versionName '0.4.0'","versionName '0.4.5-y51a'"))
  for name in ['.android-tools','assistant','assets']:(root/name).symlink_to(ROOT/name,target_is_directory=True)
  (root/'dist').mkdir();(root/'dist/phone-assistant-debug.apk').symlink_to(ROOT/'dist/phone-assistant-debug.apk')
  java=root/'android/app/src/main/java/local/phone/assistant'
  main=variant.patch_main((java/'MainActivity.java').read_text())
  main=main.replace('持续唤醒与图片辨物暂未部署。','持续唤醒未启用；拍照辨物请进入镜头页。')
  old='page.addView(button("拍照辨物 · 暂未启用",v->showVisionLimitation()));'
  assert main.count(old)==1
  main=main.replace(old,'page.addView(button("拍照辨物 · 离线试用",v->startActivity(new Intent(this,LiteVisionActivity.class))));')
  (java/'MainActivity.java').write_text(main)
  (java/'ApiClient.java').write_text(variant.patch_api((java/'ApiClient.java').read_text()))
  segments=java/'ReaderSegments.java';segments.write_text(segments.read_text().replace('begin+96','begin+60'))
  for name in ['LiteObjectDetector.java','LiteVisionActivity.java']:
   shutil.copy2(HERE/'vision-lite/src/local/phone/assistant'/name,java/name)
  manifest=root/'android/app/src/main/AndroidManifest.xml';s=manifest.read_text()
  s=s.replace('android:label="小荣本地助手"','android:label="小荣助手 · Y51A"')
  s=s.replace('<activity android:name=".MainActivity"','<activity android:name=".LiteVisionActivity" android:exported="false" android:screenOrientation="portrait" />\n        <activity android:name=".MainActivity"')
  manifest.write_text(s)
  assets=root/'android/app/src/main/assets/vision-lite';assets.mkdir(parents=True,exist_ok=True)
  (assets/'detect.tflite').write_bytes(modelzip.read('detect.tflite'))
  shutil.copy2(HERE/'vision-lite/categories.tsv',assets/'categories.tsv')
  if (HERE/'vision-lite/THIRD_PARTY_NOTICES.txt').is_file():shutil.copy2(HERE/'vision-lite/THIRD_PARTY_NOTICES.txt',assets/'THIRD_PARTY_NOTICES.txt')
  (assets/'TENSORFLOW_LICENSE.txt').write_bytes(aar.read('LICENSE'))
  runtime=root/'runtime';runtime.mkdir()
  (runtime/'classes.jar').write_bytes(aar.read('classes.jar'))
  (runtime/'libtensorflowlite_jni.so').write_bytes(aar.read('jni/armeabi-v7a/libtensorflowlite_jni.so'))
  # Extend a temporary copy of the sealed dependency-free builder; do not edit it.
  source=(ROOT/'scripts/build-apk-offline.py').read_text()
  old="run([jdk/'bin/javac','-source','8','-target','8',"
  assert source.count(old)==1
  source=source.replace(old,"run([jdk/'bin/javac','-classpath',ROOT/'runtime/classes.jar','-source','8','-target','8',")
  old="'--output',dex,classjar],env)";assert source.count(old)==1
  source=source.replace(old,"'--output',dex,classjar,ROOT/'runtime/classes.jar'],env)")
  old="            for f in dex.glob('*.dex'):z.write(f,f.name)";assert source.count(old)==1
  source=source.replace(old,old+"\n            z.write(ROOT/'runtime/libtensorflowlite_jni.so','lib/armeabi-v7a/libtensorflowlite_jni.so')")
  builder=types.ModuleType('y51a_vision_builder');builder.__file__=str(ROOT/'scripts/build-apk-offline.py')
  exec(compile(source,builder.__file__,'exec'),builder.__dict__);builder.ROOT=root
  oldargv=sys.argv;sys.argv=['build','--output',str(out/'phone-assistant-y51a.apk')]
  try:builder.main()
  finally:sys.argv=oldargv
  with zipfile.ZipFile(out/'phone-assistant-y51a.apk') as z:
   assert hashlib.sha256(z.read('assets/vision-lite/detect.tflite')).hexdigest()==digest(assets/'detect.tflite')
   assert z.read('lib/armeabi-v7a/libtensorflowlite_jni.so')==(runtime/'libtensorflowlite_jni.so').read_bytes()
  overlay=HERE/'phone-app-overlay';overlay.mkdir(exist_ok=True)
  for name in ['MainActivity.java','ApiClient.java','LiteObjectDetector.java','LiteVisionActivity.java']:shutil.copy2(java/name,overlay/name)
  report={'runtime':'TensorFlow Lite 2.4.0 / armeabi-v7a / CPU 2 threads','model':'COCO SSD MobileNet V1 quantized 2018-06-29',
          'input':'uint8 RGB 300x300','categories':80,'resources_sha256':PINNED,
          'model_sha256':digest(assets/'detect.tflite'),'native_library_sha256':digest(runtime/'libtensorflowlite_jni.so'),
          'apk_sha256':digest(out/'phone-assistant-y51a.apk'),'network_needed_for_inference':False,
          'physical_app_camera_test':'pending','phone_runtime_probe':'passed separately; see vision-lite-probes.json'}
  (out/'vision-lite-resources.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 print('Y51A vision-capable APK built; camera/UI acceptance remains pending.')


if __name__=='__main__':main()
