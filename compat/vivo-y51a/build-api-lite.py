#!/usr/bin/env python3
"""Build isolated GPLv3 upstream TTS/media/mic subset for API22; main APK untouched."""
import argparse,json,os,subprocess,tempfile,zipfile,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 p=argparse.ArgumentParser();p.add_argument('--upstream-key',required=True,type=Path);a=p.parse_args()
 sdk=ROOT/'.android-tools/sdk';bt=sdk/'build-tools/35.0.0';jdk=ROOT/'.android-tools/jdk/Contents/Home';jar=sdk/'platforms/android-35/android.jar'
 src=Path(__file__).parent/'termux-api-lite';out=ROOT/'dist/vivo-y51a';out.mkdir(parents=True,exist_ok=True)
 env=dict(os.environ,JAVA_HOME=str(jdk));env['PATH']=str(jdk/'bin')+os.pathsep+env.get('PATH','')
 def run(args):
  q=subprocess.run(list(map(str,args)),env=env,capture_output=True,text=True)
  if q.returncode:raise RuntimeError(q.stderr or q.stdout)
  return q.stdout
 with tempfile.TemporaryDirectory(prefix='y51a-api-') as tmp:
  w=Path(tmp);classes=w/'classes';dex=w/'dex';classes.mkdir();dex.mkdir()
  run([bt/'aapt2','link','-o',w/'base.apk','--manifest',src/'AndroidManifest.xml','-I',jar,'--min-sdk-version','22','--target-sdk-version','22'])
  run([jdk/'bin/javac','-source','8','-target','8','-bootclasspath',str(bt/'core-lambda-stubs.jar')+os.pathsep+str(jar),'-d',classes,*sorted((src/'src').rglob('*.java'))])
  with zipfile.ZipFile(w/'classes.jar','w') as z:
   for f in classes.rglob('*.class'):z.write(f,str(f.relative_to(classes)))
  run([jdk/'bin/java','-cp',bt/'lib/d8.jar','com.android.tools.r8.D8','--min-api','22','--lib',jar,'--output',dex,w/'classes.jar'])
  with zipfile.ZipFile(w/'base.apk') as base,zipfile.ZipFile(w/'unsigned.apk','w') as z:
   for n in base.namelist():z.writestr(n,base.read(n))
   for f in dex.glob('*.dex'):z.write(f,f.name)
  run([bt/'zipalign','-f','4',w/'unsigned.apk',w/'aligned.apk'])
  target=out/'termux-api-y51a-subset.apk'
  run([bt/'apksigner','sign','--ks',a.upstream_key,'--ks-key-alias','alias','--ks-pass','pass:xrj45yWGLbsO7W0v','--key-pass','pass:xrj45yWGLbsO7W0v','--out',target,w/'aligned.apk'])
  cert=run([bt/'apksigner','verify','--print-certs',target])
  if 'b6da01480eefd5fbf2cd3771b8d1021ec791304bdd6c4bf41d3faabad48ee5e1' not in cert:raise ValueError('Signer does not match checked phone Termux')
  (out/'termux-api-y51a-subset.json').write_text(json.dumps({'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'min_sdk':22,'upstream':'termux/termux-api v0.47','subset':['TextToSpeech','MediaPlayer','MicRecorder'],'matches_device_termux_signer':True,'official_release':False},indent=2))
  print(target)
if __name__=='__main__':main()
