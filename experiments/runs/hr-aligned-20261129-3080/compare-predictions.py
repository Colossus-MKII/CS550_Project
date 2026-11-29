"""Count prediction differences by exported step and identity, ignoring row order and compression."""
import csv,json,hashlib
from pathlib import Path
import numpy as np
out=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding="utf-8"))
def changed_frame(left,right,lf,rf):
    a={r['id']:r for r in left['objects']};b={r['id']:r for r in right['objects']}
    order_a=[r['id'] for r in left['objects']];order_b=[r['id'] for r in right['objects']]
    # Compressed bytes are only a fast equality check; compare unpacked masks when bytes differ.
    both=a.keys()&b.keys()
    altered={i for i in both if a[i]!=b[i]}
    if both and (order_a!=order_b or lf.read_bytes()!=rf.read_bytes()):
        with np.load(lf,allow_pickle=False) as aa,np.load(rf,allow_pickle=False) as bb:
            ma,mb=aa['masks'],bb['masks']
            altered.update(i for i in both if not np.array_equal(ma[order_a.index(i)],mb[order_b.index(i)]))
    return len(b.keys()-a.keys()),len(a.keys()-b.keys()),len(altered)
def main():
    result=[]
    for s in read(out/'baseline-plan.json'):
        for vid in s['ids']:
            for model in ('A0','B0'):
                dirs=[Path(s[k])/str(vid)/model for k in ('old','new')]
                a,b=[read(d/'predictions.json') for d in dirs]
                assert len(a)==len(b)
                changed=added=removed=updated=0
                for t,(x,y) in enumerate(zip(a,b)):
                    assert t==x['frame']==y['frame']
                    u,v,w=changed_frame(x,y,dirs[0]/x['mask_file'],dirs[1]/y['mask_file'])
                    changed+=int(u+v+w>0);added+=u;removed+=v;updated+=w
                result.append(dict(batch=s['label'],video_id=vid,model=model,steps=len(a),changed_steps=changed,
                                   added_ID_steps=added,removed_ID_steps=removed,modified_same_ID_steps=updated))
    with (out/'comparison/baseline-prediction-changes.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=result[0]);w.writeheader();w.writerows(result)
    for model in ('A0','B0'):
        rows=[r for r in result if r['model']==model];print(model,sum(r['changed_steps']>0 for r in rows),sum(r['changed_steps'] for r in rows))
if __name__=='__main__':main()
