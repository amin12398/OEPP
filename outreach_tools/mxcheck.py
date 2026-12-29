import json,requests,sys
from concurrent.futures import ThreadPoolExecutor
B='/tmp/claude-0/s/530048230042/scratchpad/wave/'
q=json.load(open(B+'queue.json'))
FREE={'gmail.com','yahoo.fr','yahoo.com','hotmail.com','hotmail.fr','outlook.com','outlook.fr','live.com','menara.ma','icloud.com','gmail.fr'}
doms=sorted({r['email'].split('@')[1].lower() for r in q if not r.get('sent')}-FREE)
def mx(d):
    for url in ('https://dns.google/resolve','https://cloudflare-dns.com/dns-query'):
        try:
            j=requests.get(url,params={'name':d,'type':'MX'},headers={'accept':'application/dns-json'},timeout=15,verify='/root/.ccr/ca-bundle.crt').json()
            st=j.get('Status'); ans=[a['data'] for a in j.get('Answer',[]) if a.get('type')==15]
            if st==3: return d,'NXDOMAIN',[]
            hosts=[a.split()[-1].rstrip('.') for a in ans]
            hosts=[h for h in hosts if h]
            return d,('OK' if hosts else 'NO_MX'),hosts
        except Exception as e: err=str(e)
    return d,'ERR',[err]
with ThreadPoolExecutor(20) as ex: res=list(ex.map(mx,doms))
out={d:(s,h) for d,s,h in res}
json.dump(out,open(B+'mx.json','w'))
from collections import Counter
print(len(doms),Counter(s for s,_ in out.values()))
for r in q:
    if r.get('sent'): continue
    d=r['email'].split('@')[1].lower()
    if d in out and out[d][0]!='OK': print(r['qid'],r['batch'][:5],r['email'],out[d][0])
