#!/usr/bin/env python3
"""Build this dependency-free Java app with cached SDK tools, without a Gradle daemon.

Debug preview only: no downloads, no installation, no Gradle lint. The ordinary
Gradle build remains the release path. Fail rather than invent a signing key.
"""
import argparse,hashlib,json,os,re,subprocess,tempfile,zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parent.parent
ANDROID='http://schemas.android.com/apk/res/android'

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def run(argv,env):
    result=subprocess.run([str(x) for x in argv],env=env,capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr[-5000:] or result.stdout[-5000:])
    return result.stdout

def certificates(apksigner,apk,env):
    text=run([apksigner,'verify','--verbose','--print-certs',apk],env)
    values=re.findall(r'Signer #\d+ certificate SHA-256 digest: ([0-9a-f]+)',text)
    if not values:raise ValueError('无法读取APK签名证书')
    return sorted(values)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'dist/phone-assistant-asr-preview.apk')
    args=parser.parse_args();output=args.output.resolve();output.parent.mkdir(parents=True,exist_ok=True)
    gradle=(ROOT/'android/app/build.gradle').read_text()
    if re.search(r'\b(dependencies|productFlavors|buildConfigField)\s*[{(]',gradle):
        raise ValueError('离线构建器不支持额外依赖、flavor或生成字段；请使用Gradle')
    src=ROOT/'android/app/src/main'
    if list(src.rglob('*.kt')) or (src/'jniLibs').exists():raise ValueError('Kotlin/JNI项目请使用Gradle')
    def value(pattern):
        found=re.search(pattern,gradle)
        if not found:raise ValueError('无法从build.gradle读取配置：'+pattern)
        return found.group(1)
    package=value(r"applicationId\s+'([^']+)'");namespace=value(r"namespace\s+'([^']+)'")
    if package!=namespace:raise ValueError('离线预览构建要求namespace与applicationId一致')
    minimum=value(r'minSdk\s+(\d+)');target=value(r'targetSdk\s+(\d+)');compile_sdk=value(r'compileSdk\s+(\d+)')
    version_code=value(r'versionCode\s+(\d+)');version_name=value(r"versionName\s+'([^']+)'")
    sdk=ROOT/'.android-tools/sdk';build=sdk/'build-tools/35.0.0';jar=sdk/f'platforms/android-{compile_sdk}/android.jar'
    jdk=ROOT/'.android-tools/jdk/Contents/Home';key=Path.home()/'.android/debug.keystore';reference=ROOT/'dist/phone-assistant-debug.apk'
    required=[jdk/'bin/javac',jdk/'bin/java',jar,build/'aapt2',build/'lib/d8.jar',build/'core-lambda-stubs.jar',build/'zipalign',build/'apksigner',key]
    if any(not p.is_file() for p in required):raise ValueError('缺少缓存工具、已有APK或原debug签名密钥；先完成普通Gradle构建')
    env=dict(os.environ);env['JAVA_HOME']=str(jdk);env['PATH']=str(jdk/'bin')+os.pathsep+env.get('PATH','')
    baseline_certs=certificates(build/'apksigner',reference,env) if reference.is_file() else None
    sources=sorted(src.rglob('*'));binding=[p for p in sources if p.is_file()]+[ROOT/'android/app/build.gradle']
    binding += sorted((ROOT/'assistant').glob('*.py'))
    binding += [p for p in (ROOT/'assets/audio').glob('record-*.wav')]
    hashes={str(p.relative_to(ROOT)):digest(p) for p in binding}
    with tempfile.TemporaryDirectory(prefix='phone-asr-apk-') as temp:
        work=Path(temp);generated=work/'generated';classes=work/'classes';dex=work/'dex'
        for directory in [generated,classes,dex]:directory.mkdir()
        ET.register_namespace('android',ANDROID)
        tree=ET.parse(src/'AndroidManifest.xml');manifest=tree.getroot();manifest.set('package',package)
        app=manifest.find('application');app.set('{'+ANDROID+'}debuggable','true')
        merged=work/'AndroidManifest.xml';tree.write(merged,encoding='utf-8',xml_declaration=True)
        compiled=work/'resources.zip';base=work/'resources.apk'
        run([build/'aapt2','compile','--dir',src/'res','-o',compiled],env)
        link=[build/'aapt2','link','-o',base,'--manifest',merged,'--java',generated,'-I',jar,'--min-sdk-version',minimum,'--target-sdk-version',target,'--version-code',version_code,'--version-name',version_name,'-0','wav',compiled]
        if (src/'assets').is_dir():link+=['-A',src/'assets']
        run(link,env)
        java=sorted((src/'java').rglob('*.java'))+sorted(generated.rglob('*.java'))
        run([jdk/'bin/javac','-source','8','-target','8','-bootclasspath',str(build/'core-lambda-stubs.jar')+os.pathsep+str(jar),'-d',classes,*java],env)
        classjar=work/'classes.jar'
        with zipfile.ZipFile(classjar,'w') as z:
            for f in classes.rglob('*.class'):z.write(f,str(f.relative_to(classes)))
        run([jdk/'bin/java','-cp',build/'lib/d8.jar','com.android.tools.r8.D8','--min-api',minimum,'--lib',jar,'--output',dex,classjar],env)
        unsigned=work/'unsigned.apk'
        with zipfile.ZipFile(base) as existing,zipfile.ZipFile(unsigned,'w') as z:
            for name in existing.namelist():z.writestr(existing.getinfo(name),existing.read(name))
            for f in dex.glob('*.dex'):z.write(f,f.name)
        aligned=work/'aligned.apk';signed=work/'signed.apk'
        run([build/'zipalign','-f','-p','4',unsigned,aligned],env)
        run([build/'apksigner','sign','--ks',key,'--ks-key-alias','androiddebugkey','--ks-pass','pass:android','--key-pass','pass:android','--out',signed,aligned],env)
        certs=certificates(build/'apksigner',signed,env)
        if baseline_certs is not None and certs!=baseline_certs:raise ValueError('新APK签名与原APK不同，拒绝输出可升级预览包')
        run([build/'zipalign','-c','-p','4',signed],env)
        with zipfile.ZipFile(signed) as z:
            if z.testzip():raise ValueError('APK ZIP数据损坏')
            for name in ('record-start.wav','record-stop.wav'):
                asset='assets/audio/'+name
                if z.getinfo(asset).compress_type!=zipfile.ZIP_STORED:raise ValueError('提示音须以未压缩资产保存：'+asset)
                if z.read(asset)!=(ROOT/'assets/audio'/name).read_bytes():raise ValueError('提示音与已验收素材不同：'+asset)
            payload=b''.join(z.read(n) for n in z.namelist() if n.endswith('.dex'))
            if b'api/system-asr/begin' not in payload:raise ValueError('APK缺少新系统识别代码')
        for path,expected in hashes.items():
            if digest(ROOT/path)!=expected:raise ValueError('构建期间源文件变化，请重新构建：'+path)
        output.write_bytes(signed.read_bytes())
    report={'kind':'offline_debug_preview','apk':output.name,'apk_sha256':digest(output),'application_id':package,'version_code':int(version_code),'version_name':version_name,'min_sdk':int(minimum),'target_sdk':int(target),'signer_sha256':certs,'matches_previous_debug_signer':bool(baseline_certs and certs==baseline_certs),'zip_alignment_verified':True,'new_system_asr_code_verified':True,'gradle_lint_run':False,'phone_installed':False,'source_sha256':hashes}
    output.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    output.with_suffix('.apk.sha256').write_text(report['apk_sha256']+'  '+output.name+'\n')
    print('离线预览APK：'+str(output));print('开发预览构建完成；已有参考APK时校验升级签名。Gradle lint及新设备验收未执行。')
if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,OSError) as error:raise SystemExit(str(error))
