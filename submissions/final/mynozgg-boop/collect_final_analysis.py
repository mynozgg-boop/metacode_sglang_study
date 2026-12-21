"""Rebuild analysis CSVs from preserved measurements, without GPU."""
import csv
import hashlib
import json
import math
import re
from pathlib import Path

root = Path(__file__).resolve().parent / 'results'
out = root / 'final_analysis'
out.mkdir(exist_ok=True)

def percentile(values, p):
    values = sorted(values)
    k = (len(values)-1)*p/100
    lo, hi = math.floor(k), math.ceil(k)
    return values[lo]+(values[hi]-values[lo])*(k-lo)

def save(name, rows):
    with (out/name).open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

runs, requests, mismatches, samples = [], [], [], []
hashes = {}
for stage in ('m3','m4','repeat','reproduction'):
    for path in sorted((root/stage).rglob('runs.csv')):
        folder = path.parent
        run_id = folder.relative_to(root).as_posix()
        manifest = json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        expected = {(c,p,str(s)) for c in manifest['config_names'] for p in manifest['profiles'] for s in manifest['seeds']}
        assert len(rows)==len(expected) and {(r['config'],r['profile'],r['seed']) for r in rows}==expected
        raw = {}
        for row in rows:
            c,p,s = (row[k] for k in ('config','profile','seed'))
            data = json.loads((folder/'raw'/f'{c}_{p}_s{s}.json').read_text(encoding='utf-8'))
            req = data['requests']; digest = row['workload_sha256']
            assert len(digest)==64 and data['workload_sha256']==digest==hashes.setdefault((p,s),digest)
            assert len(req)==96 and {r['idx'] for r in req}==set(range(96)) and not data['errors']
            assert data['expected_requests']==data['metrics']['completed']==int(row['completed'])==int(row['expected_requests'])==96
            for k,v in data['metrics'].items():
                if k in row: assert math.isclose(float(row[k]),float(v),rel_tol=1e-10,abs_tol=1e-10), (path,k)
            for r in req:
                assert r['stream_done'] and r['completion_tokens']==r['max_new_tokens']==(384 if p=='stress' and r['idx']%4==0 else 128)
                assert r['output_sha256']==hashlib.sha256(r['text'].encode('utf-8')).hexdigest()
            raw[c,p,s]=req
            total=sum(r['completion_tokens'] for r in req); assert total==(12288 if p=='standard' else 18432)
            finishes=sorted(r['finish_s'] for r in req)
            runs.append(dict(stage=stage,run_id=run_id,**row,total_output_tokens=total,ttft_ms_p99=percentile([r['ttft']*1000 for r in req],99),itl_ms_p99=percentile([v*1000 for r in req for v in r['itls']],99),last_completion_gap_s=finishes[-1]-finishes[-2],deadline_pass=float(row['wall_s'])<=17))
            for r in req:
                requests.append(dict(stage=stage,run_id=run_id,config=c,profile=p,seed=s,idx=r['idx'],output_tokens=r['completion_tokens'],ttft_ms=r['ttft']*1000,e2e_ms=r['e2e']*1000,start_s=r['t_start_rel'],finish_s=r['finish_s'],output_sha256=r['output_sha256']))
            log=(folder/row['log']).read_bytes(); start,end=int(row['log_start_byte']),int(row['log_end_byte']); assert 0<=start<end<=len(log)
            for i,line in enumerate((l for l in log[start:end].decode('utf-8',errors='replace').splitlines() if 'Decode batch' in l),1):
                def extract(pattern):
                    m=re.search(pattern,line); return m.group(1) if m else ''
                samples.append(dict(stage=stage,run_id=run_id,config=c,profile=p,seed=s,sample=i,running=extract(r'#running-req:\s*(\d+)'),queue=extract(r'#queue-req:\s*(\d+)'),token_usage=extract(r'token usage:\s*([\d.]+)'),gen_tok_per_s=extract(r'gen throughput \(token/s\):\s*([\d.]+)'),line=line))
        for row in rows:
            c,p,s=(row[k] for k in ('config','profile','seed'))
            a={r['idx']:r for r in raw['baseline',p,s]}; b={r['idx']:r for r in raw[c,p,s]}; count=0
            for idx in sorted(a):
                if a[idx]['output_sha256']==b[idx]['output_sha256']: continue
                count+=1
                mismatches.append(dict(stage=stage,run_id=run_id,config=c,profile=p,seed=s,idx=idx,output_tokens=b[idx]['completion_tokens'],baseline_text=a[idx]['text'],candidate_text=b[idx]['text'],baseline_sha256=a[idx]['output_sha256'],candidate_sha256=b[idx]['output_sha256']))
            assert count==int(row['output_mismatch_count'])
assert len(runs)==44 and len(requests)==4224 and len(mismatches)==607 and all(r['deadline_pass'] for r in runs)
for name,rows in [('all_runs.csv',runs),('all_requests.csv',requests),('output_mismatches.csv',mismatches),('decode_samples.csv',samples)]: save(name,rows)
print(f'Validated {len(runs)} runs, {len(requests)} requests, {len(mismatches)} mismatches, {len(samples)} decode samples')
