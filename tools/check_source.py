#!/usr/bin/env python3
"""Offline syntax, linkage-input and public-source checks; does not contact devices."""
import ast,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SKIP={'.git','.android-tools','dist','build','__pycache__','device-results'}
def main():
    count=0;errors=[]
    for path in ROOT.rglob('*'):
        if not path.is_file() or path.is_symlink() or any(x in SKIP for x in path.relative_to(ROOT).parts):continue
        rel=str(path.relative_to(ROOT))
        if path.suffix=='.py':
            try:ast.parse(path.read_text(),filename=rel);count+=1
            except SyntaxError as e:errors.append(rel+': '+str(e))
        if path.suffix in ['.jks','.keystore','.apk','.gguf','.m4a','.mp3','.so','.aar']:errors.append('Unexpected private or binary artifact: '+rel)
        try:text=path.read_text()
        except (UnicodeError,OSError):continue
        # Match actual identifiers, not illustrative YOUR_DEVICE_SERIAL strings.
        if re.search(r'/(?:Users/sa'+'gawalt|Volumes/data/Projects/qwen-dialogs)|SQRNW17A25000'+'602',text):errors.append('Private source string: '+rel)
    for required in ['LICENSE','LICENSES/GPL-3.0.txt','NOTICE','EPISODE_LINKS.json','android/app/src/main/AndroidManifest.xml','compat/vivo-y51a/vision-lite/categories.tsv']:
        if not (ROOT/required).is_file():errors.append('Missing: '+required)
    result={'python_files_checked':count,'errors':errors,'passed':not errors,'device_contacted':False,'apk_rebuild_performed':False}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 1 if errors else 0
if __name__=='__main__':sys.exit(main())
