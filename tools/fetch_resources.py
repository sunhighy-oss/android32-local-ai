#!/usr/bin/env python3
"""Download an explicitly selected resource group and verify pinned SHA-256."""
import argparse,hashlib,json,os,tempfile
from pathlib import Path
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parents[1]
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def fetch(item,destination):
    destination.mkdir(parents=True,exist_ok=True);target=destination/item['filename']
    if target.exists():
        if digest(target)!=item['sha256']:raise ValueError('Existing resource mismatch; retained: '+target.name)
        return target
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=destination,prefix=target.name+'.',suffix='.part',delete=False) as out:
            temporary=Path(out.name);size=0
            with urlopen(Request(item['url'],headers={'User-Agent':'android32-local-ai/0.1'}),timeout=90) as response:
                for block in iter(lambda:response.read(1024*1024),b''):
                    size+=len(block)
                    if size>item.get('max_bytes',1024*1024*1024):raise ValueError('Resource size exceeds limit')
                    out.write(block)
        if digest(temporary)!=item['sha256']:raise ValueError('Downloaded resource checksum mismatch: '+target.name)
        if target.exists():raise FileExistsError('Resource appeared during download; no overwrite')
        os.link(str(temporary),str(target));return target
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--group',choices=['vision','llm','vosk'],required=True);p.add_argument('--output',type=Path);a=p.parse_args()
    destination=a.output or ROOT/'.android-tools'/('y51a-vision-lite' if a.group=='vision' else 'android32-'+a.group)
    items=json.loads((ROOT/'resources.json').read_text())['resources']
    for item in items:
        if item['group']==a.group:print('Verified: '+str(fetch(item,destination)),flush=True)
if __name__=='__main__':main()
