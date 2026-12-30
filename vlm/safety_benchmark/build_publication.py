"""Recompute publication tables from retained outputs. No model or API calls."""
from pathlib import Path
import csv,hashlib,json,math,statistics,re,html,zipfile
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'publication';OUT.mkdir(exist_ok=True)
RESULTS=ROOT/'results_expanded'
NAMES={'qwen7b':'Qwen 7B','qwen32b':'Qwen 32B','cosmos7b':'Cosmos 7B'}
manifest=json.loads((ROOT/'manifests/expanded_candidates.json').read_text())
data={name:[json.loads(x) for x in (RESULTS/(name+'.jsonl')).read_text().splitlines() if x] for name in NAMES}
protocol=json.loads((RESULTS/'protocol.json').read_text())
state=json.loads((RESULTS/'run_status.json').read_text())
hardware=json.loads((RESULTS/'hardware.json').read_text())
ids={s['id'] for s in manifest}
assert len(ids)==len(manifest)==2672
assert protocol['manifest_sha256']==hashlib.sha256((ROOT/'manifests/expanded_candidates.json').read_bytes()).hexdigest()
for name,rows in data.items():
    assert len(rows)==len(ids) and {r['id'] for r in rows}==ids
    assert all(r['manifest_sha256']==protocol['manifest_sha256'] for r in rows)
    assert all(r['prompt_sha256']==hashlib.sha256(protocol['prompt'].encode()).hexdigest() for r in rows)
    assert all(r['model_revision']==protocol['models'][name]['revision'] for r in rows)

def prediction(r):return r.get('prediction',{}).get(r['target'],'error')
def correct(r):return r['status']=='ok' and prediction(r)==('present' if r['positive'] else 'absent')
def pct(n,d):return f'{100*n/d:.1f}%'
def stats(rows):
    pos=[r for r in rows if r['positive']];neg=[r for r in rows if not r['positive']]
    times=sorted(r['inference_ms']/1000 for r in rows)
    return dict(n=len(rows),correct=sum(map(correct,rows)),positives=len(pos),tp=sum(map(correct,pos)),negatives=len(neg),fp=sum(prediction(r)=='present' for r in neg),uncertain=sum(prediction(r)=='uncertain' for r in rows),errors=sum(r['status']!='ok' for r in rows),median=statistics.median(times),p95=times[math.ceil(.95*len(times))-1],peak_mlx_gib=max(r['peak_mlx_bytes'] for r in rows)/2**30)
overall={k:stats(v) for k,v in data.items()}
sources=sorted({s['source'] for s in manifest})
source_stats={s:{n:stats([r for r in rr if r['source']==s]) for n,rr in data.items()} for s in sources}
a={r['id']:r for r in data['qwen7b']};b={r['id']:r for r in data['qwen32b']}
counts=Counter(('both_correct' if correct(a[i]) and correct(b[i]) else '32b_only' if correct(b[i]) else '7b_only' if correct(a[i]) else 'neither') for i in ids)
cascade=[b[i] if prediction(a[i])=='uncertain' else a[i] for i in sorted(ids)]
assert sum(map(correct,cascade))==2055
summary=dict(overall=overall,by_source=source_stats,paired=dict(counts),offline_cascade=dict(correct=2055,n=2672,escalations=534,warning='Post-hoc calculation on existing outputs; no live cascade or independent holdout validation'))
(OUT/'metrics.json').write_text(json.dumps(summary,indent=2))
with (OUT/'metrics.csv').open('w') as f:
    w=csv.DictWriter(f,fieldnames=['source','model']+list(next(iter(overall.values())).keys()));w.writeheader()
    for source,models in source_stats.items():
        for name,s in models.items():w.writerow(dict(source=source,model=NAMES[name],**s))

overall_table='| Model | Strict accuracy | Hazard recall | Uncertain | Median / p95 | Peak MLX |\n|---|---:|---:|---:|---:|---:|\n'
for name,s in overall.items():overall_table+=f'| {NAMES[name]} | {pct(s["correct"],s["n"])} | {pct(s["tp"],s["positives"])} | {pct(s["uncertain"],s["n"])} | {s["median"]:.2f}s / {s["p95"]:.2f}s | {s["peak_mlx_gib"]:.2f} GiB |\n'
source_table='| Source | N | 7B accuracy | 32B accuracy | Cosmos accuracy |\n|---|---:|---:|---:|---:|\n'
for source,models in source_stats.items():source_table+='| '+source+' | '+str(models['qwen7b']['n'])+' | '+' | '.join(pct(s['correct'],s['n']) for s in models.values())+' |\n'
recall_table='| Source | Positives | 7B detected | 32B detected | Cosmos detected |\n|---|---:|---:|---:|---:|\n'
for source,models in source_stats.items():recall_table+='| '+source+' | '+str(models['qwen7b']['positives'])+' | '+' | '.join(f'{s["tp"]} ({pct(s["tp"],s["positives"])})' for s in models.values())+' |\n'
review='''| Case | Finding from the limited visual review |
|---|---|
| GMD Subject 2, Fall 01 | Sampled frames show a transition to the floor. 7B labels the fall correctly but justifies it by lying on the floor; 32B abstains and describes only the final posture. Correct classification is not the same as a grounded temporal explanation. |
| GMD Subject 4, Fall 09 | The seated person descends partly out of view. 7B agrees with the fall label but says the person is lying on a bed; 32B says absent. Occlusion limits interpretation; the source label was preserved. |
| URFD ADL 28 | The sampled sequence is compatible with bending down rather than falling. 32B gives an absent answer; 7B abstains. The reviewed input contains a depth-like panel beside RGB footage, a representation difference from a home camera. |
| D-Fire WEB09551 | A cloud-covered landscape: 32B agrees with the source smoke-negative label; 7B is uncertain. The small reviewed image does not justify treating uncertainty itself as irrational. |
| D-Fire WEB10252 | A street scene: 32B agrees with the smoke-negative source label; 7B is uncertain. This is a resolution of abstention, not a demonstrated rescue of a missed fire. |
| Bus VIOLENCE 850 | The short, fisheye sequence is ambiguous at contact-sheet scale. 32B says absent; 7B uncertain. Neither matches the positive source label. The review cannot independently confirm the labeled event. |
'''
(OUT/'qualitative_review.md').write_text('# Limited qualitative review\n\nSix purposively selected cases, not a representative sample. Model identities were hidden as A/B during review; source labels were visible. Reviewed two contact sheets in this ChatGPT session; zero external judge API calls. Identities were revealed afterward. No ground truth was changed, and no numerical judge score is claimed.\n\n'+review)
sources_text='''- URFD: https://fenix.ur.edu.pl/~mkepski/ds/uf.html
- FIRESENSE: https://zenodo.org/records/836749
- GMDCSA24 v2.0: https://zenodo.org/records/12921216
- D-Fire author repository: https://github.com/gaia-solutions-on-demand/DFireDataset
- Author-linked D-Fire distribution: https://www.kaggle.com/datasets/sayedgamal99/smoke-fire-detection-yolo
- Bus Violence: https://zenodo.org/records/7044203
- OmniFall: https://huggingface.co/datasets/simplexsigil2/omnifall/tree/83572a37b9e3081df8c06a56874b1d1f2a19386c
'''
report=f'''# Local VLM Safety Benchmark
## Completed exploratory comparison · October 24, 2026

All 8,016 model-example evaluations completed: 2,672 examples evaluated by Qwen2.5-VL 7B, Qwen2.5-VL 32B, and Cosmos Reason1 7B, each using 4-bit community MLX weights. This report closes the offline inference experiment. It does not claim completion of continuous safety validation, sparks testing, or a representative real-home trial.

## Decision summary

32B improved strict accuracy from 65.2% to 75.5%, but reduced aggregate hazard recall from 56.5% to 54.5%. Its median inference time was 4.19 times 7B's and its peak MLX allocation was roughly three times larger. The improvement is principally better negative/uncertain decisions, not uniformly stronger hazard detection. Keep 7B as the experimental fast baseline; test selective escalation before replacing it with 32B for every request. No configuration here is established as reliable enough for unattended emergency alerts.

## 1. Overall results

{overall_table}
These percentages describe this particular mixture of datasets. They are not real-world prevalence estimates or a universal model ranking. Positive-event recall pools different hazards for summary only; use source-specific results for decisions. Strict accuracy counts uncertain answers and format errors as unsuccessful classifications. An uncertain answer can be prudent, but it still does not detect an event under this scoring rule.

7B had 1,742 correct results, 534 abstentions, and no format errors. 32B had 2,018 correct results, 93 abstentions, and no format errors. Cosmos had 1,618 correct results, 642 abstentions, and two format errors. There were no recorded per-example runtime errors. No positive per-example system swap delta was recorded; that does not prove the system had no pre-existing swap or transient memory pressure.

## 2. Where the larger model helped—and where it did not

{source_table}
On identical examples, both Qwen models were correct 1,632 times. Only 32B was correct 386 times; only 7B was correct 110 times; neither was correct 544 times. The net gain was 276 classifications, or 10.3 percentage points. Of the 386 32B rescues, 313 started as 7B abstentions; 43 were 7B absent predictions and 30 were 7B present predictions.

D-Fire: 32B improved fire accuracy from 84.3% to 95.1% and smoke accuracy from 63.2% to 82.7%. Fire recall nevertheless decreased slightly, from 92.7% to 90.9%; smoke recall improved from 62.4% to 71.4%. Better accuracy is not automatically better sensitivity.

URFD: 32B reduced false positives from 11 to 2 among 30 negatives, while detecting 18 of 20 falls rather than 7B's 20 of 20. This is a tangible precision/sensitivity tradeoff, on a small set.

GMDCSA24: 7B detected 64 of 79 positive clips; 32B detected 42. This source had 32 cases where only 7B was correct versus five where only 32B was correct. The larger model is not a safe default solely because it is larger.

OmniFall Synthetic: 32B's accuracy rose from 77.4% to 81.2%, while recall fell from 74.5% to 68.0%. Synthetic results remain separate from real footage.

Bus Violence: 32B detected only 41 of 400 positives; each 7B model detected 33. Its 55.1% accuracy was driven by correctly labeling all 400 negatives. A classifier that always predicts absent would score 50% on this balanced subset. None of these results establishes useful violence-alert sensitivity. Dataset positives also include theft, which is broader than a person hitting another person.

Cosmos: this community MLX port ran locally and achieved the strongest D-Fire fire accuracy (96.2%) and recall (94.5%) in this configuration. It also had strong GMD fall recall (91.1%), but abstained frequently, especially on negatives, yielding only 54.4% strict GMD accuracy. This was a common direct-JSON, multi-image test, not an optimized NVIDIA reasoning pipeline or a dedicated chain-of-thought evaluation.

## 3. Positive-event detection counts

{recall_table}
Across the mixture, 7B detected 752 of 1,331 positives, 32B detected 725, and Cosmos detected 754. False positive counts were 51, 29, and 50 respectively, among 1,341 negatives. These counts are not false alarms per hour: clips are preselected and sometimes correlated, and no alarm cooldown was evaluated. The nine additional FIRESENSE examples are too few to support broad claims.

## 4. Latency and memory

The run took {(state['finished']-state['started'])/3600:.2f} hours in total, including loading and preprocessing. Median and p95 values above measure model generation including prompt/vision processing, but exclude video decoding and model loading. They are not conversational end-to-end response time or time from a fall's onset to an alert. Image and eight-frame video workloads differ, so per-source timing is retained in metrics.csv.

Peak MLX allocation: 7B {overall['qwen7b']['peak_mlx_gib']:.2f} GiB; 32B {overall['qwen32b']['peak_mlx_gib']:.2f} GiB; Cosmos {overall['cosmos7b']['peak_mlx_gib']:.2f} GiB. These are runtime allocation counters, not total machine RAM. The recorded 32B process RSS was unexpectedly lower than its MLX allocation; RSS is therefore not used to claim that the model occupies only about 7 GiB. Models ran one at a time; this does not measure simultaneous monitoring and conversation memory.

## 5. A low-cost next experiment

Using only the saved outputs, a post-hoc rule—use 7B, then use 32B when 7B answers uncertain—would classify 2,055/2,672 examples correctly (76.9%), while escalating 534 cases (20.0%). Positive recall would be 58.3%, still insufficient for reliable safety alerts. This is an exploratory offline counterfactual, not an observed live cascade. It needs validation on an untouched set; loading overhead, model co-residency, queueing, and response latency have not been measured for that architecture. Confidently wrong 7B answers would not trigger this rule.

## 6. Limited ChatGPT evidence review

To minimize additional inference, six deliberately selected disagreements/failures were reviewed in this chat using two contact sheets. Model identities were hidden during inspection; ground-truth labels were visible. This used no external judge API calls, no paid judge endpoint, and no model reruns. It is a qualitative audit, not a representative estimate or an independent human validation. Numerical classification scores come from dataset labels, not ChatGPT.

{review}
The useful lesson is that even a label-correct answer can offer weak or inaccurate evidence. The reviewed GMD examples motivate testing temporal understanding and occlusion explicitly rather than treating final posture as proof of a fall.

## 7. Methods and reproducibility

Hardware reported by the test process: Apple M5 Max, Mac17,14, 64 GiB unified memory, macOS 27.0.1. Software: Python 3.12.15; MLX 0.32.4; mlx-vlm 0.7.9; transformers 5.20.2; OpenCV 5.0.0.93. No GPU-core count was recorded, so none is claimed.

Inputs: one static image or up to eight evenly spaced, chronological frames from the entire clip, each resized to a maximum 640-pixel side without upscaling. Frames were passed as multiple images with timestamps, not through a native video-stream processor. Full-clip sampling can look into the future relative to event onset. There was no audio input, speech model, YOLO gate, motion detector, or application visual-history retrieval in this experiment.

Generation: temperature 0, maximum 256 generated tokens, fixed model revisions, separate model processes, and a short warm-up excluded from scores. The prompt requested five categories plus one evidence sentence. Only the designated dataset target was scored; unlabeled categories were not treated as absent. The native prompt, revisions, and manifest digest are in reproducibility.json. Unknown outputs remain unknown; no semantic repair was used to turn malformed answers into correct labels.

Selection: 2,824 candidates became 2,672 usable examples after 147 conservative near-image duplicate exclusions and five decode failures. The sample comprises 1,819 videos and 853 still images. URFD/FIRESENSE clips already inspected in the pilot were omitted, but shared subjects/scenes still limit independence. D-Fire uses its supplied test partition and excludes PublicDataset-prefixed images. Bus Violence is a reproducibly sampled research subset, not a claim of conformity to its official test split. OmniFall is a pinned synthetic supplement with 400 positives and 400 negatives, not the full staged/wild benchmark.

## 8. Limitations and remaining work

- Correlated scenes, synchronized views, and synthetic generation families need grouping review. We do not attach independent-example confidence intervals or significance claims before that review.
- Pretraining contamination cannot be ruled out. No model was trained or fine-tuned in this experiment.
- Source labels are retained; six spot-checks do not establish label quality for every example. Bus Violence's broader taxonomy and short fisheye clips limit direct translation to physical-assault detection.
- The reviewed URFD example combines a depth-like panel and RGB footage; this differs from the live Desk Pro feed. Future tests should compare the intended camera representation explicitly.
- Sparks/electrical arcing were not evaluated. Other catalogued sources were unavailable, restricted, required registration, or were not acquired. See dataset_catalog.csv and catalogue_access_audit.json; no all-datasets claim is made.
- Detection delay, continuous false alarms/hour, medical suitability, and emergency-contact decisions remain untested. Visible flame or smoke is not itself an emergency classification.

Recommended order: first add an untouched real-video set focused on falls, near-falls, sitting, bed transitions and occlusion; then compare 8 versus 16 frames and matched resolution; then test the escalation rule; finally perform causal continuous replay with frozen alert thresholds and cooldowns. Fix missed-event behavior before considering fine-tuning. Keep every experiment separate from the app until reviewed.

## 9. Sources and cleanup

{sources_text}
Preserve this publication package and raw outputs first. After review, benchmark-only archives, extracted media, Cosmos weights, environments and caches can be removed if no further tests are planned. Keep the app and its existing Qwen weights. No files have been deleted. Source frames are deliberately not included in the publication package; verify reuse rights before placing any dataset imagery in a public article.
'''
(OUT/'Safety_Benchmark_Report.md').write_text(report)
article=f'''# I Tested Three Local Vision Models on 2,672 Safety Examples. Bigger Wasn't Always Better.

## A Mac Studio experiment with Qwen 7B, Qwen 32B, and Cosmos Reason1 7B

A model that can describe a person in a room can make a convincing demo. A model that can reliably tell a fall from someone sitting down has a much harder job.

I wanted to understand that gap before trusting a local vision model with safety monitoring. The goal was to compare practical choices for a private assistant: a smaller model that responds quickly, a larger model that might reason better, and NVIDIA's Cosmos Reason1 through a community MLX conversion.

The experiment ran on an Apple M5 Max Mac Studio with 64 GiB of unified memory. All three models used 4-bit MLX weights. Each received the same 2,672 selected examples, producing 8,016 evaluations over about 6.9 hours. The existing companion application was not modified.

The headline result surprised me: Qwen 32B improved overall classification accuracy, but it did not detect more hazards overall.

## What I actually tested

The collection included staged falls and normal activities from URFD and GMDCSA24, fire/smoke examples from D-Fire and FIRESENSE, staged incidents from Bus Violence, and a separately reported OmniFall synthetic supplement.

There were 1,819 videos and 853 still images. For each video, the harness sampled up to eight chronological frames across the whole clip. Images were limited to a 640-pixel longest side. This was an offline multi-image test, not continuous live-video monitoring. There was no audio, object-detection gate, or emergency-alert system in the benchmark.

I started with 2,824 candidates and excluded 147 near-duplicate images and five clips that failed decoding. These were subsets of the datasets, not a test of every example in every source. Synthetic performance was kept separate from real footage.

## The scoreboard needs two columns

{overall_table}
Strict accuracy means the model matched the dataset's positive or negative label. An uncertain answer counts as unsuccessful. Hazard recall asks a different question: of the positive examples, how many did the model identify?

32B reached 75.5% strict accuracy, compared with 65.2% for 7B. But its hazard recall was 54.5%, slightly below 7B's 56.5%. Its median inference time was about 4.2 times longer.

These overall figures describe this specific dataset mixture. They should not be read as a universal leaderboard or as a prediction of how the models would behave in a real home.

## Where 32B earned its extra cost

The larger Qwen model was correct on 386 examples where the smaller model was not. The reverse happened on 110 examples.

D-Fire was one clear area of improvement. Fire classification accuracy increased from 84.3% to 95.1%, and smoke accuracy rose from 63.2% to 82.7%. On the small URFD subset, false positives dropped from 11 to two among 30 negative clips.

But there is an important detail behind the 386 improved decisions: 313 began as a 7B answer of uncertain. Much of 32B's advantage came from resolving abstentions, rather than rescuing confidently wrong answers.

That distinction matters when designing an assistant. A bigger model might be valuable as a second opinion without needing to handle every interaction.

## Where the smaller model did better

GMDCSA24 reversed the pattern. Qwen 7B detected 64 of 79 positive fall clips. Qwen 32B detected only 42. Strict accuracy fell from 88.1% with 7B to 71.2% with 32B.

In a limited review of selected examples, some responses described only a final posture or missed a partially occluded descent. Even a correct label sometimes came with weak evidence, such as treating lying on the floor as sufficient proof of a fall.

That review was deliberately small: six selected cases, with model identities hidden during inspection. It was performed in ChatGPT using two contact sheets, with no external judge API calls. It was not a representative sample, a human validation study, or the source of the numerical scores. Those scores came from dataset labels.

The lesson is not that small models understand falls better in general. It is that model size alone did not predict the winner on this task and input configuration.

## The most concerning result: violence detection

On Bus Violence, 32B identified only 41 of 400 positive examples. Each 7B model identified 33.

32B's 55.1% accuracy can sound less alarming until you see that it correctly classified all 400 negatives. A model that always answered absent would score 50% on this balanced subset.

There are complications: the dataset includes theft as well as physical aggression, the clips are short, and some views are fisheye or visually ambiguous. Those factors deserve investigation. They do not turn low recall into an acceptable safety result.

## Cosmos ran locally—but this was one configuration

The Cosmos Reason1 7B community MLX port completed the test on the Mac GPU. It performed well on D-Fire fire examples, with 96.2% accuracy and 94.5% recall, while using a peak MLX allocation of about 5.6 GiB.

It also abstained frequently on other sources. This experiment used the same direct JSON instruction and output budget for all three models. It was not an optimized NVIDIA reasoning workflow, so these results should not be treated as the ceiling of Cosmos's capability.

## A practical next experiment: ask the larger model selectively

I tried a simple calculation using the saved answers: start with 7B, and substitute 32B's answer only when 7B says uncertain.

That rule would have produced 76.9% strict accuracy while escalating 20.0% of examples. No new inference was required to calculate it.

This is a post-hoc hypothesis, not a tested live architecture. It still achieved only 58.3% hazard recall. It also says nothing yet about loading delays, keeping both models in memory, or whether the rule generalizes to an untouched dataset. Confidently wrong answers would still slip through.

Still, it gives me a more useful engineering direction than simply replacing every 7B call with 32B.

## What I would test before deploying alerts

Next I would use untouched real recordings focused on the confusing cases: sitting, kneeling, bed transitions, near-falls, occlusion, and ordinary interactions. I would compare eight versus sixteen frames, then evaluate a selective-escalation policy.

After that comes continuous causal replay: only show the model frames that would have been available at the time, and measure missed events, detection delay, and false alarms per hour. This experiment did not establish any of those deployment metrics. It also did not test electrical sparks or automatic contact with family members.

The current data have shared scenes and camera views, and some examples may have appeared in model pretraining. I am therefore reporting descriptive results, not statistical significance or clinical validation. Dataset imagery is not reproduced here; any future example frames need a separate reuse-rights check.

My conclusion is practical: choose models based on the mistakes you need to reduce. In this experiment, the larger model often made cleaner negative decisions, but that did not consistently make it a better hazard detector.

## Sources and reproducibility

{sources_text}
The accompanying report records the exact model revisions, software versions, prompt, sampling, exclusions, per-source scores, and raw predictions. This article describes an exploratory benchmark, not a validated safety product.
'''
(OUT/'Medium_Article_Draft.md').write_text(article)

# Publication-safe reproduction metadata, without user-specific absolute paths.
safe=dict(protocol);safe['models']={k:{kk:vv for kk,vv in v.items() if kk!='path'} for k,v in protocol['models'].items()}
safe['hardware']=hardware;safe['run_status']=state
(OUT/'reproducibility.json').write_text(json.dumps(safe,indent=2))
for src,dst in [('DATASET_CATALOG.csv','dataset_catalog.csv'),('manifests/catalogue_access_audit.json','catalogue_access_audit.json'),('manifests/expanded_exclusions.json','exclusions.json')]:
    (OUT/dst).write_bytes((ROOT/src).read_bytes())

# Exact chart, rendered as SVG: source-level strict accuracy only.
colors=['#087f8c','#7251b5','#c77c21']
svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="620" viewBox="0 0 1080 620">','<rect width="1080" height="620" fill="white"/>','<style>text{font-family:Arial,sans-serif;fill:#183044}</style>', '<text x="30" y="35" font-size="24" font-weight="bold">Strict accuracy by source</text>','<text x="30" y="58" font-size="13">Descriptive results; uncertain answers count as unsuccessful classifications.</text>']
for j,(n,color) in enumerate(zip(NAMES,colors)):
    svg.extend([f'<rect x="{30+j*210}" y="77" width="14" height="14" fill="{color}"/>',f'<text x="{50+j*210}" y="89" font-size="14">{NAMES[n]}</text>'])
for i,source in enumerate(sources):
    y=132+i*75;svg.append(f'<text x="30" y="{y+18}" font-size="14">{html.escape(source)}</text>')
    svg.append(f'<text x="30" y="{y+36}" font-size="12">n = {source_stats[source]["qwen7b"]["n"]}</text>')
    for j,(name,color) in enumerate(zip(NAMES,colors)):
        s=source_stats[source][name];value=s['correct']/s['n'];yy=y+j*19
        svg.extend([f'<rect x="220" y="{yy}" width="700" height="13" fill="#edf1f5"/>',f'<rect x="220" y="{yy}" width="{700*value:.2f}" height="13" fill="{color}"/>',f'<text x="935" y="{yy+12}" font-size="12">{value*100:.1f}%</text>'])
svg.append('</svg>');chart=''.join(svg);(OUT/'accuracy_by_source.svg').write_text(chart)

import markdown
css='body{font:16px/1.65 system-ui,sans-serif;color:#233546;background:#f1f5f8;margin:0}main{max-width:1050px;margin:35px auto;background:white;padding:55px;border-top:9px solid #087f8c}h1{font-size:38px;line-height:1.2}h2{color:#08717d;margin-top:36px}table{border-collapse:collapse;width:100%;font-size:14px;margin:22px 0}th{background:#16354b;color:white}th,td{padding:9px 11px;text-align:left;border-bottom:1px solid #dce5ea}tr:nth-child(even){background:#f4f7fa}svg{max-width:100%;height:auto}a{color:#087f8c}@media print{body{background:white}main{margin:0;padding:20px}h2{break-after:avoid}tr{break-inside:avoid}}'
(OUT/'Safety_Benchmark_Report.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><title>Local VLM Safety Benchmark</title><style>'+css+'</style><main>'+chart+markdown.markdown(report,extensions=['tables'])+'</main></html>')

def blocks(text):
    lines=text.splitlines();i=0
    while i<len(lines):
        line=lines[i]
        if not line.strip():i+=1;continue
        if line.startswith('|'):
            table=[]
            while i<len(lines) and lines[i].startswith('|'):
                cells=[x.strip() for x in lines[i].strip('|').split('|')]
                if not all(re.fullmatch('[-: ]+',x) for x in cells):table.append(cells)
                i+=1
            yield 'table',table;continue
        if line.startswith('#'):
            yield 'heading',(len(line)-len(line.lstrip('#')),line.lstrip('# '));i+=1;continue
        para=[line];i+=1
        while i<len(lines) and lines[i].strip() and not lines[i].startswith(('#','|','- ')):
            para.append(lines[i]);i+=1
        yield 'paragraph',' '.join(para)

from docx import Document
from docx.shared import Pt
for name,text in [('Medium_Article_Draft',article),('Safety_Benchmark_Report',report)]:
    doc=Document();doc.styles['Normal'].font.name='Calibri';doc.styles['Normal'].font.size=Pt(11)
    for kind,value in blocks(text):
        if kind=='heading':doc.add_heading(value[1],level=min(value[0],3))
        elif kind=='table':
            t=doc.add_table(rows=0,cols=len(value[0]));t.style='Light Shading Accent 1'
            for rr in value:
                for cell,s in zip(t.add_row().cells,rr):cell.text=s
        else:doc.add_paragraph(value)
    doc.save(OUT/(name+'.docx'))

from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
from reportlab.lib import colors as pc
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.enums import TA_LEFT
styles=getSampleStyleSheet();styles['BodyText'].fontSize=9;styles['BodyText'].leading=13
styles['Heading1'].textColor=pc.HexColor('#08717d')
story=[]
for kind,value in blocks(report):
    if kind=='heading':story.append(Paragraph(html.escape(value[1]),styles['Title' if value[0]==1 else 'Heading1']));story.append(Spacer(1,8))
    elif kind=='table':
        n=len(value[0]);widths=([100]+[(480-100)/(n-1)]*(n-1)) if n>1 else [480]
        cells=[[Paragraph(html.escape(c),styles['BodyText']) for c in rr] for rr in value]
        t=Table(cells,colWidths=widths,repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),pc.HexColor('#d9edf0')),('VALIGN',(0,0),(-1,-1),'TOP'),('BOTTOMPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7),('LINEBELOW',(0,0),(-1,-1),.3,pc.HexColor('#cbd5df'))]));story.append(t);story.append(Spacer(1,10))
    else:story.append(Paragraph(html.escape(value),styles['BodyText']));story.append(Spacer(1,7))
def footer(canvas,doc):
    canvas.setFillColor(pc.white);canvas.rect(0,0,595,842,fill=1,stroke=0)
    canvas.setFont('Helvetica',8);canvas.setFillColor(pc.HexColor('#536878'));canvas.drawString(42,25,'Local VLM Safety Benchmark | Exploratory results | October 24, 2026');canvas.drawRightString(552,25,str(doc.page))
SimpleDocTemplate(str(OUT/'Safety_Benchmark_Report.pdf'),pagesize=(595,842),leftMargin=42,rightMargin=42,topMargin=40,bottomMargin=45).build(story,onFirstPage=footer,onLaterPages=footer)

# Keep predictions for reproducibility, without bundling licensed source media.
with zipfile.ZipFile(OUT/'VLM_Benchmark_Publication_Package.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(OUT.iterdir()):
        if p.is_file() and p.suffix!='.zip':z.write(p,p.name)
    for name in NAMES:z.write(RESULTS/(name+'.jsonl'),'raw_results/'+name+'.jsonl')
print(json.dumps(dict(examples=len(manifest),evaluations=sum(map(len,data.values())),paired=dict(counts),files=[p.name for p in OUT.iterdir()]),indent=2))
