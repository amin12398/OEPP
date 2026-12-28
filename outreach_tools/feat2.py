import re,glob,os,html
CHAT=r'embed\.tawk\.to|widget\.intercom\.io|js\.intercomcdn|intercomSettings|cdn\.livechatinc|static\.zdassets|code\.tidio|client\.crisp\.chat|js\.driftt|wchat\.freshchat|smartsupp|jivosite|code\.jivo|wati\.io|chatbase\.co|botpress|landbot|manychat|voiceflow|chatwoot|respond\.io|hs-scripts\.com|olark|purechat|zopim|livechat-widget|getbutton\.io|elfsight.*chat'
WA=r'wa\.me/|api\.whatsapp\.com|web\.whatsapp\.com|whatsapp'
VIEW=r'schedule a viewing|book a viewing|request a viewing|book a visit|schedule a visit|arrange a viewing|calendly\.com|book a meeting|book a call|schedule a call|book an appointment|prendre rendez-vous|prenez rendez-vous|réserver une visite|planifier une visite|demander une visite|prise de rendez-vous|احجز|حجز موعد|youcanbook'
VAL=r'instant valuation|online valuation|valuation tool|value my property|free valuation|request a valuation|get a valuation|estimation gratuite|estimer mon bien|estimation en ligne|estimez votre bien|évaluation gratuite|demande d.estimation'
SPEC=[('concierge',r'conciergerie|concierge|airbnb|booking\.com|location courte durée|short.?term rental|holiday home|vacation rental|location saisonnière|location vacances'),
      ('management',r'gestion locative|property management|syndic|gestion de copropriété|إدارة الأملاك|إدارة العقارات|facility management|tenant'),
      ('riad',r'\briads?\b'),
      ('luxury',r'luxury|luxe|prestige|haut de gamme|high.end|premium villas|penthouse'),
      ('offplan',r'off.?plan|new launch|payment plan|compounds?|كمبوند|new projects|projets neufs|vefa|sur plan|developer projects'),
      ('commercial',r'commercial property|office space|bureaux|locaux commerciaux|immobilier d.entreprise|retail space|warehouse|entrepôt'),
      ('expat',r'expat|expatri|foreign buyers|investisseurs étrangers|international buyers|mre\b|marocains résidant à l.étranger|golden visa')]
def feats(rec,rawdir):
    fn=rec.get('fn','')
    raw=' '.join(open(p,errors='ignore').read() for p in glob.glob(os.path.join(rawdir,fn+'_*.html'))).lower() if fn else ''
    vis=re.sub(r'(?is)<(script|style)\b.*?</\1>',' ',raw).replace('<!-- -->','')
    yrs=[int(y) for m in re.finditer(r'(?:©|&copy;|copyright)[^<]{0,40}',vis) for y in re.findall(r'(?<!\d)(20\d\d)(?!\d)',m.group(0))]
    yrs=[y for y in yrs if y<=2026]
    txt=' '.join(p['text'][:60000] for p in rec['pages'].values()).lower()
    TH={'concierge':3,'management':3,'riad':3,'luxury':4,'offplan':5,'commercial':3,'expat':3}
    nm=(rec.get('name','')+' '+rec.get('title','')).lower()
    spec=[k for k,r in SPEC if len(re.findall(r,txt))>=TH[k] or (k in('concierge','riad') and re.search(r,nm))]
    langs=[l for l,r in [('ar',r'lang="ar|/ar/|العربية'),('fr',r'lang="fr|/fr/|français'),('en',r'lang="en|/en/|english'),('ru',r'русский|/ru/'),('es',r'español|/es/'),('de',r'deutsch|/de/'),('nl',r'nederlands|/nl/')] if re.search(r,raw)]
    return dict(chat=bool(re.search(CHAT,raw)),wa=bool(re.search(WA,raw)) or any(p.get('wa') for p in rec['pages'].values()),
                view=bool(re.search(VIEW,raw)),val=bool(re.search(VAL,raw)),yr=max(yrs) if yrs else None,
                https=rec['final_url'].startswith('https'),spec=spec,langs=langs,
                wix='wix.com' in raw or 'wixsite' in rec['final_url'],wp='wp-content' in raw)
