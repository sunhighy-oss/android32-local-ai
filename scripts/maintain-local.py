#!/usr/bin/env python3
"""Offline restore; previews by default, never operates while the backend is running."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from assistant.maintenance import Maintenance,runtime_lock


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True,type=Path)
    p.add_argument('--restore',help='设置页列出的备份编号')
    p.add_argument('--apply',action='store_true',help='确认覆盖备份包含的配置、曲库索引和文档库；先自动备份当前状态')
    p.add_argument('--recover',action='store_true',help='回滚中断的恢复操作')
    args=p.parse_args()
    if bool(args.restore)==args.recover:p.error('须选择 --restore 或 --recover')
    config=args.config.expanduser().resolve()
    with runtime_lock(config):
        m=Maintenance({'config_file':str(config),'data_dir':str(config.parent/'data')})
        if args.recover:m.recover();result={'recovered':True}
        else:result=m.restore(args.restore,args.apply)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as e:raise SystemExit('维护未完成：'+str(e))
