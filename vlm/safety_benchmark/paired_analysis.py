"""Paired strict outcomes on manifest IDs, including missing and malformed outputs.

No inference, app imports, ground-truth rewriting, or model-specific label repair.
"""
import argparse,json
from pathlib import Path

def compare(samples, rows7, rows32):
    def index(rows):
        result={}
        for row in rows:
            if row['id'] in result:raise ValueError('Duplicate result ID')
            result[row['id']]=row
        return result
    a,b=index(rows7),index(rows32)
    seen=set();details=[]
    for sample in samples:
        sid=sample['id']
        if sid in seen:raise ValueError('Duplicate manifest ID')
        seen.add(sid)
        x,y=a.get(sid),b.get(sid)
        expected='present' if sample['positive'] else 'absent'
        def correct(row):
            return bool(row and row.get('status')=='ok' and row.get('prediction',{}).get(sample['target'])==expected)
        cx,cy=correct(x),correct(y)
        if not x or not y:outcome='not_paired'
        elif cx and cy:outcome='both_correct'
        elif cy:outcome='32b_only_correct'
        elif cx:outcome='7b_only_correct'
        else:outcome='neither_correct'
        details.append(dict(id=sid,source=sample['source'],target=sample['target'],outcome=outcome,
                            qwen7b_status=x.get('status') if x else 'missing',qwen32b_status=y.get('status') if y else 'missing',
                            qwen7b_correct=cx,qwen32b_correct=cy))
    counts={key:sum(d['outcome']==key for d in details) for key in ['both_correct','32b_only_correct','7b_only_correct','neither_correct','not_paired']}
    return dict(planned=len(samples),counts=counts,comparison_complete=counts['not_paired']==0,
                note='Strict outcomes include response-format failures. These are not pure visual-understanding scores. Do not infer superiority from an incomplete comparison.',details=details)

def main():
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--results',type=Path,required=True);args=p.parse_args()
    read=lambda name:[json.loads(s) for s in (args.results/name).read_text().splitlines() if s.strip()]
    result=compare(json.loads(args.manifest.read_text()),read('qwen7b.jsonl'),read('qwen32b.jsonl'))
    (args.results/'paired_comparison.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='details'},indent=2))

if __name__=='__main__':main()
