#!/usr/bin/env python3
"""Create a source-only release archive with a per-file digest manifest."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parents[1]
SKIP={'.git','.android-tools','.gradle','__pycache__','dist','build','data','device-results','vendor','.DS_Store'}
FORBIDDEN={'.apk','.jks','.keystore','.pem','.key','.so','.aar','.gguf','.onnx','.mp3','.m4a','.jpg','.png','.dat'}
def main():
    target=ROOT/'dist/android32-local-ai-v0.1.0-source.zip';target.parent.mkdir(exist_ok=True)
    entries=[]
    for path in sorted(ROOT.rglob('*')):
        rel=path.relative_to(ROOT)
        if path.is_symlink() or not path.is_file() or any(part in SKIP for part in rel.parts):continue
        if path.suffix in FORBIDDEN or path.name.startswith('.env'):raise ValueError('Unexpected artifact in source: '+str(rel))
        if path.suffix=='.wav' and path.name not in {'record-start.wav','record-stop.wav'}:raise ValueError('Unexpected audio: '+str(rel))
        entries.append((path,rel))
    manifest={str(rel):hashlib.sha256(path.read_bytes()).hexdigest() for path,rel in entries}
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for path,rel in entries:archive.write(path,'android32-local-ai/'+str(rel))
        archive.writestr('android32-local-ai/RELEASE_MANIFEST.json',json.dumps(manifest,indent=2)+'\n')
    with zipfile.ZipFile(target) as archive:
        if archive.testzip():raise ValueError('Archive CRC error')
        for rel,sha in manifest.items():
            if hashlib.sha256(archive.read('android32-local-ai/'+rel)).hexdigest()!=sha:raise ValueError('Archive digest error')
    sha=hashlib.sha256(target.read_bytes()).hexdigest();target.with_suffix('.zip.sha256').write_text(sha+'  '+target.name+'\n')
    print(json.dumps({'archive':str(target),'files':len(entries),'sha256':sha,'crc_and_manifest_verified':True},ensure_ascii=False))
if __name__=='__main__':main()
