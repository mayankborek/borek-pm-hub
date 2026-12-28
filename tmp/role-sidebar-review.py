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


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    results=[]
    for role,prefix_path,home,expected in [
        ('pm','/profile','/dashboard',['Dashboard','Projects','Project Health','Pre-Projects']),
        ('developer','/profile','/my-work',['My Work','Projects']),
        ('manager','/manager/profile','/manager',['Dashboard','Projects','Team','My tasks','Project Health','Change Requests','Pre-Projects']),
        ('account_manager','/account-manager/profile','/account-manager',['Dashboard','Projects','Task List','Project Health','Change Requests','Pre-Projects']),
        ('admin','/admin/profile','/admin/users',['Users','Client organisations','Access','Pre-Projects'])]:
        context=browser.new_context(viewport={'width':1440,'height':900})
        context.add_init_script("sessionStorage.setItem('borek.token','isolated-role-review')")
        errors=[];requests=[];enabled=True
        def role_handler(route):
            path=urlparse(route.request.url).path.removeprefix('/api/v1');requests.append(path)
            body=None
            if path=='/auth/me':body=dict(id='33333333-3333-4333-8333-333333333333',name='Demo '+role,email='review@example.test',role=role,sign_in_method='password')
            elif path=='/me/permissions':body=dict(role=role,permissions=dict(pre_projects=enabled,my_tasks=enabled,team_capacity=enabled,team_workload=enabled))
            elif path=='/projects':body=dict(items=[dict(x,type='external') for x in projects],total=2,page=1,page_size=200)
            elif path in ['/projects/'+P1,'/projects/'+P2]:body=dict(projects[0],type='external',members=[dict(user_id='33333333-3333-4333-8333-333333333333',project_role='project_lead')])
            if body is None:handler(route)
            else:route.fulfill(status=200,content_type='application/json',body=json.dumps(body))
        context.route('**/api/v1/**',role_handler)
        page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto('http://127.0.0.1:3000'+prefix_path+'/preferences')
        side=page.get_by_role('complementary',name='Main',exact=True)
        for label in expected:expect(side.get_by_role('navigation',name='Workspace navigation').get_by_role('link',name=label,exact=True)).to_be_visible()
        expect(side.get_by_role('link',name='Account settings',exact=True)).to_have_attribute('href',prefix_path)
        expect(side.get_by_role('button',name='Log out',exact=True)).to_be_visible()
        expect(side.locator('img')).to_have_attribute('alt','Borek Solutions Group')
        if role=='admin':
            expect(side.locator('select')).to_have_count(0)
            assert '/projects' not in requests
        else:
            expect(side.get_by_label('Choose a project')).to_have_value(P1)
            links=side.get_by_role('navigation',name='Project navigation')
            expect(links.get_by_role('link',name='Overview',exact=True)).to_be_visible()
            if role=='developer':
                expect(links.get_by_role('link')).to_have_count(3)
            elif role=='pm':expect(links.get_by_role('link',name='Settings',exact=True)).to_be_visible()
            elif role=='manager':expect(links.get_by_role('link',name='Board',exact=True)).to_have_attribute('href','/manager/projects/'+P1+'/board')
            else:
                expect(links.get_by_role('link',name='Project Offer',exact=True)).to_have_attribute('href','/account-manager/projects/'+P1+'/offer')
                expect(links.get_by_role('link',name='Board',exact=True)).to_have_count(0)
        page.screenshot(path=str(OUT/('sidebar-'+role+'.png')),full_page=True)
        if role in ['pm','manager','account_manager']:
            enabled=False;page.reload()
            primary=side.get_by_role('navigation',name='Workspace navigation')
            expect(primary.get_by_role('link',name='Pre-Projects',exact=True)).to_have_count(0)
            if role=='manager':
                expect(primary.get_by_role('link',name='Team',exact=True)).to_have_count(0)
                expect(primary.get_by_role('link',name='My tasks',exact=True)).to_have_count(0)
            if role=='account_manager':expect(primary.get_by_role('link',name='Task List',exact=True)).to_have_count(0)
        page.set_viewport_size({'width':390,'height':844})
        menu=side.get_by_role('button',name='Open navigation');expect(menu).to_be_visible();menu.click()
        expect(side.get_by_role('button',name='Log out',exact=True)).to_be_visible()
        assert side.bounding_box()['width']<=390
        # Browser intercepts all API calls, including logout: no live data is changed.
        context.clear_cookies();side.get_by_role('button',name='Log out',exact=True).click()
        expect(page).to_have_url('http://127.0.0.1:3000/login')
        assert page.evaluate("sessionStorage.getItem('borek.token')") is None
        assert not errors,(role,errors)
        results.append(role);context.close()
    browser.close()
print('PASS:',', '.join(results),'role links, project scoping, mobile menu, logo, logout/session clear; Admin makes no project request.')
