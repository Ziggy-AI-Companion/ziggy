"""Bounded read-only observation of the real app, never a camera or microphone client."""
import argparse,json,time,urllib.request,urllib.error,os
from pathlib import Path
D=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8767);p.add_argument('--minutes',type=int,default=20);a=p.parse_args()
    dest=D/'sessions';dest.mkdir(mode=0o700,exist_ok=True);f=dest/(time.strftime('%Y%m%d-%H%M%S')+'.jsonl')
    start=time.time();last=None
    with f.open('x') as out:
        os.chmod(f,0o600)
        while time.time()-start<60*a.minutes:
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{a.port}/api/safety',timeout=1) as response:d=json.load(response)
                i=d.get('incident') or {};r=d.get('last_assessment') or {}
                row={'monitoring':d['enabled'],'health':d['health'],'review':d.get('last_review'),'observed_through':r.get('observed_through'),'observation':r.get('observation'),'verdict':r.get('verdict'),'evidence':r.get('evidence'),'incident':i.get('id'),'state':i.get('state'),'reason':i.get('reason'),'awaiting_reply':i.get('awaiting_response')}
            except (ValueError,OSError) as e:row={'status':'waiting for live server','port':a.port}
            if row!=last:
                out.write(json.dumps({'at':time.time(),**row})+'\n');out.flush();last=row
            time.sleep(.5)
        out.write(json.dumps({'at':time.time(),'status':'observation window ended'})+'\n')
if __name__=='__main__':main()
