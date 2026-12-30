"""Test the local page reader on generated letters. No resident data or camera.

Run from the private repository with vlm/.venv/bin/python on macOS.
The --previous option runs the former single-frame decoder. Use --raw-pair
to compare the original two-view reader without perspective correction. Supply --width 1280 to simulate a smaller camera.
"""
import argparse
import io
from pathlib import Path
import sys
import time
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'vlm'))
import document_reading as doc

lines=['Community library','Please return your books','on Friday, May 16.','Thank you for visiting.']
conditions=[(30,240,0,0),(21,190,.3,0),(18,125,.6,2),(14,170,.7,0),
            (12,160,.6,0),(15,90,1,3),(12,115,2,0)]


def example(pixels, light, blur, angle=0):
    im=Image.new('RGB',(1920,1080),(42,42,48))
    w,h=int(pixels*16),int(pixels*19)
    paper=Image.new('RGB',(w,h),(light,light,light))
    draw=ImageDraw.Draw(paper)
    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',pixels)
    for n,line in enumerate(lines):draw.text((pixels*(1.5 if n else 2),pixels*(2+2*n)),line,(21,21,21),font)
    paper=paper.rotate(angle,expand=True,fillcolor=(42,42,48))
    im.paste(paper,((1920-paper.width)//2,(1080-paper.height)//2))
    if blur:im=im.filter(ImageFilter.GaussianBlur(blur))
    return im


def sent(image,width,q):
    im=image.copy();im.thumbnail((width,width))
    b=io.BytesIO();im.save(b,format='JPEG',quality=q)
    return Image.open(io.BytesIO(b.getvalue())).convert('RGB')


def evaluate(width,previous,raw_pair=False):
    if not previous and not doc.warm_up():
        raise RuntimeError('Local reader did not initialize')
    counts={'exact':0,'withheld':0,'incorrect':0}
    for pixels,light,blur,angle in conditions:
        pair=[sent(example(pixels,light,blur,angle+offset),min(width,1280) if previous else width,
                   82 if previous else 94) for offset in (0,.24)]
        start=time.monotonic()
        if previous:
            status,text=doc.response('readable',doc.read(pair[0],'en_US'),'en_US')
            issue='single'
        else:
            result=doc.verify_page(pair,'en_US') if raw_pair else doc.read_pair(pair,'en_US')[0]
            status,text,issue=result['status'],result['text'],result['issue']
        label=('withheld' if status!='readable' else
               'exact' if ' '.join(lines) in text else 'incorrect')
        counts[label]+=1
        print((pixels,light,blur,angle),issue,label,round(time.monotonic()-start,3))
    print(counts)
    return counts


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    variant=parser.add_mutually_exclusive_group()
    variant.add_argument('--previous',action='store_true')
    variant.add_argument('--raw-pair',action='store_true')
    parser.add_argument('--width',type=int,choices=(960,1280,1920),default=1920)
    args=parser.parse_args()
    results=evaluate(args.width,args.previous,args.raw_pair)
    raise SystemExit(int(bool(results['incorrect'])))
