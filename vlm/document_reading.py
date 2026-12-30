"""Apple Vision OCR for reading exact text. Only the executable is cached."""
import hashlib
import io
import re
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from statistics import median
import unicodedata

BUILD_LOCK = threading.Lock()
SOURCE = Path(__file__).with_name('read_document.swift')


def executable():
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:20]
    folder = Path.home()/'Library/Caches/ZiggyCompanion'
    target = folder/('read-document-'+digest)
    with BUILD_LOCK:
        if not target.exists():
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                built=Path(tmp)/'reader'
                subprocess.run(['/usr/bin/swiftc','-O',str(SOURCE),'-o',str(built)],
                               check=True, timeout=60, stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                os.replace(built,target)
    return target


def read(image, locale, *, timeout=5, fast=False):
    buffer=io.BytesIO()
    image.save(buffer,format='PNG')
    try:
        args=[str(executable()),locale.replace('_','-')]
        if fast:
            args.append('--fast-print')
        result=subprocess.run(args,input=buffer.getvalue(),
                              capture_output=True,check=True,timeout=timeout)
        return json.loads(result.stdout)
    except (OSError,subprocess.SubprocessError,ValueError):
        return None


def warm_up():
    """Compile and initialize Vision on an in-memory sample, never a camera image."""
    from PIL import Image, ImageDraw
    sample=Image.new('RGB',(600,300),'white')
    ImageDraw.Draw(sample).text((100,115),'Library reading room',fill='black',font_size=30)
    return bool(read(sample,'en_US',timeout=100))


def _page_quality(image, rows):
    """Use the printed regions, so a dark wall cannot make a lit page look dim."""
    import cv2
    import numpy as np
    if rows is None:return 'unavailable'
    if not rows:return 'no_text'
    pixels=np.asarray(image.convert('L'))
    h,w=pixels.shape
    contrast,sharpness,heights=[],[],[]
    for r in rows:
        if min(r['x'],r['y'],1-r['right'],1-r['top'])<.025:
            return 'clipped'
        box=pixels[int((1-r['top'])*h):int((1-r['y'])*h),int(r['x']*w):int(r['right']*w)]
        if not box.size:continue
        lo,hi=np.percentile(box,[5,95])
        heights.append(box.shape[0])
        contrast.append(hi-lo)
        sharpness.append(cv2.Laplacian(box,cv2.CV_32F).std()/max(hi-lo,1))
    if not heights or median(heights)<14:return 'small'
    if median(sharpness)<.13:return 'blur'
    if median(contrast)<40:return 'dim'
    return 'clear'


def guidance(issue, locale):
    tips={
        'no_text':('Hold the writing toward my eyes, in the middle of the camera view.',
                   'Pon la página frente a mis ojos, con el texto hacia mí.',
                   'लिखा हुआ हिस्सा मेरी आँखों के सामने रखें।'),
        'small':('Bring the page a little closer to my eyes.',
                 'Acerca un poco más la página a mis ojos.', 'पन्ना मेरी आँखों के थोड़ा पास लाएँ।'),
        'dim':('Please shine a little more light on the writing.',
               'Ilumina un poco más el texto.', 'कृपया लिखावट पर थोड़ी और रोशनी डालें।'),
        'blur':('Please hold the page still for a moment.',
                'Mantén la página quieta un momento.', 'पन्ना कुछ पल स्थिर रखें।'),
        'clipped':('Move the page back a little so I can see the edges.',
                   'Aleja un poco la página para ver los bordes.', 'किनारे दिखाने के लिए पन्ना थोड़ा पीछे करें।'),
        'unstable':('I couldn’t read that reliably. Hold the page still and a little closer.',
                    'No pude leer con claridad. Acerca la página y mantenla quieta.',
                    'मैं साफ़ नहीं पढ़ पाई। पन्ना थोड़ा पास लाकर स्थिर रखें।'),
        'unavailable':('The page reader is not ready. Please ask me to read it again in a moment.',
                       'El lector aún no está listo. Inténtalo de nuevo en un momento.',
                       'पन्ना पढ़ने की सुविधा अभी तैयार नहीं है। कृपया थोड़ी देर बाद फिर कहें।')}
    return tips[issue][{'es':1,'hi':2}.get(locale.replace('-','_').split('_')[0],0)]


def at_edge(row):
    return min(row['x'], row['y'], 1-row['right'], 1-row['top']) < .025


def agreed_excerpt(left, right, locale):
    """Align whole lines, then quote a single contiguous run seen in both views."""
    from difflib import SequenceMatcher
    if min(len(left),len(right))<4:
        return None

    def key(row):
        return ' '.join(unicodedata.normalize('NFC', row['text']).split())

    # A missing line in one view must not invalidate everything below it.
    # Never stitch across an OCR difference, changed digit or cropped edge.
    groups=SequenceMatcher(None,list(map(key,left)),list(map(key,right)),autojunk=False)
    runs=[]
    matched=0
    for i,j,length in groups.get_matching_blocks():
        block=[]
        for n in range(length):
            a,b=left[i+n],right[j+n]
            line=key(a)
            if (not line or at_edge(a) or at_edge(b)
                    or max(abs(a[k]-b[k]) for k in ('x','y','right','top'))>.07):
                block=[]
                continue
            if not block:
                runs.append(block)
            block.append(line)
            matched+=1

    best=''
    for run in runs:
        words=[]
        for line in run:
            if len(' '.join(words+[line]))>700:
                break
            words.append(line)
        text=' '.join(words)
        if len(words)<2 or len(text)<24:
            continue
        # Short notes need broad agreement. A dense page may have many
        # other uncertain lines, so require a substantial intact passage.
        if matched<.75*max(len(left),len(right)) and (len(words)<3 or len(text)<90):
            continue
        if len(text)>len(best):
            best=text
    if not best:
        return None
    prefix={'es':'Solo pude confirmar esta parte', 'hi':'मैं केवल यह हिस्सा पढ़ पाई'}.get(
            locale.split('_')[0],'I could only verify this part')
    return prefix+' “'+best+'”'


def verify_page(images, locale, *, corrected=False):
    """Require matching text across fresh views. Never guess a changed digit."""
    if len(images)!=2:raise ValueError('Two views required')
    readings=[]
    clipped=False
    for image in images:
        lines=read(image,locale)
        # Magnification spreads one stroke over several pixels. Inspect
        # sharpness on a smaller copy without modifying the OCR input or
        # reducing minimum text size for the original camera frames.
        quality_lines=lines
        if lines and any(at_edge(row) for row in lines):
            clipped=True
            # Preserve line indices for alignment, but ignore edge fragments
            # when measuring whether the interior text is legible.
            quality_lines=[row for row in lines if not at_edge(row)]
            if len(quality_lines)<3:
                return {'status':'partial','issue':'clipped','text':guidance('clipped',locale)}
        issue=_page_quality(image,quality_lines)
        if corrected and issue=='blur':
            from PIL import Image
            reduced=image.resize((round(image.width*.65),round(image.height*.65)),
                                 Image.Resampling.LANCZOS)
            issue=_page_quality(reduced,quality_lines)
        if issue!='clear':
            return {'status':'partial','issue':issue,'text':guidance(issue,locale)}
        readings.append(lines)
    def canonical(rows):
        words=' '.join(row['text'] for row in rows)
        return ' '.join(unicodedata.normalize('NFC',words).split())
    if clipped or not canonical(readings[0]) or canonical(readings[0])!=canonical(readings[1]):
        issue='clipped' if clipped else 'unstable'
        result={'status':'partial','issue':issue,'text':guidance(issue,locale)}
        excerpt=agreed_excerpt(*readings,locale)
        if excerpt:result['excerpt']=excerpt
        return result
    status,text=response('readable',readings[1],locale)
    return {'status':status,'issue':'clear','text':text}



def page_view(image):
    """Rectify an isolated, fully visible sheet. Never crop through a frame edge."""
    import cv2
    import numpy as np
    from PIL import Image
    rgb=np.asarray(image.convert('RGB'))
    h,w=rgb.shape[:2]
    if min(h,w)<240:
        return None
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    smooth=cv2.GaussianBlur(gray,(5,5),1)
    _,light=cv2.threshold(smooth,0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU)
    edges=cv2.Canny(smooth,30,90)
    best=None
    score=0
    for mask in (light,edges):
        closed=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
        contours,_=cv2.findContours(closed,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:12]:
            area=cv2.contourArea(contour)
            if area<.018*w*h:break
            poly=cv2.approxPolyDP(contour,.025*cv2.arcLength(contour,True),True)
            if len(poly)!=4 or not cv2.isContourConvex(poly):continue
            pts=poly[:,0].astype('float32')
            if ((pts<6).any() or (pts[:,0]>=w-6).any() or (pts[:,1]>=h-6).any() or
                    cv2.pointPolygonTest(poly,(w*.5,h*.5),False)<0):continue
            sums=pts.sum(axis=1)
            diff=pts[:,0]-pts[:,1]
            order=[sums.argmin(),diff.argmax(),sums.argmax(),diff.argmin()]
            if len(set(order))!=4:continue
            pts=pts[order]
            lengths=np.linalg.norm(pts-np.roll(pts,1,axis=0),axis=1)
            height,width=max(lengths[::2]),max(lengths[1::2])
            if (min(width,height)<120 or not .38<width/height<2.4 or
                    area<.48*width*height or area<score):continue
            best=(pts,width,height)
            score=area
    if best is None:return None
    points,width,height=best
    # Keep the whole sheet, including the margins.
    factor=min(3.,max(1.,1100/max(height,width)))
    width,height=round(width*factor),round(height*factor)
    dest=np.float32([[0,0],[width-1,0],[width-1,height-1],[0,height-1]])
    warp=cv2.getPerspectiveTransform(points,dest)
    page=cv2.warpPerspective(gray,warp,(width,height),flags=cv2.INTER_CUBIC)
    # Reject a featureless wall. Avoid turning a thin border into letters.
    center=page[height//16:-height//16,width//16:-width//16]
    low,high=np.percentile(center,[.6,97])
    if high-low<24 or np.mean(center>high-35)<.4:return None
    scaled=np.clip((page.astype('float32')-low)*255/(high-low),0,255).astype('uint8')
    return Image.fromarray(scaled).convert('RGB')


def _same_line(row, other):
    """Match text at the same location after scaling one picture, preserving numbers."""
    def key(s):
        return ' '.join(unicodedata.normalize('NFC',s).casefold().split()).rstrip('.')
    # Avoid matching a repeated phrase elsewhere on the page.
    height=max(row['top']-row['y'],.01)
    return (abs(row['x']-other['x'])<.05
            and abs((row['top']+row['y'])-(other['top']+other['y']))<height
            and key(row['text'])==key(other['text']))


def _rescale(view, scale):
    from PIL import Image
    scale=min(scale,2600/max(view.size))
    return view.resize(tuple(max(1,round(dim*scale)) for dim in view.size),Image.Resampling.LANCZOS)


def _print_rows(view, locale, rectified):
    """Bound the accurate engine. The fast engine can run while macOS prepares it."""
    rows=read(view,locale,timeout=1.6)
    quick=rows is None
    if quick:
        rows=read(view,locale,timeout=1,fast=True)
    quality=_page_quality(view,rows)
    if not rows:
        return rows,quality,quick
    # Enlarging an angled sheet during perspective correction spreads ink
    # across several pixels. Measure sharpness at a second scale.
    if rectified and quality=='blur':
        reduced=_rescale(view,.62)
        if _page_quality(reduced,rows)=='clear':
            quality='clear'
            # A normal scale often separates neighbouring letters better.
            if not quick:
                normal=read(reduced,locale,timeout=1.1)
                if normal and len(normal)>=len(rows):
                    view,rows=reduced,normal
    if quality in ('small','dim','blur'):
        return [],quality,quick
    weak=quick or quality=='clipped' or (rectified and max(view.size)<600)
    if weak or any(re.search(r'\d',row['text']) for row in rows):
        alternate=read(_rescale(view,1.45),locale,timeout=1.3,fast=quick) or []
        if weak:
            alternate+=read(_rescale(view,1.95),locale,timeout=1,fast=quick) or []
        # If an amount, date or a lower-quality line is ambiguous, omit
        # just that line. Clear surrounding text still reaches the listener.
        for row in rows:
            if weak or re.search(r'\d',row['text']):
                row['agrees']=any(_same_line(row,other) for other in alternate)
        if not quick and any(not row.get('agrees',True) and re.search(r'\d',row['text']) for row in rows):
            # Punctuation can vary at one scale. Use another rendering of
            # the same pixels, never a model's guess about a date.
            extra=read(_rescale(view,.85),locale,timeout=1.) or []
            for row in rows:
                if not row.get('agrees',True):
                    row['agrees']=any(_same_line(row,other) for other in extra)
    return rows,quality,quick


def read_snapshot(image, locale):
    """Read one still with Apple Vision. Never merge text from different instants."""
    from PIL import ImageOps
    page=page_view(image)
    view=ImageOps.expand(page,border=40,fill='white') if page is not None else image
    rows,issue,quick=_print_rows(view,locale,page is not None)
    if not rows and page is None and issue=='small':
        rows,issue,quick=_print_rows(_rescale(view,2),locale,False)
    if not rows:
        return dict(issue=issue,status='not_seen',text=guidance(issue,locale),lines=0,quick=quick)

    # Speak only intact lines. Mark gaps instead of joining fragments.
    es=locale.startswith('es')
    lines=[]
    incomplete=quick
    gap=False
    count=0
    length=0
    for row in rows:
        text=' '.join(row['text'].split())
        cutoff=.50 if quick else (.90 if any(c.isdigit() for c in text) else .75)
        if at_edge(row) or not row.get('agrees',True) or row.get('confidence',0)<cutoff or not text:
            incomplete=gap=True
            continue
        if length+len(text)>3200:
            incomplete=True
            break
        if gap and lines:
            lines.append('…')
        gap=False
        lines.append(text)
        length+=len(text)
        count+=1
    if not count:
        reason=issue if issue!='clear' else 'unstable'
        return dict(issue=reason,status='partial',text=guidance(reason,locale),lines=0,quick=quick)
    if incomplete or issue!='clear':
        intro='Solo pude leer estas partes.' if es else 'I could only read these parts.'
        status,issue='partial','excerpt'
    else:
        intro='Esto dice.' if es else 'Here’s what I can read.'
        status='readable'
    return dict(status=status,issue=issue,text=intro+' '+' '.join(lines),lines=count,quick=quick)


def read_pair(images, locale):
    """Return a verified partial passage separately from a complete reading."""
    result,views=_read_views(images,locale)
    if result.get('excerpt') and os.environ.get('NATIVE_ZIGGY')=='1':
        # Surface a verified passage on intermediate attempts as well. The
        # reader can keep it in memory while it looks for a full-page match.
        result={**result, 'issue':'excerpt', 'text':result['excerpt']}
    return result,views


def _read_views(images, locale):
    """Try the original pixels first, then an independent corrected pair."""
    original=verify_page(images,locale)
    if original['status']=='readable' or original['issue']=='unavailable':
        return original,None
    if original['issue']=='small':
        # A complete page in a wide camera view can have legible but short
        # lines. Magnify both frames separately and keep strict OCR agreement.
        from PIL import Image, ImageFilter
        enlarged=[]
        for im in images:
            factor=min(2.0,3000/max(im.size))
            if factor<1.25:
                break
            resized=im.resize(tuple(round(n*factor) for n in im.size),Image.Resampling.LANCZOS)
            enlarged.append(resized.filter(ImageFilter.UnsharpMask(radius=1.2,percent=115,threshold=3)))
        if len(enlarged)==2:
            zoom=verify_page(enlarged,locale,corrected=True)
            if zoom['status']=='readable':
                return {**zoom,'issue':'magnified'},enlarged
            if zoom.get('excerpt'):
                original=zoom
    pages=[page_view(image) for image in images]
    if not all(pages):return original,None
    result=verify_page(pages,locale,corrected=True)
    if result['status']=='readable':
        return {**result,'issue':'rectified'},pages
    if len(original.get('excerpt',''))>len(result.get('excerpt','')):
        return original,pages
    if result.get('excerpt') or result['issue'] in ('blur','small','unstable'):
        return result,pages
    return original,pages


def person_targets(image):
    """Local, anonymous face and torso locations. A detector failure supplies no motor target."""
    image.thumbnail((384, 384))
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG')
    try:
        result = subprocess.run([str(executable()), '--person-targets'], input=buffer.getvalue(),
                                capture_output=True, check=True, timeout=2)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def single_face_center(image):
    """Normalized position from the upper left, only when one clear face is visible."""
    image.thumbnail((384, 384))
    buffer=io.BytesIO()
    image.save(buffer, format='JPEG')
    try:
        result=subprocess.run([str(executable()), '--speaker-position'], input=buffer.getvalue(),
                              capture_output=True, check=True, timeout=2)
        centers=json.loads(result.stdout)
        if len(centers)==1 and len(centers[0])==2 and all(0 <= v <= 1 for v in centers[0]):
            return centers[0]
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        pass
    return None


def single_face_position(image):
    center = single_face_center(image)
    return center[0] if center else None


def response(status, lines, locale):
    prompts={
        'en':('I can read','Please show the whole page, including its edges.',
              'Hold the page still, a little closer to the camera. I couldn’t verify the lettering.'),
        'es':('Puedo leer','Muestra la página completa, incluidos los bordes.',
              'Acerca un poco la página y mantenla quieta. No pude verificar las letras.'),
        'hi':('मैं यह पढ़ पा रही हूँ','कृपया पन्ने के चारों किनारे दिखाएँ।',
              'पन्ना थोड़ा पास लाकर स्थिर रखें। अक्षर साफ़ नहीं पढ़ पाए।')}
    intro,edges,closer=prompts.get(locale.split('_')[0],prompts['en'])
    if not lines:
        return 'partial',closer
    clipped=any(min(r['x'],r['y'],1-r['right'],1-r['top'])<.025 for r in lines)
    # A well-formed OCR word can still be half a deadline cut off by the frame.
    if clipped or status=='partial':
        return 'partial',edges
    excerpt=' '.join(r['text'] for r in lines)
    if len(excerpt)>780:
        excerpt=excerpt[:780].rsplit(' ',1)[0]+'…'
    answer=intro+' “'+excerpt+'”'
    if re.search(r'\b(?:IRS|Internal Revenue Service)\b',excerpt,re.I):
        guide={'en':'You can ask your tax accountant to help you respond.',
               'es':'Puedes pedirle a tu asesor fiscal que te ayude a responder.',
               'hi':'जवाब देने में मदद के लिए आप अपने कर सलाहकार से बात कर सकते हैं।'}
        answer+=' '+guide.get(locale.split('_')[0],guide['en'])
    return 'readable',answer
