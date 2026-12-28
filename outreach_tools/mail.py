import re,hashlib
SIG_EN="""Best regards,

The NexaAI Team
AI & Automation Solutions for Real Estate

Helping real estate agencies save time, automate repetitive tasks, capture more leads, and grow their businesses with AI.

Not interested? Simply reply "unsubscribe", and we won't contact you again."""
SIG_FR="""Bien cordialement,

L'équipe NexaAI
Solutions d'IA et d'automatisation pour l'immobilier

Nous aidons les agences immobilières à gagner du temps, automatiser les tâches répétitives, capter plus de prospects et développer leur activité grâce à l'IA.

Pas intéressé ? Répondez simplement « désabonnement » et nous ne vous recontacterons plus."""
SERV=['AI Business Automation','WhatsApp Business Automation','CRM Implementation','Lead Management Automation','Website Development','AI Customer Support','Appointment Booking Automation','Business Workflow Automation']
def pick_service(f,i):
    s=f['spec']
    if f['yr'] and f['yr']<=2021: return 'Website Development',f"Footer still shows © {f['yr']}"
    if not f['https']: return 'Website Development','Site not served over HTTPS'
    if ('concierge' in s) and not f['chat']: return 'AI Customer Support','Short-term rental/conciergerie: guest questions 24/7, no live chat seen'
    if 'management' in s and not f['chat']: return ('Business Workflow Automation' if i%2 else 'AI Customer Support'),'Property management/rental: repetitive tenant & owner requests, no live chat seen'
    if f['wa'] and not f['chat']: return 'WhatsApp Business Automation','WhatsApp button on site but no automated assistant'
    if 'offplan' in s: return 'Lead Management Automation','Off-plan/projects: bursts of enquiries to qualify'
    if not f['view'] and ('luxury' in s or 'riad' in s): return 'Appointment Booking Automation','High-value listings, no online viewing booking seen'
    if f['chat']: return 'CRM Implementation','Already uses a chat tool: next step is one pipeline and follow-ups'
    if 'expat' in s: return 'Lead Management Automation','International/expat buyers enquiring across time zones'
    if not f['view']: return 'Appointment Booking Automation','No online viewing booking seen'
    return 'AI Business Automation','General automation of enquiries and follow-ups'
def priority(f):
    if f['chat'] and f['view']: return 'Low'
    if (f['yr'] and f['yr']<=2021) or (not f['chat'] and not f['view']): return 'High'
    return 'Medium'
def h(s,k): return int(hashlib.md5((s+str(k)).encode()).hexdigest(),16)
# ---------------- FRENCH ----------------
SPEC_FR={'concierge':'la gestion de locations courte durée','management':'la gestion locative','riad':'les riads et biens de caractère','luxury':'l\'immobilier haut de gamme',
         'offplan':'les programmes neufs','commercial':'l\'immobilier professionnel','expat':'les clients MRE et étrangers'}
def hook_fr(l,f,v):
    n,c=l['short'],l['city']; sp=[SPEC_FR[x] for x in f['spec'] if x in SPEC_FR][:1]
    a=[f"Je suis tombé sur {n} en cherchant des agences immobilières à {c}.",
       f"En parcourant les agences immobilières de {c}, votre site a retenu mon attention.",
       f"Je regardais les agences actives à {c} et je suis arrivé sur le site de {n}.",
       f"J'ai découvert {n} en faisant des recherches sur le marché immobilier à {c}."][v%4]
    if sp: a+=[f" Votre positionnement sur {sp[0]} est clair et bien présenté."," J'ai remarqué que vous travaillez beaucoup sur "+sp[0]+".",f" Se spécialiser dans {sp[0]} est une bonne façon de se démarquer à {c}."][v%3]
    return a
def obs_fr(l,f,serv,v):
    if serv=='Website Development' and f['yr'] and f['yr']<=2021: return f"Petite remarque en passant : le pied de page de votre site affiche encore « © {f['yr']} ». Pour un acheteur qui découvre l'agence en ligne, ce genre de détail peut donner l'impression que le site n'est plus mis à jour."
    if serv=='Website Development': return "Petite remarque en passant : votre site ne s'ouvre pas en HTTPS, et certains navigateurs l'affichent comme « non sécurisé ». Cela peut freiner un visiteur avant même qu'il voie vos biens."
    if f['wa'] and not f['chat']: return ["J'ai vu que WhatsApp est mis en avant sur votre site. C'est le bon réflexe au Maroc, mais cela veut aussi dire que les téléphones de votre équipe sonnent du matin au soir.","Votre bouton WhatsApp est bien visible, ce qui est une très bonne chose. La question, c'est ce qui se passe quand un message arrive à 22h ou un dimanche."][v%2]
    if f['chat']: return "J'ai vu que vous proposez déjà un chat sur votre site, donc vous êtes clairement attentifs à la réactivité."
    if not f['view']: return "Je n'ai pas trouvé sur votre site de moyen de réserver une visite directement en ligne : tout passe par un appel ou un message."
    return "Votre site présente bien vos biens, mais je n'y ai pas vu d'assistant capable de répondre aux visiteurs en dehors des heures d'ouverture."
VAL_FR={
'WhatsApp Business Automation':["Nous mettons en place des réponses automatiques sur WhatsApp, 24h/24 : l'assistant répond en quelques secondes, pose les bonnes questions (budget, quartier, achat ou location) et transmet à votre équipe un prospect déjà qualifié.",
 "Nous automatisons la partie répétitive de WhatsApp : réponse immédiate à toute heure, questions de qualification, rappels de visite, et chaque prospect est envoyé au bon agent. Vos conseillers gardent les échanges importants."],
'AI Customer Support':["Nous créons des assistants IA qui répondent aux questions courantes (disponibilités, tarifs, check-in, quittances, réparations) sur WhatsApp et sur votre site, 24h/24, et qui ne transmettent à votre équipe que ce qui demande vraiment une personne.",
 "Concrètement, un assistant IA répond à la place de votre équipe aux demandes répétitives des locataires, voyageurs et propriétaires, en français, en arabe ou en anglais, et vous gardez la main sur les cas sensibles."],
'Business Workflow Automation':["Nous automatisons les tâches qui reviennent chaque mois : rappels de loyer, suivi des demandes d'intervention, comptes rendus aux propriétaires, renouvellements de bail. Moins de saisie, moins d'oublis.",
 "Nous relions vos outils (WhatsApp, e-mail, tableur ou logiciel) pour que les relances, les rappels de loyer et les rapports aux propriétaires partent automatiquement."],
'Appointment Booking Automation':["Nous installons un système qui permet au client de choisir lui-même un créneau de visite, avec confirmation et rappel automatiques par WhatsApp. Moins d'allers-retours, moins de visites oubliées.",
 "Avec une prise de rendez-vous automatique, le client réserve sa visite en quelques clics, votre agent reçoit les détails, et un rappel part la veille pour éviter les absences."],
'Lead Management Automation':["Nous mettons en place un suivi automatique des prospects : chaque demande (site, portails, WhatsApp, réseaux sociaux) arrive au même endroit, reçoit une réponse immédiate, est qualifiée puis relancée si personne ne répond.",
 "Quand les demandes arrivent en masse, le plus dur est de répondre vite et de repérer les acheteurs sérieux. Nous automatisons la réponse, la qualification et les relances pour qu'aucun prospect ne se perde."],
'CRM Implementation':["L'étape suivante, c'est souvent un CRM simple où chaque contact est centralisé, attribué au bon agent et relancé automatiquement s'il reste sans réponse.",
 "Nous aidons les agences à mettre en place un CRM adapté à leur taille : tous les prospects au même endroit, un suivi clair par agent, et des relances automatiques."],
'Website Development':["Nous refaisons des sites d'agences modernes, rapides et pensés pour le mobile, avec les biens bien mis en valeur, un formulaire qui qualifie le prospect et une réponse automatique sur WhatsApp.",
 "Nous créons des sites immobiliers récents et rapides sur mobile, reliés à WhatsApp, avec une prise de rendez-vous en ligne pour les visites."],
'AI Business Automation':["Nous aidons les agences à automatiser le quotidien avec l'IA : réponses aux demandes, qualification des prospects, relances et prise de rendez-vous, pour que l'équipe se concentre sur les visites et les signatures.",
 "Nous mettons en place des automatisations simples qui font gagner plusieurs heures par semaine : réponse instantanée aux demandes, tri des prospects sérieux et relances automatiques."]}
Q_FR=["Est-ce un sujet sur lequel vous travaillez en ce moment, ou pas une priorité ?","Voulez-vous que je vous envoie une courte vidéo de 2 minutes pour vous montrer à quoi cela ressemblerait chez vous ?",
      "Combien de demandes recevez-vous à peu près par semaine ?","Seriez-vous ouvert à un échange de 15 minutes la semaine prochaine ?","Qui serait la bonne personne à qui en parler dans votre agence ?",
      "Est-ce que je peux vous préparer un petit audit gratuit de votre parcours client ?","Comment gérez-vous aujourd'hui les messages qui arrivent le soir et le week-end ?"]
SUBJ_FR={'WhatsApp Business Automation':["{n} : vos messages WhatsApp du soir","WhatsApp et réactivité chez {n}","Une question sur vos messages WhatsApp"],
 'AI Customer Support':["{n} : répondre aux clients même la nuit","Moins de questions répétitives pour {n}","Une idée pour l'équipe de {n}"],
 'Business Workflow Automation':["{n} : moins de tâches répétitives","Gestion locative : gagner quelques heures par semaine","Une idée pour l'équipe de {n}"],
 'Appointment Booking Automation':["Réservation de visites en ligne pour {n}","{n} : des visites réservées sans appel","Une question sur vos visites à {c}"],
 'Lead Management Automation':["{n} : ne plus perdre de prospects","Suivi des prospects chez {n}","Une question sur vos demandes entrantes"],
 'CRM Implementation':["{n} : tous vos prospects au même endroit","Une question sur le suivi de vos clients","CRM : une idée pour {n}"],
 'Website Development':["Une remarque sur le site de {n}","Le site de {n} et vos futurs clients","{n} : petite remarque sur votre site"],
 'AI Business Automation':["Une idée pour {n}","{n} : gagner du temps avec l'IA","Question rapide pour l'équipe de {n}"]}
def fr(l,f,serv,i):
    v=h(l['host'],1); n=l['short']; c=l['city']
    subj=SUBJ_FR[serv][v%3].format(n=n,c=c)
    el=lambda s: re.sub(r"\b([Dd]e|[Ll]e) (?=[AEIOUÉÈÂÎaeiouéèâîhH])",lambda mm:mm.group(1)[0]+"'",s)
    subj=el(subj)
    body=f"Bonjour l'équipe {n},\n\n{el(hook_fr(l,f,v))}\n\n{obs_fr(l,f,serv,v)}\n\n{VAL_FR[serv][(v//3)%2]}\n\n{Q_FR[(i+v)%len(Q_FR)]}\n\n{SIG_FR}"
    return subj,body
# ---------------- ENGLISH ----------------
SPEC_EN={'concierge':'short-term and holiday rentals','management':'property management and leasing','riad':'character properties','luxury':'luxury homes',
         'offplan':'off-plan and new projects','commercial':'commercial property','expat':'international and expat clients'}
def hook_en(l,f,v):
    n,c=l['short'],l['city']; sp=[SPEC_EN[x] for x in f['spec'] if x in SPEC_EN][:1]
    a=[f"I came across {n} while looking at real estate agencies in {c}.",f"I was going through agencies active in {c} and found your website.",
       f"I found {n} while researching the property market in {c}.",f"Your agency came up while I was looking at brokers in {c}."][v%4]
    if sp: a+=[f" Your focus on {sp[0]} comes across clearly.",f" I noticed you do a lot of work in {sp[0]}.",f" Specialising in {sp[0]} is a smart way to stand out in {c}."][v%3]
    return a
def obs_en(l,f,serv,v):
    if serv=='Website Development' and f['yr'] and f['yr']<=2021: return f"A small thing I noticed: your website footer still shows \"© {f['yr']}\". For a buyer meeting your agency online for the first time, that can make the site look like it is no longer updated."
    if serv=='Website Development': return "A small thing I noticed: your website doesn't load over HTTPS, so some browsers mark it as \"not secure\". That can put visitors off before they even see your listings."
    if f['wa'] and not f['chat']: return ["I noticed WhatsApp is front and centre on your website. That's the right call in this market, but it also means your agents' phones never stop.","Your WhatsApp button is easy to find, which is great. The question is what happens when a message comes in at 11pm or on a Friday."][v%2]
    if f['chat']: return "I saw you already offer chat on your website, so response speed clearly matters to you."
    if not f['view']: return "I couldn't find a way to book a viewing online on your website. Everything seems to go through a call or a message."
    return "Your website presents your listings well, but I didn't see anything that answers visitors outside office hours."
VAL_EN={
'WhatsApp Business Automation':["We set up automated WhatsApp replies that work 24/7: the assistant answers within seconds, asks the key questions (budget, area, buy or rent) and hands your team a qualified lead.",
 "We automate the busy part of WhatsApp: instant replies at any hour, simple qualification questions, viewing reminders, and routing each lead to the right agent, while your team keeps the personal conversations."],
'AI Customer Support':["We build AI assistants that answer the routine questions (availability, prices, check-in, payments, maintenance) on WhatsApp and your website, 24/7, and only pass to your team what really needs a person.",
 "In practice, an AI assistant handles repetitive questions from tenants, guests and owners in Arabic or English, and your team steps in only for the cases that matter."],
'Business Workflow Automation':["We automate the jobs that come back every month: rent reminders, maintenance follow-ups, owner reports and lease renewals. Less typing, fewer things forgotten.",
 "We connect your tools (WhatsApp, email, spreadsheets or software) so follow-ups, rent reminders and owner updates go out automatically."],
'Appointment Booking Automation':["We set up a system where clients pick a viewing slot themselves, with automatic confirmation and a WhatsApp reminder. Fewer back-and-forth calls and fewer no-shows.",
 "With automated booking, a client reserves a viewing in a few clicks, your agent gets the details, and a reminder goes out the day before."],
'Lead Management Automation':["We set up automatic lead handling: every enquiry (website, portals, WhatsApp, social media) lands in one place, gets an instant reply, is qualified, and is followed up if nobody answers.",
 "When enquiries arrive in bulk, the hard part is replying fast and spotting serious buyers. We automate the reply, the qualification and the follow-ups so no lead slips through."],
'CRM Implementation':["The next step is usually a simple CRM where every contact sits in one place, is assigned to the right agent and is chased automatically if it goes quiet.",
 "We help agencies set up a CRM that fits their size: all leads in one place, a clear view per agent, and automatic follow-ups."],
'Website Development':["We build modern, fast, mobile-first agency websites, with listings presented properly, an enquiry form that qualifies the lead, and an automatic WhatsApp reply.",
 "We create up-to-date property websites that load fast on mobile, connect to WhatsApp and let clients book viewings online."],
'AI Business Automation':["We help agencies automate day-to-day work with AI: replying to enquiries, qualifying leads, follow-ups and viewing bookings, so the team can focus on viewings and closing.",
 "We set up simple automations that save several hours a week: instant replies to enquiries, sorting serious buyers from browsers, and automatic follow-ups."]}
Q_EN=["Is this something you're working on at the moment, or not a priority right now?","Would a 2-minute video showing how this would look for your agency be useful?","Roughly how many enquiries does your team get in a week?",
      "Would you be open to a 15-minute call next week?","Who would be the right person to talk to about this at your agency?","Can I put together a short, free review of how your agency handles a new enquiry?",
      "How do you handle the messages that come in at night and at the weekend today?"]
SUBJ_EN={'WhatsApp Business Automation':["{n}: your late-night WhatsApp messages","WhatsApp and response speed at {n}","A question about your WhatsApp enquiries"],
 'AI Customer Support':["{n}: answering clients around the clock","Fewer repetitive questions for {n}","An idea for the {n} team"],
 'Business Workflow Automation':["{n}: less repetitive admin","Property management: saving a few hours a week","An idea for the {n} team"],
 'Appointment Booking Automation':["Online viewing bookings for {n}","{n}: viewings booked without a phone call","A question about viewings in {c}"],
 'Lead Management Automation':["{n}: no more lost leads","Lead follow-up at {n}","A question about your incoming enquiries"],
 'CRM Implementation':["{n}: all your leads in one place","A question about client follow-up","CRM: an idea for {n}"],
 'Website Development':["A note about the {n} website","The {n} website and your next clients","{n}: a small note about your site"],
 'AI Business Automation':["An idea for {n}","{n}: saving time with AI","Quick question for the {n} team"]}
def en(l,f,serv,i):
    v=h(l['host'],1); n=l['short']; c=l['city']
    subj=SUBJ_EN[serv][v%3].format(n=n,c=c)
    body=f"Hi {n} team,\n\n{hook_en(l,f,v)}\n\n{obs_en(l,f,serv,v)}\n\n{VAL_EN[serv][(v//3)%2]}\n\n{Q_EN[(i+v)%len(Q_EN)]}\n\n{SIG_EN}"
    return subj,body
