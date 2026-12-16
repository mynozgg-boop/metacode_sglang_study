"""Generate presentation figures from preserved M1/M2 artifacts. CPU only."""
import json
import re
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'results/presentation'
BASE = ROOT / 'results/m2/baseline_batch_20261215T103942Z/raw'
TRACE = ROOT / 'results/trace'
BLUE, ORANGE, GREEN = '#3976a8', '#d99035', '#38876b'
plt.rcParams.update({'figure.dpi': 140, 'font.size': 11, 'axes.spines.top': False, 'axes.spines.right': False})

def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / (name + '.png'), dpi=180, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    print(name + '.png')

def bars(name, title, labels, values, ylabel, colors=None, xlabel=None):
    fig, ax = plt.subplots(figsize=(7, 4))
    b = ax.bar(labels, values, color=colors or BLUE)
    ax.set_xlabel(xlabel or "")
    ax.bar_label(b, fmt='%.2f', padding=3)
    ax.set(title=title, ylabel=ylabel, ylim=(0,max(values)*1.22))
    save(fig,name)

def main():
    m = sorted([json.loads(s) for s in (ROOT/'results/prestudy/s05_onebatch.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()], key=lambda x:x['batch_size'])
    assert [x['batch_size'] for x in m] == [8,16,28,32]
    d = {p:json.loads((BASE/f'baseline_{p}_s11.json').read_text(encoding='utf-8')) for p in ('standard','stress')}
    for p,x in d.items():
        assert len(x['requests']) == 96 and not x['errors']
    OUT.mkdir(parents=True,exist_ok=True)
    labels = [str(x['batch_size']) for x in m]
    for key,scale,title,unit,name in [('prefill_latency',1000,'M1: Prefill latency','ms','m1_prefill'),('median_decode_latency',1000,'M1: Median decode step','ms','m1_decode_step'),('median_decode_throughput',1,'M1: Decode throughput','tokens/s','m1_decode_throughput')]:
        bars(name,title,labels,[x[key]*scale for x in m],unit,xlabel="Batch size")
    fig,axs=plt.subplots(2,1,figsize=(10,4))
    for ax,(p,x) in zip(axs,d.items()):
        r=sorted(x['requests'],key=lambda q:q['idx'])
        for i,q in enumerate(r):
            ax.add_patch(Rectangle((i%24,i//24),.8,.8,color=ORANGE if q['completion_tokens']>128 else BLUE))
        ax.set(xlim=(-.2,24),ylim=(4,0),title=f'{p}: 96 requests (blue=128, orange=384 output tokens)');ax.axis('off')
    save(fig,'workload_grid')
    fig,ax=plt.subplots(figsize=(7,4))
    ps=list(d); xx=np.arange(2); w=.35
    for j,k in enumerate(['prompt_tokens','completion_tokens']):
        b=ax.bar(xx+(j-.5)*w,[sum(q[k] for q in d[p]['requests']) for p in ps],w,label=k,color=[BLUE,ORANGE][j]);ax.bar_label(b)
    ax.set_xticks(xx,ps);ax.set_ylabel('Tokens');ax.legend(loc="upper center",bbox_to_anchor=(.5,1.15),ncol=2);ax.set_ylim(0,60000);save(fig,'workload_tokens')
    fig,ax=plt.subplots(figsize=(8,3))
    for i,cap in enumerate([8,16,28,32]):
        left=0
        for n,c,label in [(cap,BLUE,'Running'),(32-cap,ORANGE,'Server queue'),(64,'#b8bec5','Client waiting')]:
            ax.barh(i,n,left=left,color=c,label=label if i==0 else None)
            if n: ax.text(left+n/2,i,str(n),ha='center',va='center',fontsize=9)
            left+=n
    ax.set_yticks(range(4),['cap 8','cap 16','cap 28','cap 32']);ax.invert_yaxis();ax.set_xlabel('Requests');ax.set_title('Concept: initial occupancy');ax.legend(loc='upper center',bbox_to_anchor=(.5,-.25),ncol=3);save(fig,'running_limit')
    bars('s02_concurrency','S02: prior measured throughput (recorded values)',['c8 measured','c32 expected','c32 measured'],[1346.03,1346.03*4,3420.08],'tokens/s',[BLUE,'#9299a3',BLUE])
    bars('scaling_gap','M1: cap 8 to 28 decode scaling',['Constant-step expectation','Measured'],[m[0]['median_decode_throughput']*3.5,m[2]['median_decode_throughput']],'tokens/s',['#9299a3',BLUE])
    P={x['batch_size']:x['prefill_latency'] for x in m};D={x['batch_size']:x['median_decode_latency'] for x in m}
    P[12]=(P[8]+P[16])/2;D[12]=(D[8]+D[16])/2
    preds={}
    for cap in [8,16,28,32]:
        sizes=[cap]*(96//cap)+([96%cap] if 96%cap else [])
        best=[];left=24
        for n in sizes: best.append(min(left,n));left-=best[-1]
        worst=[sum(i%4==0 for i in range(sum(sizes[:j]),sum(sizes[:j+1]))) for j in range(len(sizes))]
        std=sum(P[n]+127*D[n] for n in sizes)
        preds[cap]=(std,std+sum(256*D[n] for n,l in zip(sizes,best) if l),std+sum(256*D[n] for n,l in zip(sizes,worst) if l))
        fig,axs=plt.subplots(1,2,figsize=(10, max(3,len(sizes)*.35)))
        for ax,ls,title in zip(axs,[best,worst],['Grouped long requests','Every fourth request long']):
            for i,(n,l) in enumerate(zip(sizes,ls)):
                ax.barh(i,l,color=ORANGE);ax.barh(i,n-l,left=l,color=BLUE)
            ax.set(xlim=(0,cap),title=title,xlabel='Requests per fixed wave');ax.invert_yaxis()
        fig.suptitle(f'Concept: fixed-wave composition, cap {cap} (not measured bounds)');save(fig,f'fixed_waves_{cap}')
    fig,ax=plt.subplots(figsize=(8,4));xx=np.arange(4)
    for j,label in enumerate(['Standard','Stress grouped','Stress spread']):
        ax.bar(xx+(j-1)*.25,[v[j] for v in preds.values()],.25,label=label)
    ax.set_xticks(xx,labels);ax.set_ylabel('Predicted seconds');ax.legend();ax.set_title('M1 fixed-wave model (not actual bounds)');save(fig,'fixed_wave_prediction')
    bars('m2_prediction_comparison','M2: prediction vs measured wall time',['Std model','Std actual','Stress grouped','Stress spread','Stress actual'],[preds[8][0],d['standard']['metrics']['wall_s'],preds[8][1],preds[8][2],d['stress']['metrics']['wall_s']],'seconds',['#9299a3',BLUE,'#9299a3','#9299a3',BLUE])
    fig,ax=plt.subplots(figsize=(7,4));b=ax.bar(list(d),[x['metrics']['wall_s'] for x in d.values()],color=BLUE);ax.bar_label(b,fmt='%.3f');ax.axhline(17,color=ORANGE,ls='--',label='Frozen deadline: 17 s');ax.set(ylim=(0,19),ylabel='Wall seconds');ax.legend();save(fig,'deadline')
    fig,ax=plt.subplots(figsize=(8,3));left=np.zeros(2)
    for key,color in [('t_start_rel','#9299a3'),('ttft',ORANGE),('post_first',BLUE)]:
        vals=[np.mean([q['e2e']-q['ttft'] if key=='post_first' else q[key] for q in x['requests']]) for x in d.values()];b=ax.barh(list(d),vals,left=left,color=color,label={'t_start_rel':'Client waiting','ttft':'TTFT','post_first':'Post-first'}[key]);ax.bar_label(b,fmt='%.3f',label_type='center',color='white');left+=vals
    ax.set_xlabel('Mean seconds per request');ax.legend(loc='upper center',bbox_to_anchor=(.5,-.2),ncol=3);save(fig,'mean_request_time')
    fig,ax=plt.subplots(figsize=(7,4))
    for p,x in d.items():
        t=sorted(q['finish_s'] for q in x['requests']);ax.step(np.array(t[-5:])-t[-5],range(92,97),where='post',marker='o',label=p)
    ax.set(xlabel='Seconds since first of last five completions',ylabel='Completed requests',title='Tail: final five completions');ax.set_yticks(range(92,97));ax.legend();save(fig,'tail_completions')
    for p in d:
        lines=(TRACE/f'baseline_{p}_s11.log').read_text(encoding='utf-8').splitlines()
        pre=[(int(re.search(r'#new-seq: (\d+)',s)[1]),int(re.search(r'#running-req: (\d+)',s)[1])) for s in lines if 'Prefill batch' in s]
        dec=[(int(re.search(r'#running-req: (\d+)',s)[1]),float(re.search(r'gen throughput \(token/s\): ([\d.]+)',s)[1])) for s in lines if 'Decode batch' in s]
        fig,ax=plt.subplots(figsize=(9,4));a,b=np.array(pre).T;xx=np.arange(1,len(a)+1);ax.bar(xx,b,label='Existing running',color=BLUE);ax.bar(xx,a,bottom=b,label='New sequences',color=GREEN);ax.set(xlabel='Prefill log sample',ylabel='Requests',title=p+' actual prefill composition');ax.legend();save(fig,p+'_prefill_composition')
        fig,ax=plt.subplots(figsize=(9,4));a,b=np.array(dec).T;xx=np.arange(1,len(a)+1);ax.plot(xx,b,'o-',color=BLUE,ms=3);ax.set(xlabel='Decode log sample (not elapsed time)',ylabel='Reported tokens/s',title=p+' reported decode throughput');ax2=ax.twinx();ax2.step(xx,a,color=ORANGE,alpha=.6);ax2.set(ylabel='Running requests',ylim=(0,9));ax2.spines['right'].set_visible(True);ax.legend(['Reported throughput'],loc='lower left');ax2.legend(['Running requests'],loc='lower right');
        if p=='standard': ax.axvspan(11.5,17.5,color=ORANGE,alpha=.15);ax.text(14.5,800,'Samples 12–17',ha='center',fontsize=9)
        save(fig,p+'_decode_samples')
    bars('prefill_anomaly','M1: Batch 16 prefill vs constant-throughput expectation',['B8 measured','B16 expected','B16 measured'],[P[8]*1000,P[8]*2000,P[16]*1000],'ms',[BLUE,'#9299a3',BLUE])
    bars('prefill_input_rate','M1: Prefill input throughput',labels,[x['batch_size']*512/x['prefill_latency'] for x in m],'input tokens/s',[BLUE,ORANGE,BLUE,BLUE],xlabel='Batch size')
    fig,ax=plt.subplots(figsize=(7,3));ax.barh(['Short request','Long request'],[512,512],color=BLUE,label='Input');ax.barh(['Short request','Long request'],[128,384],left=512,color=ORANGE,label='Output');ax.set_xlabel('Tokens per request');ax.legend();save(fig,'request_token_lengths')
    fig,ax=plt.subplots(figsize=(8,3));ax.axis('off')
    for i,(label,n,step) in enumerate([('B8 measured',7,D[8]),('B28 constant-step',2,D[8]),('B28 measured-step',2,D[28])]):
        for j in range(n): ax.add_patch(Rectangle((j*step*1000,i-.25),step*1000,.5,facecolor=BLUE if i!=1 else '#9299a3',edgecolor='white'))
        ax.text(-1,i,label,ha='right',va='center');ax.text(n*step*1000+.5,i,f'{n*step*1000:.3f} ms',va='center')
    ax.set(xlim=(-23,53),ylim=(2.6,-.6),title='Concept: 56 output tokens (not a new benchmark)');save(fig,'scaling_56_tokens')
    for cap in [8,16,28,32]:
        sizes=[cap]*(96//cap)+([96%cap] if 96%cap else []); grouped=[max(0,min(n,24-sum(sizes[:i]))) for i,n in enumerate(sizes)]; spread=[n//4 for n in sizes]
        fig,axs=plt.subplots(2,1,figsize=(10,6),sharex=True)
        for ax,ls,title in zip(axs,[grouped,spread],['Grouped long requests','Every fourth request long']):
            start=0
            for n,l in zip(sizes,ls):
                short=P[n]+127*D[n]; extra=256*D[n] if l else 0
                ax.add_patch(Rectangle((start,0),short,n,facecolor=BLUE,edgecolor='white'))
                if extra:
                    ax.add_patch(Rectangle((start+short,0),extra,l,facecolor=ORANGE,edgecolor='white'))
                    if n>l: ax.add_patch(Rectangle((start+short,l),extra,n-l,facecolor='#dddddd',edgecolor='white'))
                start+=short+extra
            ax.set(ylim=(0,cap),xlim=(0,preds[cap][2]*1.04),ylabel='Slots',title=f'{title}: {start:.2f} s')
        axs[-1].set_xlabel('Predicted seconds');fig.suptitle(f'Fixed-wave model cap {cap}: blue initial work, orange long tail, gray idle');save(fig,f'fixed_wave_time_{cap}')
    fig,axs=plt.subplots(2,1,figsize=(9,4),sharex=True)
    for ax,continuous in zip(axs,[False,True]):
        jobs=[(0,3),(0,1),(0,1),(0,1),(1 if continuous else 3,1),(1 if continuous else 3,1),(1 if continuous else 3,1),(2 if continuous else 3,3)]
        slots=[0,1,2,3,1 if continuous else 0,2 if continuous else 1,3 if continuous else 2,1 if continuous else 3]
        for i,((start,duration),slot) in enumerate(zip(jobs,slots)):
            ax.barh(slot,duration,left=start,color=BLUE if i<4 else GREEN,edgecolor='white');ax.text(start+duration/2,slot,str(i+1),ha='center',va='center',color='white')
        ax.set(yticks=range(4),ylabel='Slot',title='Continuous batching' if continuous else 'Fixed batching',xlim=(0,6));ax.invert_yaxis()
    axs[-1].set_xlabel('Illustrative time units (not measured)');save(fig,'continuous_batching_concept')
    fig,ax=plt.subplots(figsize=(9,2.6));ax.axis('off')
    for i,t in enumerate(['Benchmark start','HTTP start','First token','Response complete']): ax.text(i,0.7,t,ha='center',fontsize=10);ax.plot(i,.5,'o',color=BLUE)
    for i,t in enumerate(['Client waiting','TTFT','Post-first']): ax.annotate('',(i+1,.5),(i,.5),arrowprops={'arrowstyle':'->'});ax.text(i+.5,.3,t,ha='center')
    ax.set(xlim=(-.5,3.5),ylim=(0,1));save(fig,'request_time_concept')
    fig,ax=plt.subplots(figsize=(7,4));xx=np.arange(2)
    for j,(label,vals) in enumerate([('Mean job finish',[np.mean([q['finish_s'] for q in x['requests']]) for x in d.values()]),('Wall time',[x['metrics']['wall_s'] for x in d.values()])]):
        b=ax.bar(xx+(j-.5)*.35,vals,.35,label=label,color=['#9299a3',BLUE][j]);ax.bar_label(b,fmt='%.3f')
    ax.set_xticks(xx,list(d));ax.set_ylabel('Seconds');ax.set_ylim(0,17);ax.legend();save(fig,'mean_vs_wall')
    print('Done:',OUT)

if __name__=='__main__': main()
