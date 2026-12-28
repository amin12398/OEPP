# usage: crawl_gen.py COUNTRY input.json(list of {name,website,...}) rawdir out.json
import sys, re, json, os, hashlib, html
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse
import requests
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36","Accept-Language":"en-GB,en;q=0.9,ar;q=0.6,fr;q=0.6"}
C,INP,RAW,OUT=sys.argv[1:5]; os.makedirs(RAW,exist_ok=True)
PH={
 'AE':r'(?:(?:\+|00)\s?971[\s\-]?\(?0?\)?[\s\-]?(?:\d[\s\-]?){8,9}|\b0(?:5\d|[2-7]|9)[\s\-]?(?:\d[\s\-]?){7}|\b(?:800|600)[\s\-]?(?:\d[\s\-]?){5,7})',
 'SA':r'(?:(?:\+|00)\s?966[\s\-]?\(?0?\)?[\s\-]?(?:\d[\s\-]?){8,9}|\b0(?:5\d|1[1-7])[\s\-]?(?:\d[\s\-]?){6,7}|\b9200[\s\-]?(?:\d[\s\-]?){4,5}|\b920[\s\-]?(?:\d[\s\-]?){5,6}|\b800[\s\-]?(?:\d[\s\-]?){6,7})',
 'QA':r'(?:(?:\+|00)\s?974[\s\-]?(?:\d[\s\-]?){7,8})',
 'MA':r'(?:(?:\+|00)\s?212[\s\-]?\(?0?\)?[\s\-]?[5-7](?:[\s\.\-]?\d){8}|\b0[5-7](?:[\s\.\-]?\d){8})',
 'EG':r'(?:(?:\+|00)\s?20[\s\-]?\(?0?\)?[\s\-]?(?:1[0125]|2|3)(?:[\s\-]?\d){7,8}|\b01[0125](?:[\s\-]?\d){8}|\b0[23](?:[\s\-]?\d){7,8}|\b1\d{4}\b)',
 'BH':r'(?:(?:\+|00)\s?973[\s\-]?(?:\d[\s\-]?){7,8})','KW':r'(?:(?:\+|00)\s?965[\s\-]?(?:\d[\s\-]?){7,8})','OM':r'(?:(?:\+|00)\s?968[\s\-]?(?:\d[\s\-]?){7,8})'}
PHONE=re.compile(r'(?<![\d+])'+PH[C]+r'(?!\d)')
EMAIL=re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
BAD=('.png','.jpg','.gif','.webp','.svg','sentry','wixpress','example.com','domain.com','@2x','godaddy','yourname','email.com','.js','.css','yourdomain','sample','test@','user@','name@','mysite','site.com','company.com','w3.org')
CONTACT=re.compile(r'contact|tawasol|تواصل|اتصل|nous-contacter|contactez|about|من-نحن|qui-sommes|a-propos|%d8%aa%d9%88%d8%a7%d8%b5%d9%84|%d8%a7%d8%aa%d8%b5%d9%84',re.I)
def get(u):
    try:
        r=requests.get(u,headers=UA,timeout=25,allow_redirects=True,verify='/root/.ccr/ca-bundle.crt')
        r.encoding=r.apparent_encoding if not r.encoding or r.encoding.lower()=='iso-8859-1' else r.encoding
        return r.status_code,r.url,r.text
    except Exception as e: return None,u,str(e)[:200]
def text_of(h):
    h=re.sub(r'(?is)<(script|style|noscript).*?</\1>',' ',h); return re.sub(r'\s+',' ',html.unescape(re.sub(r'(?s)<[^>]+>',' ',h)))
def analyse(o):
    url=o['website'].strip()
    if not url.startswith('http'): url='https://'+url.lstrip('/')
    rec=dict(o); rec['input_url']=url
    st,final,h=get(url)
    if (st is None or st>=400) and url.startswith('https://'):
        st,final,h=get('http://'+url[8:])
    rec['status']=st; rec['final_url']=final
    if st is None or st>=400 or len(h)<500: rec['error']=h[:150] if st is None else f'HTTP {st}'; return rec
    fn=hashlib.md5(url.encode()).hexdigest()[:10]; rec['fn']=fn
    open(os.path.join(RAW,fn+'_home.html'),'w').write(h)
    pages={final:h}; host=urlparse(final).netloc.replace('www.','')
    cl=[]
    for l in re.findall(r'href=["\']([^"\'#]+)["\']',h,re.I):
        if l.lower().startswith(('mailto','tel','javascript','whatsapp')): continue
        if CONTACT.search(l):
            f=urljoin(final,l)
            if urlparse(f).netloc.replace('www.','')==host and f not in cl and f.rstrip('/')!=final.rstrip('/'): cl.append(f)
    cl.sort(key=lambda x:(0 if re.search(r'contact|تواصل|اتصل|tawasol|%d8%aa%d9%88',x,re.I) else 1))
    rec['contact_links']=cl[:6]
    for c in cl[:3]:
        s2,f2,h2=get(c)
        if s2 and s2<400 and len(h2)>300:
            pages[f2]=h2; open(os.path.join(RAW,fn+'_'+hashlib.md5(c.encode()).hexdigest()[:6]+'.html'),'w').write(h2)
    per={}
    for u,ph in pages.items():
        t=text_of(ph)
        tels=sorted(set(html.unescape(x).replace('tel:','').strip() for x in re.findall(r'href=["\']tel:([^"\']+)',ph,re.I)))
        wa=sorted(set(re.findall(r'(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp\.com/send/\?phone=)\+?(\d{8,15})',ph)))
        tp=sorted(set(m.group(0).strip() for m in PHONE.finditer(t)))[:10]
        mails=set(html.unescape(x) for x in re.findall(r'mailto:([^"\'?<>\s]+)',ph,re.I))
        dec=set()
        for c in re.findall(r'data-cfemail="([0-9a-f]+)"',ph):
            k=int(c[:2],16); dec.add(''.join(chr(int(c[i:i+2],16)^k) for i in range(2,len(c),2)))
        em=sorted(set(e.strip().strip('.').lower() for e in (mails|set(EMAIL.findall(t))|dec) if not any(b in e.lower() for b in BAD)))
        per[u]=dict(tel=tels,wa=wa,ph=tp,em=em,text=t[:200000])
    rec['pages']=per
    rec['title']=html.unescape((re.search(r'(?is)<title[^>]*>(.*?)</title>',h) or [None,''])[1].strip())[:150]
    rec['desc']=html.unescape((re.search(r'(?is)<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)',h) or [None,''])[1])[:300]
    allh=' '.join(pages.values())
    rec['linkedin']=sorted(set(re.findall(r'https?://(?:[a-z]+\.)?linkedin\.com/company/[^"\'\s<>?]+',allh,re.I)))[:3]
    return rec
items=json.load(open(INP))
with ThreadPoolExecutor(16) as ex: out=list(ex.map(analyse,items))
json.dump(out,open(OUT,'w'),ensure_ascii=False)
print('done',len(out),sum(1 for o in out if 'error' in o),'errors')
