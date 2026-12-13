"""Final self-contained size/hash inventory; no model or external writes."""
from pathlib import Path
import hashlib,json
R=Path(__file__).resolve().parent
# Audit children first, then include their completed audit bytes in the root audit.
roots=[R/f'{folder}/r{n}' for folder in ['final_A3_verification','final_A3_read_guide_verification'] for n in (1,2)] + [R]
for root in roots:
 if not root.exists():continue
 files=[]
 for p in sorted(root.rglob('*')):
  if p.is_symlink():raise ValueError('symlink in archive: '+str(p))
  if not p.is_file() or p==root/'file_audit.json':continue
  size=p.stat().st_size
  if size>=100_000_000:raise ValueError('file at least 100 MB: '+str(p))
  files.append(dict(path=str(p.relative_to(root)),bytes=size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
 summary=dict(strict_max_bytes=100_000_000,file_count=len(files),largest_file=max(files,key=lambda f:f['bytes']) if files else None,total_bytes=sum(f['bytes'] for f in files),files=files,note='Completed snapshot; excludes only this audit file. Includes child audits. No model/private reasoning transcripts.')
 (root/'file_audit.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
 assert (root/'file_audit.json').stat().st_size<100_000_000
 if root==R:print({k:v for k,v in summary.items() if k!='files'})
