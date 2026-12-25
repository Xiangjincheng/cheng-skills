#!/usr/bin/python3
"""Register one deliberate manifest, then verify the same run through the local hub."""
from pathlib import Path
import argparse, json, os, subprocess, sys, urllib.request
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args=parser.parse_args()
    root=Path.home()/'ExperimentHub'
    data=json.loads(args.manifest.read_text())
    if not isinstance(data.get('include'), list) or not data['include']:
        sys.exit('请在 include 中明确列出要展示的文件或目录')
    if not data.get('entry'):
        sys.exit('请填入 entry')
    if 'HUB_STATE' not in os.environ:
        subprocess.run([root/'start.sh','--no-open'],check=True,stdout=subprocess.DEVNULL,timeout=20)
    port=int(os.getenv('HUB_PORT','8126'))
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{port}/api/health',timeout=4) as resp:
        if json.load(resp).get('app')!='experiment-hub':sys.exit('该端口并非实验中心')
    subprocess.run([root/'hub.py','register',args.manifest],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([root/'hub.py','verify',data['id']],check=True)
if __name__=='__main__':
    try: main()
    except (KeyError,OSError,ValueError,subprocess.SubprocessError) as exc:sys.exit(str(exc))
