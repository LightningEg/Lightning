"""Draw every GET page in Arabic on the sample year and save its visible text: crawl_ar.py pc|phone|pc-empty|phone-empty out.json

Unlike tests/test_arabic_no_english.py it mounts the phone and PC routers, so it reads the pages people see.
Set LIGHTNING_ROOT to read another checkout (r67 read pull request 958).
"""
import collections
import json
import pathlib
import re
import sys
import tempfile
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import _root  # noqa: F401  (finds the checkout before Lightning is imported)
import test_arabic_no_english as T
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app

BLOCK={'p','div','li','td','th','tr','h1','h2','h3','h4','section','article','header','footer','button','a','label','summary','option','dt','dd','legend','figcaption','nav','ul','ol','table','form','small','caption','title','select','details','main','aside','optgroup','fieldset','br','text'}
class P(HTMLParser):
    def __init__(s): super().__init__(convert_charrefs=True); s.skip=0; s.buf=[]; s.out=[]; s.links=[]; s.tag=''
    def flush(s):
        t=re.sub(r'\s+',' ',''.join(s.buf)).strip(); s.buf=[]
        if t: s.out.append(t)
    def handle_starttag(s,tag,a):
        d=dict(a)
        if tag in('script','style'): s.skip+=1
        if tag in BLOCK: s.flush()
        for k in('title','aria-label','placeholder','alt','data-tip','data-confirm','data-confirm-delete','data-busy','data-label'):
            if d.get(k): s.out.append(f'[{k}] '+re.sub(r'\s+',' ',d[k]))
        if tag=='a' and d.get('href'): s.links.append(d['href'])
        for k in('data-popup','data-sheet','data-href','hx-get','data-url'):
            if d.get(k): s.links.append(d[k])
    def handle_endtag(s,tag):
        if tag in('script','style'): s.skip=max(0,s.skip-1)
        if tag in BLOCK: s.flush()
    def handle_data(s,x):
        if not s.skip: s.buf.append(x)
def norm(u):
    p=urlsplit(u); return p.path+('?'+p.query if p.query else '')
def crawl(phone,empty=False,limit=900):
    c=build(pathlib.Path(tempfile.mkdtemp())/'t.db')
    if not empty: load_mohab_2026(c)
    app=create_app(c)
    if phone:
        from lightning.ui.phone.router import mount_phone; mount_phone(app)
    else:
        from lightning.ui.pc import mount_pc; mount_pc(app)
    inner=app
    async def wrapped(scope,receive,send):
        if scope['type']=='http': scope.setdefault('state',{})['phone']=phone
        await inner(scope,receive,send)
    cl=TestClient(wrapped)
    assert cl.post('/settings/locale',data={'locale':'ar'},follow_redirects=False).status_code==303
    if not empty:
        cl.post('/zakat/enabled',data={'on':'1'})
        cl.post('/sms/paste',data={'messages':'تم خصم 147.87 EGP من بطاقة الخصم المباشر رقم 2093 عند Uber                  Dow يوم 06/10/26 الساعه 11:13 المتاح 3512.40EGP للمزيد إتصل ب ١٩٦٢٣'})
        cl.post('/sms/assign',data={'ending':'2093','account_id':'1'})
    seeds=list(dict.fromkeys(list(T.PC_PAGES)+list(T.PHONE_PAGES)+list(T.EXTRA_PAGES)+list(T.PHONE_EXTRA)+[f'/settings?section={s}' for s in T.SETTINGS_SECTIONS]+['/home','/todo','/money','/activity','/catch-up','/add/invest','/add/bills','/start','/setup/salary','/payday','/settings/glossary','/settings/licences','/settings/ask-ai','/settings/play','/exports/starter','/exports/import','/import','/reports','/spending/compare','/spending/calendar','/birdview/expenses/more','/birdview/expenses/payees','/birdview/expenses/categories','/birdview/expenses/month','/plan/afford','/plan/scenarios','/plan/forecast','/plan/inputs','/plan/upcoming','/money/report','/money/accounts','/money/bills','/budget/plan','/budget/flexible','/budget/one-off','/budget/settings','/investments/add','/investments/gold/new','/investments/certificate','/needs-you','/sms/checked','/overview','/birdview/settings','/reimbursements','/review','/analysis/networth','/rules/offer','/tags/x','/nope']+[f'/investments/new?kind={k}&account=4' for k in ('buy','sell','dividend','split','interest','fee','holding','transfer')]+[f'/plan/items/new?kind={k}' for k in('BILL','LOAN','INCOME','GAMEYA','SUBSCRIPTION')]+[f'/accounts/new?kind={k}' for k in('BANK','CASH','BROKERAGE','DEPOSIT','GAMEYA','RECEIVABLE','PHYSICAL')]))
    seen={}; q=collections.deque((s,0) for s in seeds); shape=collections.Counter(); status=collections.Counter()
    while q and len(seen)<limit:
        u,d=q.popleft()
        if u in seen or 'http' in u[:5] or not u.startswith('/') : continue
        if re.search(r'\.(csv|ics|json|js|css|xlsx|pdf|png|svg)|logout|/static|__health|/latest',u): continue
        sh=re.sub(r'\d+','#',urlsplit(u).path)+'?'+','.join(sorted(k.split('=')[0] for k in urlsplit(u).query.split('&')))
        if d and shape[sh]>=3: continue
        shape[sh]+=1
        try: r=cl.get(u)
        except Exception as e: seen[u]=['!! '+repr(e)[:200]]; continue
        status[r.status_code]+=1
        if 'html' not in r.headers.get('content-type',''): continue
        p=P(); p.feed(r.text); p.flush(); seen[u]=p.out
        if d<3:
            for l in p.links: q.append((norm(urljoin(u,l)),d+1))
    print('phone' if phone else 'pc','empty' if empty else 'sample',len(seen),status)
    return seen
w=sys.argv[1]
a={'pc':(False,False,500),'phone':(True,False,700),'pc-empty':(False,True,250),'phone-empty':(True,True,250)}[w]
out = pathlib.Path(sys.argv[2])
out.write_text(json.dumps({w: crawl(a[0], a[1], a[2])}, ensure_ascii=False, indent=0), encoding='utf-8')
