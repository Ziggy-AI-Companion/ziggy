"""Create local review materials only; never calls a cloud API."""
from pathlib import Path
import json,random
from PIL import Image,ImageDraw
from benchmark import ROOT,frames_for

def main():
    samples={r['id']:r for r in json.loads((ROOT/'manifests/pilot.json').read_text())}
    rows=[]
    for path in sorted((ROOT/'results').glob('*.jsonl')):
        rows.extend(json.loads(line) for line in path.read_text().splitlines())
    random.Random(20261022).shuffle(rows)
    out=ROOT/'results/judging';out.mkdir(exist_ok=True)
    blind=[];key=[];made=set()
    for i,row in enumerate(rows):
        sid=row['id'];sheet_name=sid+'.jpg'
        if sid not in made:
            images,times=frames_for(samples[sid]);sheet=Image.new('RGB',(1280,400),'white');draw=ImageDraw.Draw(sheet)
            for j,(im,t) in enumerate(zip(images,times)):
                im.thumbnail((320,170));x=(j%4)*320;y=(j//4)*200;sheet.paste(im,(x,y));draw.text((x+4,y+175),f'{t:.2f}s',fill='black')
            sheet.save(out/sheet_name,quality=85);made.add(sid)
        blind.append(dict(review_id=i,sample_id=sid,image=sheet_name,final_answer=row.get('final_text','[No valid answer]'),status=row['status']))
        key.append(dict(review_id=i,model=row['model'],sample_id=sid))
    (out/'blinded_responses.json').write_text(json.dumps(blind,indent=2))
    (out/'model_key_keep_hidden.json').write_text(json.dumps(key,indent=2))
    (out/'RUBRIC.md').write_text('Judge visible-evidence support, temporal interpretation and appropriate uncertainty on a 0–2 scale each. Hide the model key. Do not infer diagnosis or motive. Record ambiguity; do not replace ground truth silently. Contact sheets contain sampled frames only and may omit fast events. Review original clips for ambiguous temporal claims. Human review remains required for material disagreements. No judging has yet been performed.\n')
    print('Local blinded judging materials exported; no cloud calls made.')

if __name__=='__main__':main()
