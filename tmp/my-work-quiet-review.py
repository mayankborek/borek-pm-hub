from pathlib import Path
from urllib.parse import urlparse
import json
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/ui'
OUT.mkdir(parents=True,exist_ok=True)
P1='11111111-1111-4111-8111-111111111111'
P2='22222222-2222-4222-8222-222222222222'
def project(id,name,code):
    return dict(id=id,name=name,code=code,category='Website',start_date='2026-11-01',due_date='2027-03-01',
        target_date='2027-03-01',health='on_track',progress=42,published_on=None,published_by=None,
        latest_update=None,awaiting_input=0,project_manager={'name':'Project Manager'})
projects=[project(P1,'Website Relaunch','WEB'),project(P2,'Customer Portal','PORTAL')]
detail=dict(contacts=[],reports=[],milestones=[],progress_trend=[],change_requests=[])
logout_calls=[]
mode={'state':'normal'}
def handler(route):
    path=urlparse(route.request.url).path.removeprefix('/api/v1')
    status=200
    if path=='/auth/me':body=dict(id='33333333-3333-4333-8333-333333333333',name='Demo Client',email='client@example.test',role='client',sign_in_method='password')
    elif path=='/auth/config':body=dict(dev_user_picker=False,password_sign_in=True,password_reset=True,microsoft_sign_in=False,microsoft=None)
    elif path=='/auth/logout':logout_calls.append(route.request.method);body={}
    elif path=='/client/portal':
        if mode['state']=='error':status=503;body={'error':{'code':'UNAVAILABLE','message':'Sample failure'}}
        else:body=dict(organisation={'name':'Demo Client Organisation'},projects=[] if mode['state']=='empty' else projects,updates=[])
    elif path in ['/client/projects/'+P1,'/client/projects/'+P2]:body=detail
    elif path.endswith('/roadmap'):body=dict(today='2026-12-24',range_start=None,range_end=None,overall_progress=42,phases=[],unphased_milestones=[])
    elif path.endswith('/change-requests'):body=dict(items=[],counts={'total':0})
    elif path.endswith('/documents'):body=dict(items=[],total=0,page=1,page_size=50,can_upload=True)
    elif path.endswith('/messages'):body=dict(items=[],has_older=False,can_send=True)
    elif path.endswith('/shared-reports'):body=dict(items=[],total=0,ai_available=False)
    elif path=='/me/notifications':body=dict(items=[],unread_count=0,next_cursor=None)
    else:body={}
    route.fulfill(status=status,content_type='application/json',body=json.dumps(body))


from datetime import date,timedelta
uid='33333333-3333-4333-8333-333333333333'
today=date.today()
def task(n,title,category,priority,delta):
    return dict(id=str(n),key='ALPHA-'+str(n),project_id=P1,project_name='Alpha Platform',title=title,status=dict(id=category,name={'in_progress':'Code review','blocked':'Blocked','done':'Done','todo':'To do'}[category],category=category),priority=priority,task_type='task',labels=[],due_date=(today+timedelta(days=delta)).isoformat(),estimate_value=None,estimate_unit=None,assignee=dict(id=uid,name='Dev One',email='dev@example.test'),version=1,blocked_at=(today-timedelta(days=4)).isoformat()+'T10:00:00Z' if category=='blocked' else None)
assigned=[task(5,'Fix date formatting bug','in_progress','high',-7),task(6,'Integrate payment API','blocked','highest',1),task(2,'Design database schema','done','medium',-3),task(1,'Set up CI pipeline','done','medium',-4)]
requested_pages=[]
def work_handler(route):
    url=urlparse(route.request.url);path=url.path.removeprefix('/api/v1');body=None
    if path=='/auth/me':body=dict(id=uid,name='Dev One',email='dev@example.test',role='developer',sign_in_method='password')
    elif path=='/me/permissions':body=dict(role='developer',permissions={})
    elif path=='/projects':body=dict(items=[dict(projects[0],type='external')],total=1,page=1,page_size=200)
    elif path=='/me/tasks':
        from urllib.parse import parse_qs
        page=int(parse_qs(url.query).get('page',['1'])[0]);requested_pages.append(page)
        body=dict(items=assigned[(page-1)*200:page*200],total=len(assigned),page=page,page_size=200)
    if body is None:handler(route)
    else:route.fulfill(status=200,content_type='application/json',body=json.dumps(body))
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);context=browser.new_context(viewport={'width':1440,'height':960})
    context.add_init_script("sessionStorage.setItem('borek.token','isolated-work-review')")
    context.route('**/api/v1/**',work_handler);page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:3000/my-work')
    rows=page.locator('.workdesk-card');expect(rows).to_have_count(2)
    expect(page.locator('.workdesk-cards')).to_contain_text('Fix date formatting bug')
    page.screenshot(path=str(OUT/'my-work-desktop.png'),full_page=True)
    views=page.locator('.workdesk-views')
    views.get_by_role('button',name='Done').click();expect(rows).to_have_count(2)
    expect(page.locator('.workdesk-cards')).to_contain_text('Set up CI pipeline')
    views.get_by_role('button',name='Blocked').click();expect(rows).to_have_count(1)
    views.get_by_role('button',name='All tasks').click();expect(rows).to_have_count(4)
    page.get_by_label('Search tasks',exact=True).fill('database');expect(rows).to_have_count(1)
    page.get_by_label('Search tasks',exact=True).fill('unmatched search');expect(page.get_by_text('No tasks in this view')).to_be_visible()
    page.get_by_role('button',name='Clear filters',exact=True).click();expect(rows).to_have_count(4)
    page.locator('.workdesk-more-filters summary').click();page.get_by_label('Sort tasks',exact=True).select_option('priority');page.locator('.workdesk-more-filters summary').click();expect(rows.first).to_contain_text('Integrate payment API')
    expect(rows.first.get_by_role('link',name='Open Integrate payment API')).to_have_attribute('href','/tasks/6')
    views.get_by_role('button',name='Open',exact=False).click();expect(rows).to_have_count(2)
    page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(OUT/'my-work-mobile.png'),full_page=True)
    context.add_cookies([{'name':'theme_'+uid,'value':'dark','url':'http://127.0.0.1:3000'},{'name':'lang','value':'de','url':'http://127.0.0.1:3000'}]);page.reload()
    expect(page.locator('html')).to_have_attribute('data-theme','dark');expect(page.get_by_role('heading',name='Ihnen zugewiesen')).to_be_visible()
    page.set_viewport_size({'width':1440,'height':960});page.screenshot(path=str(OUT/'my-work-german-dark.png'),full_page=True)
    context.clear_cookies();assigned[:]=[task(n,'Task '+str(n),'todo','medium',n) for n in range(1,202)];page.reload()
    expect(rows).to_have_count(20);page.get_by_label('Search tasks',exact=True).fill('Task 201');expect(rows).to_have_count(1)
    assert 2 in requested_pages,requested_pages
    assigned.clear();page.reload();expect(page.get_by_text('No tasks assigned',exact=True)).to_be_visible()
    assert not errors,errors;browser.close()
print('PASS: status views, search/clear, priority sort, task links, mobile overflow, German/dark, 201-task loading, empty state; no runtime errors.')
