"""Compile the actual detector plus the pinned runtime into an app_process probe."""
from pathlib import Path
import argparse,subprocess,os,zipfile,tempfile

root=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--resources',type=Path,default=root/'.android-tools/y51a-vision-lite');args=p.parse_args()
bt=root/'.android-tools/sdk/build-tools/35.0.0';jdk=root/'.android-tools/jdk/Contents/Home';jar=root/'.android-tools/sdk/platforms/android-35/android.jar'
src=root/'compat/vivo-y51a/vision-lite/src/local/phone/assistant'
env=dict(os.environ,JAVA_HOME=str(jdk));env['PATH']=str(jdk/'bin')+os.pathsep+env.get('PATH','')
def run(a):
 r=subprocess.run(list(map(str,a)),env=env,capture_output=True,text=True)
 if r.returncode:raise RuntimeError(r.stdout+r.stderr)
with tempfile.TemporaryDirectory(prefix='y51a-vision-probe-') as tmp:
 w=Path(tmp);classes=w/'classes';dex=w/'dex';classes.mkdir();dex.mkdir()
 run([jdk/'bin/javac','-source','8','-target','8','-bootclasspath',str(bt/'core-lambda-stubs.jar')+os.pathsep+str(jar),'-classpath',args.resources/'classes.jar','-d',classes,src/'LiteObjectDetector.java',src/'LiteVisionProbe.java'])
 with zipfile.ZipFile(w/'classes.jar','w') as z:
  for f in classes.rglob('*.class'):z.write(f,str(f.relative_to(classes)))
 run([jdk/'bin/java','-cp',bt/'lib/d8.jar','com.android.tools.r8.D8','--min-api','22','--lib',jar,'--output',dex,w/'classes.jar',args.resources/'classes.jar'])
 with zipfile.ZipFile('/private/tmp/y51a-lite-vision-probe.jar','w') as z:
  for f in dex.glob('*.dex'):z.write(f,f.name)
print('/private/tmp/y51a-lite-vision-probe.jar')
