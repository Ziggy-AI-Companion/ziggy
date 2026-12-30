"""Time-marked contact sheets for manual onset intervals, without model outputs."""
from pathlib import Path
import json, math
import cv2
from PIL import Image,ImageDraw
HERE=Path(__file__).resolve().parent
out=HERE/'results'
for split, rows in json.loads((out/'protocol.json').read_text())['groups'].items():
    selected=[r for r in rows if r['category']=='fall']
    for k in range(0,len(selected),4):
        copy=selected[k:k+4]
        canvas=Image.new('RGB',(1170, len(copy)*145),'white')
        draw=ImageDraw.Draw(canvas)
        for j,r in enumerate(copy):
            cap=cv2.VideoCapture(str(HERE.parents[1]/'vlm/safety_benchmark'/r['path']))
            step=max(.25,math.ceil(r['seconds']/12*4)/4)
            y=j*145
            draw.text((0,y),r['id'],fill='black')
            for i in range(12):
                t=i*step
                if t>=r['seconds']:break
                cap.set(1,min(r['frames']-1,int(t*r['fps'])));ok,img=cap.read()
                if not ok:continue
                if r.get('source')=='URFD':img=img[:,img.shape[1]//2:]
                img=Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB));img.thumbnail((96,98))
                x=i*97;canvas.paste(img,(x,y+15));draw.text((x,y+112),f'{t:.2f}',fill='black')
            cap.release()
        canvas.save(out/f'onset-{split}-{k}.jpg',quality=91)
