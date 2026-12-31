from pathlib import Path
import subprocess,tempfile,zipfile,os
root=Path(__file__).resolve().parents[3]
bt=root/'.android-tools/sdk/build-tools/35.0.0';jdk=root/'.android-tools/jdk/Contents/Home';jar=root/'.android-tools/sdk/platforms/android-35/android.jar'
env=dict(os.environ,JAVA_HOME=str(jdk));env['PATH']=str(jdk/'bin')+os.pathsep+env.get('PATH','')
def run(args):
 r=subprocess.run(list(map(str,args)),capture_output=True,text=True,env=env)
 if r.returncode:raise RuntimeError(r.stdout+r.stderr)
with tempfile.TemporaryDirectory(prefix='y51a-tts-probe-') as t:
 w=Path(t);classes=w/'classes';dex=w/'dex';classes.mkdir();dex.mkdir()
 run([jdk/'bin/javac','-source','8','-target','8','-bootclasspath',str(bt/'core-lambda-stubs.jar')+os.pathsep+str(jar),'-d',classes,root/'compat/vivo-y51a/tests/TtsSynthesisProbe.java'])
 with zipfile.ZipFile(w/'classes.jar','w') as z:
  for f in classes.rglob('*.class'):z.write(f,str(f.relative_to(classes)))
 run([jdk/'bin/java','-cp',bt/'lib/d8.jar','com.android.tools.r8.D8','--min-api','22','--lib',jar,'--output',dex,w/'classes.jar'])
 with zipfile.ZipFile('/private/tmp/y51a-tts-probe.jar','w') as z:
  for f in dex.glob('*.dex'):z.write(f,f.name)
print('/private/tmp/y51a-tts-probe.jar')
