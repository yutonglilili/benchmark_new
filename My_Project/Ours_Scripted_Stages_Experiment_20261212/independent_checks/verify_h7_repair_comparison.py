"""Replay the actual H7 repair with its saved comparator; retain old boundary failure."""
from pathlib import Path
import ast,copy,difflib,hashlib,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
from policies.ours.tool_pool.scripted_stage import compile_expected_critic
ROOT=Path(__file__).resolve().parent
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H7/task12_o02_p01/repeat_1/chain')
old=json.loads(Path(json.loads((base/'result_A2.json').read_text())['details']['state_file']).read_text())
stage=Path(old['source_submission']).parent;attempts=[]
for p in sorted((stage/'scripted/attempts').glob('*/model_payload.json'),key=lambda p:p.stat().st_mtime):
 d=json.loads(p.read_text())
 if d['phase']=='critic':attempts.append((p.parent,d['payload']))
first=attempts[0][1];last=attempts[-1][1]
out=ROOT/'self_test_analysis/H7_r1';out.mkdir(parents=True,exist_ok=True)
for name in ['self_test_cases']:
 a=json.dumps(first[name],indent=2,sort_keys=True).splitlines(True);z=json.dumps(last[name],indent=2,sort_keys=True).splitlines(True)
 (out/(name+'.diff')).write_text(''.join(difflib.unified_diff(a,z,fromfile='first_attempt',tofile='accepted_attempt')))
saved=old['critic']['parameters']['host_comparison'];fields=None
for node in ast.parse(old['critic_code']).body:
 if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='NUM_FIELDS' for t in node.targets):fields=ast.literal_eval(node.value)
diff=[]
for path,atol,rtol in fields:
 declared=saved['tolerances'].get('/'+path,saved['default_tolerance'])
 if declared!=dict(atol=atol,rtol=rtol):diff.append(dict(path=path,declared=declared,custom=dict(atol=atol,rtol=rtol)))
rows=json.loads((ROOT/'H7_r1_probes.json').read_text());edge=[]
for label,delta,good in [('outside',1.00002e-6,False),('inside',.99998e-6,True)]:
 r=copy.deepcopy(rows[0]);r['name']='saved_absolute_tolerance_'+label;r['output']['commanded_displacement_m']=.05+delta;r['useful']=good
 r['effects']={k:'pass' if good else 'fail' for k in r['effects']};r['basis']='Saved Host comparison declares absolute error <=1e-6 and rtol=0; test immediately inside/outside that explicit threshold.';edge.append(r)
examine(old,edge,out/'original_comparison_boundary.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H7_r1_old_boundary')
new=copy.deepcopy(old);payload=dict(target=new['target'],critic=new['critic'],expected_code=first['expected_code'],comparison=copy.deepcopy(saved))
new['critic_code']=compile_expected_critic(payload);new['epoch_id']='manual-host-recipe-replay:'+hashlib.sha256(new['critic_code'].encode()).hexdigest()
target=ROOT/'repairs/H7_r1_comparison';target.mkdir(parents=True,exist_ok=True)
(target/'critic.py').write_text(new['critic_code']);(target/'probes.json').write_text(json.dumps(rows+edge,indent=2)+'\n')
r=examine(new,rows+edge,target/'independent_check.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H7_r1_host_replay')
record=dict(original_epoch=old['epoch_id'],original_modified=False,kind='actual original expected_code replay with unchanged saved comparison, NOT a new accepted epoch or model result',comparison_unchanged=new['critic']['parameters']['host_comparison']==saved,custom_tolerance_differences=diff,checks=dict(passed=sum(x['passed'] for x in r['rows']),count=len(r['rows'])),production_fix='expected_code repairs may omit comparison to reuse saved settings; custom critic_code cannot silently retain host_comparison',model_retested_after_this_host_fix=False)
(target/'provenance.json').write_text(json.dumps(record,indent=2)+'\n');(out/'comparison_audit.json').write_text(json.dumps(record,indent=2)+'\n')
(out/'README.md').write_text('''# H7 r1自测与返修

首份自测第4例同时没有结束TCP读数、命令位移为零，却把ratio原因标为zero_commanded_displacement；代码的公开优先级先检查achieved_displacement_unavailable，所以自测拦截。模型随后给该例补了真实声明的合成终点（与起点相同），使其测试“测得零行程及零分母”；这属于新例子的修正，原失败完整保留。

第二次修复重发comparison时省掉多项rtol=0覆盖，Host正确拒绝与已保存设置不同。第三次模型退回custom critic，复制了完整字段列表，但对绝对误差字段追加rtol=1e-9，留下与保存的host_comparison不一致的细小变化。37个一般科学探针通过，但补充的严格容差边界暴露该差异；不把它藏进总体通过数。

生产修复无需新增模型阶段：expected_code返修可省略comparison，由脚本复用原值；带host_comparison的custom critic_code现在明确拒绝。已有custom科学接口仍可在未冻结的完整设计中显式使用。22项CPU回归通过；本脚本用实际首份expected_code与原比较参数重编译，并执行37个原独立探针及2个容差边界。该回放不是新的自主模型结果，也不替换H7接受epoch。
''')
print(record['checks'],flush=True)
