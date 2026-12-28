import json,re,sys,html
from urllib.parse import urlparse
CC={'SA':'966','QA':'974','MA':'212','EG':'20','BH':'973','KW':'965','OM':'968','AE':'971'}
ROLE=r'^(info|contact|contacts|sales|hello|hi|enquir\w*|inquir\w*|admin|office|support|marketing|leasing|lettings|rent\w*|care|cs|customer\w*|team|mail|invest\w*|reservations?|booking\w*|property|properties|realestate|realty|agence|accueil|direction|commercial|vente\w*|location|gestion|immo\w*|service\w*|clients?|crm|connect|ask|general|main|business|bd|brokerage|broker|secretariat|reception|front\w*|operations|ops|welcome|request|requests|leads?|listings?)$'
FREE=r'@(gmail|googlemail|yahoo|hotmail|outlook|live|aol|icloud|menara)\.'
WANT=r'real.?estate|realt|propert|immobili|immo\b|agence|estate|brokerage|broker|عقار|عقارات|leasing|lettings|location|vente|achat|syndic|gestion locative|riad|villa|apartment|appartement|homes|housing|إيجار|تسويق عقاري|وساطة'
BADNAME=r'promoteur|promotion immobili|developments?\b|developer|expert assermenté|expert immobilier|plateforme|platform|portail|production|tailoring|menuiser|rénov|renov|travaux|construct|contracting|architect|interior|décor|decor|design studio|hotel|hôtel|bank|banque|insurance|assurance|avocat|law firm|cleaning|nettoyage|plomb|électric|electric|carrelage|peinture|furniture|meuble|cuisine|kitchen|parquet|aluminium|matériaux|materials|transport|demenag|déménag|school|école|clinic|travel|voyage|car rental|voiture|software|digital agency|marketing agency|seo|web agency|printing|security|sécurité'
PORTAL=r'mubawab|avito|sarouty|yakeey|agenz\.ma|propertyfinder|bayut|dubizzle|aqarmap|nawy\.com|olx|haraj|aqar\.fm|wasalt|booking\.com|airbnb'
def norm_phone(x,c):
    d=re.sub(r'\D','',html.unescape(x).replace('%20','').replace('%2B','+'))
    cc=CC[c]
    if d.startswith('00'): d=d[2:]
    if d.startswith(cc+'0'): d=cc+d[len(cc)+1:]
    if not d.startswith(cc):
        if d.startswith('0'): d=cc+d[1:]
        elif c in('SA',) and re.match(r'^(9200|920|800)\d+$',d): return d
        elif c=='EG' and re.match(r'^1\d{4}$',d): return d
        elif c in('QA','BH','KW','OM') and len(d)==8: d=cc+d
        elif c=='AE' and re.match(r'^(600|800)\d+$',d): return d
        else: return None
    n=len(d)-len(cc)
    ok={'SA':(8,9),'QA':(8,8),'MA':(9,9),'EG':(8,10),'BH':(8,8),'KW':(8,8),'OM':(8,8),'AE':(8,9)}[c]
    return '+'+d if ok[0]<=n<=ok[1] else None
def fmt(p):
    return p
def pick(o,c):
    host=urlparse(o['final_url']).netloc.lower().replace('www.','')
    brand=host.split('.')[0]
    ems=[];phs=[]
    for u,p in o['pages'].items():
        for e in p['em']:
            e=e.strip('\\').strip().lower()
            if '@' not in e or len(e)>60 or e.count('@')!=1: continue
            ems.append((e,u))
        for x in p['tel']+p['wa']+p['ph']:
            n=norm_phone(x,c)
            if n and not re.search(r'(\d)\1{5,}',n) and not re.search(r'123456|000000',n): phs.append((n,u))
    best=None
    for e,u in ems:
        loc,dom=e.split('@'); dom=dom.lower()
        same = dom.replace('www.','')==host or dom.split('.')[0]==brand or brand in dom or dom.split('.')[0] in host
        role = bool(re.match(ROLE,loc)) or loc==brand or loc in brand
        free = bool(re.search(FREE,e))
        if re.search(r'noreply|no-reply|wordpress|webmaster|privacy|abuse|postmaster|dpo|gdpr|jobs|career|hr@|recrut|cv@',e): continue
        score = (3 if (same and role) else 2 if (free and role) else 0)
        if free and not role and loc.replace('.','').replace('_','').isalpha() and (brand[:5] in loc or any(w in loc for w in ['immo','realestate','propert','estate','realty','agence','aqar'])): score=2
        if score==0: continue
        if not same and not free: continue
        if not best or score>best[0]: best=(score,e,u,free,same)
    ph=phs[0] if phs else None
    return best,ph
def feats(o):
    raw=' '.join(p['text'] for p in o['pages'].values()).lower()
    return raw
def main(c,files,out):
    leads=[];seen=set()
    for f in files:
        for o in json.load(open(f)):
            if 'error' in o or 'pages' not in o: continue
            host=urlparse(o['final_url']).netloc.lower().replace('www.','')
            if not host or host in seen or re.search(PORTAL,host): continue
            name=html.unescape(o.get('name','')).strip()
            if len(name)<3 or not re.search(r'[A-Za-z\u0600-\u06FF]{3}',name): name=re.split(r'\s[|\-–—:]\s',o.get('title',''))[0].strip()
            blob=(name+' '+o.get('title','')+' '+o.get('desc','')+' '+' '.join(p['text'][:3000] for p in o['pages'].values())).lower()
            if re.search(BADNAME,name.lower()) or re.search(BADNAME,(o.get('title','')).lower()): continue
            if not re.search(WANT,blob): continue
            best,ph=pick(o,c)
            if not best or not ph: continue
            seen.add(host)
            leads.append(dict(o,email=best[1],email_src=best[2],email_free=best[3],email_score=best[0],phone=ph[0],phone_src=ph[1],host=host))
    json.dump(leads,open(out,'w'),ensure_ascii=False)
    print(c,'leads',len(leads))
if __name__=='__main__': main(sys.argv[1],sys.argv[3:],sys.argv[2])
