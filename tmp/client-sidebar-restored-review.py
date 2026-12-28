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
    context=browser.new_context(viewport={'width':1440,'height':1000},device_scale_factor=1)
    context.add_init_script("if (!sessionStorage.getItem('review-started')) { sessionStorage.setItem('borek.token','isolated-ui-review'); sessionStorage.setItem('review-started','1'); }")
    context.route('**/api/v1/**',handler)
    page=context.new_page()
    errors=[]
    page.on('pageerror',lambda error: errors.append(str(error)))
    page.goto('http://127.0.0.1:3000/client')
    sidebar=page.get_by_role('complementary',name='Client navigation')
    expect(sidebar.get_by_role('link',name='Dashboard',exact=True)).to_have_attribute('aria-current','page')
    expect(sidebar.get_by_role('button',name='Log out',exact=True)).to_be_visible()
    expect(sidebar.get_by_label('Choose a project')).to_have_value(P1)
    page.screenshot(path=str(OUT/'client-sidebar-restored-desktop.png'),full_page=True)
    toggle=sidebar.get_by_role('button',name='Project navigation',exact=True)
    toggle.click()
    expect(sidebar.get_by_role('link',name='Reports',exact=True)).not_to_be_visible()
    toggle.click()
    expect(sidebar.get_by_role('link',name='Reports',exact=True)).to_be_visible()
    sidebar.get_by_role('link',name='Reports',exact=True).click()
    expect(page).to_have_url('http://127.0.0.1:3000/client/projects/'+P1+'/reports')
    expect(sidebar.get_by_role('link',name='Reports',exact=True)).to_have_attribute('aria-current','page')
    expect(sidebar.locator('[aria-current="page"]')).to_have_count(1)
    sidebar.get_by_label('Choose a project').select_option(P2)
    expect(page).to_have_url('http://127.0.0.1:3000/client/projects/'+P2)
    expect(sidebar.get_by_role('link',name='Milestones',exact=True)).to_have_attribute('href','/client/projects/'+P2+'/milestones')
    for label,suffix in [('Milestones','milestones'),('Documents & chat','data-management-center'),('Change Requests','change-requests'),('Contacts','contacts')]:
        sidebar.get_by_role('link',name=label,exact=True).click()
        expect(page).to_have_url('http://127.0.0.1:3000/client/projects/'+P2+'/'+suffix)
        expect(sidebar.get_by_role('link',name=label,exact=True)).to_have_attribute('aria-current','page')
    page.set_viewport_size({'width':1280,'height':620})
    box=sidebar.get_by_role('button',name='Log out',exact=True).bounding_box()
    assert box['y']+box['height'] <= 620
    page.set_viewport_size({'width':390,'height':844})
    menu=sidebar.get_by_role('button',name='Open navigation')
    expect(menu).to_be_visible()
    expect(sidebar.get_by_role('link',name='Dashboard',exact=True)).not_to_be_visible()
    menu.click()
    expect(sidebar.get_by_role('link',name='Dashboard',exact=True)).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile page overflow'
    page.screenshot(path=str(OUT/'client-sidebar-restored-mobile.png'),full_page=True)
    sidebar.get_by_role('link',name='Reports',exact=True).click()
    expect(sidebar.get_by_role('button',name='Open navigation')).to_have_attribute('aria-expanded','false')
    page.set_viewport_size({'width':1440,'height':1000})
    context.add_cookies([{'name':'lang','value':'de','url':'http://127.0.0.1:3000'},{'name':'theme_33333333-3333-4333-8333-333333333333','value':'dark','url':'http://127.0.0.1:3000'}])
    page.reload()
    sidebar=page.get_by_role('complementary',name='Kundennavigation')
    expect(sidebar.get_by_role('link',name='Dokumente & Chat')).to_be_visible()
    expect(sidebar.get_by_role('button',name='Abmelden',exact=True)).to_be_visible()
    expect(page.locator('html')).to_have_attribute('data-theme','dark')
    page.screenshot(path=str(OUT/'client-sidebar-restored-german-dark.png'),full_page=True)
    sidebar.get_by_role('button',name='Abmelden',exact=True).click()
    expect(page).to_have_url('http://127.0.0.1:3000/client/login')
    assert logout_calls==['POST'],logout_calls
    assert page.evaluate("sessionStorage.getItem('borek.token')")==None
    assert not errors,errors
    # Empty and unavailable portals keep the account/logout controls accessible.
    for state in ['empty','error']:
        mode['state']=state
        page.evaluate("sessionStorage.setItem('borek.token','isolated-ui-review')")
        page.goto('http://127.0.0.1:3000/client')
        expect(page.get_by_role('complementary',name='Kundennavigation').get_by_role('button',name='Abmelden',exact=True)).to_be_visible()
        if state=='empty':expect(page.locator('.client-sidebar-hint')).to_contain_text('Noch keine Projekte')
    browser.close()
print('PASS: desktop active links; project selection and all six project routes; mobile collapse/no overflow; German/dark; logout POST/session clear/client-login; empty/error controls.')
