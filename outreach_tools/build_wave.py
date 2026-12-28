import json,re,sys,os,html,collections
from urllib.parse import urlparse
sys.path.insert(0,os.path.dirname(__file__))
from feat2 import feats
import mail
B='/tmp/claude-0/s/530048230042/scratchpad/'
CFG=[('Morocco','MA','ma','fr'),('Egypt','EG','eg','en'),('UAE','AE','ae2','en'),('Bahrain','BH','bh','en'),('Saudi Arabia','SA','sa','en'),('Qatar','QA','qa','en'),('Kuwait','KW','kw','en'),('Oman','OM','om','en')]
CITIES={'MA':['Casablanca','Marrakech','Rabat','Tanger','Agadir','Fès','Kénitra','Mohammedia','El Jadida','Témara','Meknès','Oujda','Essaouira','Tétouan','Salé','Bouskoura','Dar Bouazza','Martil','Saïdia','Bouznika','Ifrane','Taghazout','Safi','Nador','Larache','Asilah','Beni Mellal','Settat','Berrechid','Khouribga'],
 'EG':['New Cairo','Sheikh Zayed','6th of October','North Coast','Hurghada','El Gouna','Sharm El Sheikh','Alexandria','Maadi','Madinaty','Ain Sokhna','New Capital','Zamalek','Giza','Cairo'],
 'AE':['Abu Dhabi','Sharjah','Ajman','Ras Al Khaimah','Umm Al Quwain','Fujairah','Al Ain','Dubai'],'QA':['Doha','Lusail','The Pearl'],'KW':['Salmiya','Kuwait City','Kuwait'],
 'BH':['Manama','Seef','Juffair','Amwaj','Bahrain'],'SA':['Riyadh','Jeddah','Dammam','Al Khobar','Khobar','Makkah','Madinah','Saudi Arabia'],'OM':['Muscat','Salalah','Sohar','Oman']}
NORM={'tanger':'Tanger','fes':'Fès','kenitra':'Kénitra','meknes':'Meknès','temara':'Témara','tetouan':'Tétouan','sale':'Salé','saidia':'Saïdia','el-jadida':'El Jadida','dar-bouazza':'Dar Bouazza'}
def city_of(r,cc,f):
    c=(r.get('city') or '').strip()
    if c:
        c=NORM.get(c.lower(),c.replace('-',' ').title())
        c={'Rabat Sale':'Rabat'}.get(c,c)
        return c
    txt=(r.get('title','')+' '+r.get('desc','')+' '+' '.join(p['text'][:20000] for p in r['pages'].values()))
    cnt=[(len(re.findall(re.escape(x).replace('è','[eè]').replace('é','[eé]').replace('ï','[iï]'),txt,re.I)),-i,x) for i,x in enumerate(CITIES[cc])]
    cnt.sort(reverse=True)
    if cnt[0][0]>0:
        x=cnt[0][2]
        return {'6th of October':'6th of October City','The Pearl':'Doha','Lusail':'Doha','Seef':'Manama','Juffair':'Manama','Amwaj':'Manama','Khobar':'Al Khobar','Saudi Arabia':'Riyadh','Kuwait':'Kuwait City'}.get(x,x)
    return {'MA':'Casablanca','EG':'Cairo','AE':'Dubai','QA':'Doha','KW':'Kuwait City','BH':'Manama','SA':'Riyadh','OM':'Muscat'}[cc]
GEN=r'^(agence immobili[eè]re?s?|agence|immobilier|real estate|properties|home|accueil|welcome|bienvenue|homepage|page d.accueil)\b'
def clean_name(r,host):
    n=html.unescape(r.get('name','')).strip()
    t=html.unescape(r.get('title','')).strip()
    def ok(x): return x and len(x)<=40 and re.search(r'[A-Za-z]{3}',x) and not re.search(GEN+r'.{0,3}(à|a|in|en|au)\s',x,re.I) and not re.search(r'\|',x) and not re.match(r'^(home|accueil|welcome)$',x,re.I)
    if ok(n): base=n
    else:
        parts=[p.strip() for p in re.split(r'\s[|\-–—:·]\s|\|',t) if p.strip()]
        cand=[p for p in parts if ok(p) and not re.search(GEN,p,re.I)]
        base=cand[0] if cand else host.split('.')[0].replace('-',' ').title()
    base=re.sub(r'\s*\((?:[^)]*)\)\s*$','',base)
    base=re.sub(r'(?i)\s*(s\.?a\.?r\.?l\.?(\s*au)?|l\.?l\.?c\.?|w\.?l\.?l\.?|fz-?llc|sarl au)\s*$','',base).strip(' -,.')
    return base
def short(n):
    if len(n)<=30: return n
    s=re.sub(r'(?i)\s+(real estate( brokers?| brokerage| company| development)?|properties|property|realty|realtors|immobilier|immobili[eè]re|agence immobili[eè]re|group|groupe)$','',n).strip()
    return s if len(s)>=3 else n
prev=set(json.load(open(B+'ae2/prev_hosts.json')))
EXCL=set('alexanrealestate.com packersandmoversnoida.net alhabibinv.com madaproperties.sa alsoliman.com.sa almosa.com.sa alworoud.com tilalre.com realestatesaudi.com seef.com.bh awangroups.com almoayyed.com mozi.ma scroll-immo.com mbi-maroc.com iconicrealestateegy.com'.split())
EXCL_EM=set('contact@clickdigital.ma support@capitalparc.ma aus@menara.ma bamekna.immobilier@gmail.com'.split())
NAMES={'egyptbestproperties.com':'Egypt Best Properties','housesolutionegypt.com':'House Solution Egypt','imsrealestate.com':'IMS Real Estate','ipgegypt.com':'IPG Egypt','theaddressinvestments.com':'The Address Investments','remax.com.eg':'RE/MAX Egypt',
 'elegancerougeconciergerie.com':'Élégance Rouge Conciergerie','modernhote.com':'Modern Hôte','mogador-conciergerie.com':'Mogador Conciergerie','groupemedina.ma':'Groupe Medina','villapremium.fr':'Villa Premium','mlk-conciergerie.com':'MLK Conciergerie','royal-concierge-key.com':'Royal Concierge Key','tisuraouiamconciergerie.com':'Tisuraouiam Conciergerie','escalianceconciergerie.com':'Escaliance Conciergerie','amayaproperty.com':'Amaya Property','mamicasa.com':'Mamicasa','2xaagency.com':'2XA Agency','century21ollier.com':'Century 21 Ollier','capital-properties.ma':'Capital Properties','aykana.ma':'Aykana','realestatecapitale.ma':'Real Estate Capitale','jumeirah.ma':'Jumeirah Immobilier','jibril.immo':'Jibril Immobilier',
 'solymosignature.com':'Solymo Signature','immohammedia.com':'Immo Mohammedia','fesimo.ma':'Fesimo','digimo.ma':'Digimo','immo101.ma':'Immo101','sharm-el-sheikh-property.com':'Sharm El Sheikh Property (Power Real Estate)',
 'sharmelsheikh-properties.com':'Sharm El Sheikh Properties','alhirmas.ae':'Al Hirmas Al Thahabi','siozemzem.ma':'Siozemzem','rabatimo.com':'Rabatimo','nassim2.ma':'Nassim 2','europemarocimmo.com':'Europe Maroc Immobilier',
 'grouperebahi.com':'Groupe Rebahi','capnordproperties.com':'Cap Nord Properties','ludimmo.com':'Ludimmo','samsproperties.com':'Sams Properties','pegasusbahrain.com':'Pegasus Real Estate','immobilieroujda.com':'Immobilier Luxury Oujda',
 'lordessaouira.com':"L'Or d'Essaouira",'immomarrakech.com':'Nugia Global Estates','csc-internationalproperty.com':'CSC International Property','msm-realestateinvestments.com':'MSM Real Estate & Investments','remacglobal.com':'REMAC Global',
 'theegyptrealestate.com':'The Egypt Real Estate','mjglobalconsultancy.com':'MJ Real Estate Consultancy','rki-om.com':'Realty Kingdom International','maysanproperties.com':'Maysan Properties','elrayan-immobilier.ma':'Groupe El Rayan',
 'trimmobilier.ma':'TR Immobilier','agencemesrar.com':'Agence Mesrar','agence-mesrar.com':'Agence Mesrar','drissi-immobilier.com':'Agence Immobilière Drissi','ghalialaoui.com':'Buy Villa Marrakech','immobilier-pro-maroc.com':'Jemaa El Fna Immobilier'}
rows=[];seen=set();seen_em=set()
for country,cc,d,lang in CFG:
    lf=B+f'{d}/{d[:2]}_leads.json'
    if not os.path.exists(lf): print('skip',lf); continue
    i=0
    for r in json.load(open(lf)):
        host=r['host']
        if host in seen or r['email'] in seen_em or host in EXCL or r['email'] in EXCL_EM: continue
        if cc=='AE' and (host in prev or any(host.split('.')[0]==p.split('.')[0] for p in prev)): continue
        tl=(r.get('title','')+' '+r.get('desc','')).lower()
        toks=[t for t in re.findall(r'[a-z]{4,}',html.unescape(r.get('name','')).lower()) if t not in ('real','estate','estates','properties','property','broker','brokers','brokerage','realty','immobilier','agence','immobiliere','group','groupe','homes','llc')]
        match=(not toks) or any(t in host.replace('-','') or t in tl for t in toks)
        if not match and not re.search(r'real.?estate|propert|immobili|realty|broker|homes|عقار',tl): continue
        if re.search(r'shipping|logistics|travel|tourism|hotel booking|software|it solutions|marketing agency|web design|cargo|freight',tl): continue
        f=feats(r,B+f'{d}/raw')
        if not re.match(r'^[\w.+-]+@[\w-]+(\.[\w-]+)*\.[a-z]{2,}$',r['email']): continue
        name=NAMES.get(host) or clean_name(r,host)
        if re.search(r'[A-Z]{5,}',name) and name.upper()==name: name=' '.join(w if len(w)<=3 else w.capitalize() for w in name.split())
        if cc!='MA': r=dict(r,city={'dubai':'Dubai','abu-dhabi':'Abu Dhabi','sharjah':'Sharjah','ajman':'Ajman','ras-al-khaimah':'Ras Al Khaimah'}.get(r.get('cs_city',''),''))
        city=city_of(r,cc,f)
        l=dict(host=host,short=short(name),city=city)
        serv,why=mail.pick_service(f,i)
        subj,body=(mail.fr if lang=='fr' else mail.en)(l,f,serv,i)
        rows.append(dict(country=country,cc=cc,name=name,short=l['short'],city=city,website='https://'+urlparse(r['final_url']).netloc+'/',email=r['email'],email_src=r['email_src'],
            phone=r['phone'],phone_src=r['phone_src'],chat=f['chat'],wa=f['wa'],view=f['view'],val=f['val'],yr=f['yr'],https=f['https'],spec=f['spec'],
            service=serv,why=why,priority=mail.priority(f),lang=lang,subject=subj,body=body,dir_src=r.get('src','')))
        seen.add(host); seen_em.add(r['email']); i+=1
json.dump(rows,open(B+'wave/all_leads.json','w'),ensure_ascii=False,indent=0)
print(collections.Counter(r['country'] for r in rows)); print(collections.Counter(r['service'] for r in rows)); print(collections.Counter(r['priority'] for r in rows))
