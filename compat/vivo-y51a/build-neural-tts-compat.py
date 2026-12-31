#!/usr/bin/env python3
"""Package the API22-tested local compatibility changes, with a local debug signature."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,subprocess,tempfile,zipfile

ROOT=Path(__file__).resolve().parents[2];HERE=Path(__file__).resolve().parent
SOURCE_SHA='8acb38e18ef0df2d14335761651a60eb12fc54492ae838d511f6d3445d7e8d28'


def main():
 p=argparse.ArgumentParser();p.add_argument('--source',type=Path,default=ROOT/'.android-tools/y51a-neural-tts/upstream-1.12.14.apk');p.add_argument('--legacy-library',type=Path,default=ROOT/'.android-tools/y51a-neural-tts/liby51a_tts_compat.so');args=p.parse_args()
 if hashlib.sha256(args.source.read_bytes()).hexdigest()!=SOURCE_SHA:raise ValueError('Unexpected upstream APK')
 spec=importlib.util.spec_from_file_location('elf_compat',HERE/'elf_sysv_compat.py');patcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(patcher)
 jdk=ROOT/'.android-tools/jdk/Contents/Home';bt=ROOT/'.android-tools/sdk/build-tools/35.0.0';key=Path.home()/'.android/debug.keystore'
 env=dict(os.environ,JAVA_HOME=str(jdk));env['PATH']=str(jdk/'bin')+os.pathsep+env.get('PATH','')
 def run(a):
  r=subprocess.run(list(map(str,a)),env=env,capture_output=True,text=True)
  if r.returncode:raise RuntimeError(r.stdout+r.stderr)
  return r.stdout
 out=ROOT/'dist/vivo-y51a';out.mkdir(parents=True,exist_ok=True);target=out/'neural-tts-y51a-compat.apk';patches={}
 with tempfile.TemporaryDirectory(prefix='y51a-neural-tts-') as tmp:
  w=Path(tmp)
  with zipfile.ZipFile(args.source) as src,zipfile.ZipFile(w/'unsigned.apk','w') as dst:
   for name in src.namelist():
    if name.startswith('META-INF/') and (name.upper().endswith(('.RSA','.DSA','.EC','.SF')) or name.upper()=='META-INF/MANIFEST.MF'):continue
    data=src.read(name)
    if name.startswith('lib/armeabi-v7a/') and name.endswith('.so'):
     data,report=patcher.patch(data,needed='liby51a_tts_compat.so' if name.endswith('/libonnxruntime.so') else None)
     patches[name]=report
    dst.writestr(src.getinfo(name),data)
   dst.writestr('lib/armeabi-v7a/liby51a_tts_compat.so',args.legacy_library.read_bytes())
  run([bt/'zipalign','-f','-p','4',w/'unsigned.apk',w/'aligned.apk'])
  run([bt/'apksigner','sign','--ks',key,'--ks-key-alias','androiddebugkey','--ks-pass','pass:android','--key-pass','pass:android','--out',target,w/'aligned.apk'])
  certificate=run([bt/'apksigner','verify','--verbose','--print-certs',target])
  run([bt/'zipalign','-c','-p','4',target])
  with zipfile.ZipFile(target) as z,zipfile.ZipFile(args.source) as src:
   for name in src.namelist():
    if name.startswith('assets/') and src.read(name)!=z.read(name):raise ValueError('Unexpected voice-model asset change')
 report={'kind':'local_API22_compatibility_build','official_unmodified_release':False,'upstream_version':'1.12.14',
         'package':'com.k2fsa.sherpa.onnx.tts.engine','source_sha256':SOURCE_SHA,
         'apk_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
         'patches':patches,'legacy_libc_source':'compat/vivo-y51a/tts_legacy_libc.c',
         'voice_assets_unchanged':True,'signer':next((line.split(': ',1)[1] for line in certificate.splitlines() if line.startswith('Signer #1 certificate SHA-256 digest:')),''),
         'requires_removing_failed_official_trial_for_signature_change':True,'user_data_in_failed_trial':'No user documents or recordings stored by this task; voice assets retained in source APK',
         'native_phone_synthesis_test':'passed; tested on API22 before packaging','engine_service_acceptance':'pending'}
 target.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 print(target);print('Locally signed compatibility build; engine-service acceptance remains pending.')


if __name__=='__main__':main()
