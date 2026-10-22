#!/usr/bin/env python3
"""Launch a frozen verification stage after an identified predecessor exits."""
import argparse
import json
from pathlib import Path
import subprocess
import time

import psutil

ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after-launch', type=Path, required=True)
    parser.add_argument('--launch', type=Path, required=True)
    args=parser.parse_args()
    while True:
        previous=json.loads(args.after_launch.read_text())
        pid=previous.get('pid')
        if pid is not None:
            try:
                process=psutil.Process(pid)
                if process.status()==psutil.STATUS_ZOMBIE:
                    break
                if not any('run_manual_single_skill_suite.py' in item for item in process.cmdline()):
                    break
            except psutil.NoSuchProcess:
                break
        time.sleep(5)
    time.sleep(2)
    info=json.loads(args.launch.read_text())
    with Path(info['log']).open('w') as stream:
        process=subprocess.Popen(info['command'], cwd=ROOT, stdout=stream,
                                 stderr=subprocess.STDOUT, start_new_session=True)
    info['pid']=process.pid
    args.launch.write_text(json.dumps(info,indent=2)+'\n')
    Path('/tmp/manual_solvability_latest.json').write_text(json.dumps(info,indent=2)+'\n')
    print(json.dumps(dict(pid=process.pid,root=info['root'])),flush=True)


if __name__=='__main__':
    main()
