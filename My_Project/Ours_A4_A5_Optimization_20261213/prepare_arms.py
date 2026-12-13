"""Freeze isolated source arms; leave the working tree and historical runs intact."""
import hashlib,json,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];REPO=ROOT.parent
ARCH=Path(__file__).resolve().parent
DEST=Path('/data-training/lyt/ours_a45_worktrees_20261213')
run=lambda args,**kw:subprocess.check_output(args,text=True,**kw).strip()
tracked=run(['git','ls-files','-z'],cwd=ROOT).split('\0')
manifest=json.loads((ARCH/'baseline_source_manifest.json').read_text())
arms={}
for arm in ('baseline','scripted'):
 tree=DEST/arm; project=tree/'My_Project'
 if not tree.exists():
  subprocess.run(['git','worktree','add','--detach',str(tree),'HEAD'],cwd=REPO,check=True,stdout=subprocess.DEVNULL)
 for relative in tracked:
  file=ROOT/relative
  if file.is_file() and relative.startswith(('policies/ours/','robolab/','scripts/ours/')):
   target=project/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,target)
 for folder in ('policies/ours/tool_pool','scripts/ours'):
  for file in (ROOT/folder).rglob('*'):
   if file.is_file() and file.suffix in ('.py','.json','.md') and '__pycache__' not in file.parts:
    target=project/file.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,target)
 if arm=='baseline':
  for row in manifest['files']:
   file=ARCH/'baseline_source'/row['file']
   assert hashlib.sha256(file.read_bytes()).hexdigest()==row['sha256']
   shutil.copy2(file,project/row['file'])
  # Shared experiment checker recognizes all roles; no production baseline edit.
  shutil.copy2(ROOT/'scripts/ours/experiments/stagewise_replay.py',project/'scripts/ours/experiments/stagewise_replay.py')
 assets=project/'assets'
 if not assets.exists():assets.symlink_to(ROOT/'assets',target_is_directory=True)
 subprocess.run(['git','add','My_Project/policies/ours','My_Project/robolab','My_Project/scripts/ours'],cwd=tree,check=True)
 if run(['git','diff','--cached','--name-only'],cwd=tree):
  subprocess.run(['git','-c','user.name=Codex','-c','user.email=codex@local','commit','-m','Freeze A4 A5 '+arm+' experiment arm'],cwd=tree,check=True,stdout=subprocess.DEVNULL)
 arms[arm]=dict(project_root=str(project),commit=run(['git','rev-parse','HEAD'],cwd=tree),stage_workflow='files' if arm=='baseline' else 'scripted_v1',model_overrides={})
(ARCH/'arms.json').write_text(json.dumps(arms,indent=2))
print(json.dumps(arms,indent=2))
