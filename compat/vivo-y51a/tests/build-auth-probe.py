from pathlib import Path
import importlib.util,tempfile,subprocess,os,zipfile
root=Path(__file__).resolve().parents[3];src=root/'android/app/src/main/java/local/phone/assistant';bt=root/'.android-tools/sdk/build-tools/35.0.0';jdk=root/'.android-tools/jdk/Contents/Home';jar=root/'.android-tools/sdk/platforms/android-35/android.jar'
s=importlib.util.spec_from_file_location('variant',root/'compat/vivo-y51a/build-phone-app.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
env=dict(os.environ,JAVA_HOME=str(jdk));env['PATH']=str(jdk/'bin')+os.pathsep+env.get('PATH','')
def run(args):subprocess.run(list(map(str,args)),env=env,check=True,capture_output=True)
with tempfile.TemporaryDirectory(prefix='y51a-auth-test-') as t:
 w=Path(t);classes=w/'classes';dex=w/'dex';classes.mkdir();dex.mkdir();api=w/'ApiClient.java';api.write_text(m.patch_api((src/'ApiClient.java').read_text()))
 run([jdk/'bin/javac','-source','8','-target','8','-bootclasspath',str(bt/'core-lambda-stubs.jar')+os.pathsep+str(jar),'-d',classes,api,src/'BackupIO.java',src/'ReaderTextTransfer.java',root/'compat/vivo-y51a/tests/ApiClientRestartProbe.java'])
 with zipfile.ZipFile(w/'classes.jar','w') as z:
  for p in classes.rglob('*.class'):z.write(p,str(p.relative_to(classes)))
 run([jdk/'bin/java','-cp',bt/'lib/d8.jar','com.android.tools.r8.D8','--min-api','22','--lib',jar,'--output',dex,w/'classes.jar'])
 with zipfile.ZipFile('/private/tmp/y51a-auth-probe.jar','w') as z:
  for p in dex.glob('*.dex'):z.write(p,p.name)
print('Auth probe built')
