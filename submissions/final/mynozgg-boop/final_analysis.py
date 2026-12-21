from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
root=Path(__file__).resolve().parent / 'results/final_analysis'
d=pd.read_csv(root/'all_runs.csv'); q=pd.read_csv(root/'all_requests.csv'); s=pd.read_csv(root/'decode_samples.csv'); m=pd.read_csv(root/'output_mismatches.csv')
assert len(d)==44 and len(q)==4224 and d.deadline_pass.all()
metrics=['output_tok_per_s','wall_s','ttft_ms_p95','ttft_ms_p99','itl_ms_p99','http_e2e_ms_p95']
rows=[]; pairs=[]
for (stage,profile,config),g in d.groupby(['stage','profile','config']):
 for metric in metrics:
  x=g[metric]; h=4.303*x.std()/np.sqrt(len(x)) if len(x)==3 else np.nan
  rows.append(dict(stage=stage,profile=profile,config=config,metric=metric,n=len(x),mean=x.mean(),sd=x.std(),ci_half=h,relative_half_pct=100*h/abs(x.mean())))
for (stage,profile),g in d[d.stage!='m3'].groupby(['stage','profile']):
 for metric in metrics:
  a=g.pivot(index=['run_id','seed'],columns='config',values=metric); x=a.mine_cap28-a.baseline; h=4.303*x.std()/np.sqrt(len(x)); pairs.append(dict(stage=stage,profile=profile,metric=metric,n=len(x),mean=x.mean(),ci_low=x.mean()-h,ci_high=x.mean()+h))
pd.DataFrame(rows).to_csv(root/'statistics.csv',index=False); pd.DataFrame(pairs).to_csv(root/'paired_statistics.csv',index=False)
plt.rcParams.update({'figure.dpi':140,'axes.spines.top':False,'axes.spines.right':False})
def save(name):
 plt.tight_layout(); plt.savefig(root/(name+'.png')); plt.close()
def bars(stage,metric,name,ylabel):
 a=d[d.stage==stage].groupby(['config','profile'])[metric].mean().unstack(); a=a.reindex([x for x in ['baseline','cap16','mine_cap28','cap32'] if x in a.index]); a.plot.bar(rot=0,figsize=(8,4)); plt.ylabel(ylabel); plt.title(stage+' | '+metric);
 if metric=='wall_s': plt.axhline(17,ls='--',label='Deadline 17 s'); plt.legend()
 save(name)
for metric,name,label in [('output_tok_per_s','m3_throughput','tokens/s'),('wall_s','m3_wall','seconds'),('ttft_ms_p95','m3_ttft','ms'),('http_e2e_ms_p95','m3_e2e','ms')]: bars('m3',metric,name,label)
for metric,name,label in [('ttft_ms_p99','repeat_ttft99','ms'),('itl_ms_p99','repeat_itl99','ms')]: bars('repeat',metric,name,label)
a=d[(d.stage=='m3')&(d.profile=='standard')].set_index('config').loc[['baseline','cap16','mine_cap28','cap32']]; x=np.arange(4); plt.figure(figsize=(8,4)); plt.plot(x,[10,6.5,4.71,3.93],'o-',label='M1'); plt.plot(x,np.array([10,6.5,4.71,3.93])*1.19,'o-',label='M2 correction'); plt.plot(x,a.wall_s,'o-',label='M3'); plt.xticks(x,a.index); plt.ylabel('seconds'); plt.legend(); save('prediction')
for stage in ['m4','repeat']:
 a=d[d.stage==stage].copy(); a['trial']=a.seed if stage=='m4' else a.run_id.str.split('/').str[-1]; fig,ax=plt.subplots(figsize=(8,4));
 for (profile,config),g in a.groupby(['profile','config']): ax.plot(g.trial,g.output_tok_per_s,'o-',label=profile+' '+config)
 ax.set_xlabel('Seed' if stage=='m4' else 'Repeat'); ax.set_ylabel('tokens/s'); ax.legend(fontsize=8); save(stage+'_trials')
a=pd.DataFrame(rows); a=a[(a.stage=='repeat')&(a.metric=='output_tok_per_s')]; a.pivot(index='config',columns='profile',values='relative_half_pct').plot.bar(rot=0,figsize=(7,4)); plt.ylabel('CI half-width / mean (%)'); save('repeat_ci')
a=pd.DataFrame(pairs); a=a[a.metric=='output_tok_per_s']; plt.figure(figsize=(8,4)); y=np.arange(len(a)); plt.errorbar(a['mean'],y,xerr=[a['mean']-a.ci_low,a.ci_high-a['mean']],fmt='o'); plt.yticks(y,a.stage+' / '+a.profile); plt.axvline(0,ls='--'); plt.xlabel('Candidate - baseline (tokens/s)'); save('paired_ci')
a=q[(q.stage=='repeat')&(q.profile=='stress')&(q.config=='baseline')]; plt.figure(figsize=(8,4));
for k,g in a.groupby('run_id'): plt.step(sorted(g.finish_s),np.arange(1,len(g)+1),label=k.split('/')[-1]);
plt.xlabel('seconds'); plt.ylabel('completed requests'); plt.legend(); save('stress_completion')
a=s[(s.stage=='repeat')&(s.profile=='stress')&(s.config=='baseline')]; plt.figure(figsize=(8,4));
for k,g in a.groupby('run_id'): plt.plot(g['sample'],g.running,label=k.split('/')[-1]);
plt.xlabel('Decode log sample (not time)'); plt.ylabel('running requests'); plt.legend(); save('stress_running')
a=d[(d.config=='mine_cap28')&(d.stage!='m3')]; a.groupby(['stage','profile']).output_match_percent.mean().unstack().plot.bar(rot=0,figsize=(8,4)); plt.ylim(0,100); plt.ylabel('exact output match (%)'); save('output_match')
a=d[d.stage.isin(['m4','reproduction'])].groupby(['config','profile','stage']).output_tok_per_s.mean().unstack(); a.plot.bar(rot=15,figsize=(8,4)); plt.ylabel('tokens/s'); save('reproduction')
