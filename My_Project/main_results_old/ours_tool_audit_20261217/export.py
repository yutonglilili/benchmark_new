import json,collections as C
m,ev,l=json.load(open('data.json'))
score={(t,p,k):n for t,p,k,n in l}
D=C.defaultdict(list)
for v,t,p,pid,seed,ok,status,parent in ev:
 if v in m:D[v,p].append((t,seed,ok,status,parent))
def wins(v,p):
 return {(t,i) for t,i,ok,st,_ in D[v,p] if ok and st=='returned'}
def anycall(v,p):return {(t,i) for t,i,*_ in D[v,p]}
def gain(t):return score.get((t,'val','evo'),0)-score[t,'val','fix']

import csv
special={'2db878a6':'搬运保持判断','98b5ed22':'夹爪重抓判断','2d4d1c75':'把手定位与指垫对齐','20f230e1':'搬运放行判断','3421f41c':'门板推进验证','2dde4087':'底盘站位预测','d09f7e99':'未传入动作选择','657fc6c7':'动作字段为空','642e8f19':'恢复返回均为假','6d36f17b':'有拦截，未见拦截后成功'}
pairs=list(csv.DictReader(open('pairs.csv')))
with open('tools.csv','w',encoding='utf-8-sig') as file:
 w=csv.writer(file)
 w.writerow(['版本','来源任务','类别','检查项','准备检查通过','开发输出通过','开发输出失败','开发输出未知','开发调用次数','验证调用次数','原留出调用次数','复测调用次数','验证成功回合中返回','原留出成功回合中返回','复测成功回合中返回','跨任务调用','单开关开发集成功次数差','抽查备注','原始用途'])
 for v,a in sorted(m.items(),key=lambda k:(k[1]['origin'],k[0])):
  seq=['dev','val','held','retest']
  w.writerow([v,*[a[k] for k in ['origin','kind','goal','ready','dev_pass','dev_fail','dev_unknown']],*[len(D[v,p]) for p in seq],*[len(wins(v,p)) for p in seq[1:]],sum(t!=a['origin'] for p in seq for t,*_ in D[v,p]),' / '.join(f"{int(x['on'])-int(x['off']):+d}" for x in pairs if x['version']==v),special.get(v[:8],''),a['objective']])
with open('calls.csv','w') as f:
 w=csv.writer(f);w.writerow(['version','task','phase','program','seed','task_success','status','parent_call'])
 w.writerows(e for e in ev if e[0] in m)
