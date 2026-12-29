import json,sys
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
B='/tmp/claude-0/s/530048230042/scratchpad/'
rows=json.load(open(B+'wave/all_leads.json'))
out=sys.argv[1]
wb=Workbook(); ws=wb.active; ws.title='Summary'
HDR=['#','Agency','Country','City','Website','Email','Email source URL','Phone','Phone source URL','Live chat seen','WhatsApp on site','Online viewing booking','Valuation tool','Footer year','Specialties detected','Recommended service','Why this service','Priority','Email language','Email subject','Email body','Found via','Sent (UTC)','Replied?','Note']
hf=Font(bold=True,color='FFFFFF'); fill=PatternFill('solid',fgColor='1F3864')
countries=[]
for r in rows:
    if r['country'] not in countries: countries.append(r['country'])
for c in countries:
    s=wb.create_sheet(c[:30])
    s.append(HDR)
    for cell in s[1]: cell.font=hf; cell.fill=fill; cell.alignment=Alignment(wrap_text=True,vertical='center')
    n=0
    for r in rows:
        if r['country']!=c: continue
        n+=1
        yn=lambda b:'Yes' if b else 'Not found'
        s.append([n,r['name'],r['country'],r['city'],r['website'],r['email'],r['email_src'],r['phone'],r['phone_src'],yn(r['chat']),yn(r['wa']),yn(r['view']),yn(r['val']),r['yr'] or 'Not found',
                  ', '.join(r['spec']) or 'Not found',r['service'],r['why'],r['priority'],'French' if r['lang']=='fr' else 'English',r['subject'],r['body'],r['dir_src'] or 'Web search',r.get('sent') or None,r.get('replied') or None,r.get('note') or None])
    for i,w in enumerate([5,30,12,14,32,32,40,17,40,10,10,10,10,9,22,28,40,9,10,40,60,40,12,9,40],1): s.column_dimensions[get_column_letter(i)].width=w
    s.freeze_panes='C2'; s.auto_filter.ref=f'A1:{get_column_letter(len(HDR))}{n+1}'
    for row in s.iter_rows(min_row=2):
        for cell in row: cell.alignment=Alignment(vertical='top',wrap_text=cell.column in (21,))
ws.append(['MENA real estate prospects (wave 1): verified contacts + recommended service + personalised email']); ws['A1'].font=Font(bold=True,size=13)
ws.append([])
ws.append(['Country','Agencies','High priority','Medium','Low','Sent','Bounced']); 
for cell in ws[3]: cell.font=hf; cell.fill=fill
for i,c in enumerate(countries):
    r=4+i; sh=f"'{c[:30]}'"
    ws.append([c,f'=COUNTA({sh}!B:B)-1',f'=COUNTIF({sh}!R:R,"High")',f'=COUNTIF({sh}!R:R,"Medium")',f'=COUNTIF({sh}!R:R,"Low")',f'=COUNTA({sh}!W:W)-1',f'=COUNTIF({sh}!Y:Y,"Bounced*")'])
t=4+len(countries)
ws.append(['Total']+[f'=SUM({get_column_letter(k)}4:{get_column_letter(k)}{t-1})' for k in range(2,8)])
for cell in ws[t]: cell.font=Font(bold=True)
ws.append([]); 
svc=['AI Business Automation','WhatsApp Business Automation','CRM Implementation','Lead Management Automation','Website Development','AI Customer Support','Appointment Booking Automation','Business Workflow Automation']
ws.append(['Recommended service','Agencies']); 
for cell in ws[t+2]: cell.font=hf; cell.fill=fill
for sv in svc: ws.append([sv,'='+'+'.join(f"COUNTIF('{c[:30]}'!P:P,\"{sv}\")" for c in countries)])
ws.append([]); ws.append(['Rules: every email and phone comes from the agency\'s own website (source URL in each row). Role-based or agency addresses only; no guessed emails. "Not found" = not detected on the pages checked.'])
ws.column_dimensions['A'].width=34; ws.column_dimensions['B'].width=12
for k in 'CDEFG': ws.column_dimensions[k].width=13
wb.save(out); print('saved',out,len(rows))
