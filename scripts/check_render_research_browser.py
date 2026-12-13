"""Exercise the public entry point, research and browser separation on loopback."""
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import expect, sync_playwright
from check_render_manager_browser import service


with TemporaryDirectory() as root, service(Path(root)) as (url,_), sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':390,'height':844})
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(url)
    expect(page.locator('h1')).to_have_text('Baseball Lab')
    page.locator('a[href="/match/team"]').click(timeout=120000)
    expect(page.locator('#trainBtn')).to_be_enabled(timeout=60000)
    expect(page.locator('#corpusKBO')).to_be_checked()
    page.locator('#extraYear').select_option('2025')
    page.locator('#episodes').fill('128')
    page.locator('#trainBtn').click()
    expect(page.locator('#runs').get_by_role('link',name='결과 보기',exact=True).first).to_be_visible(timeout=180000)
    report=page.locator('#runs').get_by_role('link',name='결과 보기',exact=True).first.get_attribute('href')
    page.goto(url+report)
    expect(page.locator('#tab-growth')).to_be_visible()
    expect(page.locator('.test-line')).to_contain_text('초기 AI')
    assert len(page.evaluate("JSON.parse(document.querySelector('#data').textContent).cohorts"))==6
    page.locator('#tab-growth').click()
    expect(page.locator('#countMap button')).to_have_count(12)
    other=browser.new_page()
    assert other.request.get(url+report).status!=200
    assert other.request.get(url+'/api/state').json()['runs']==[]
    page.goto(url)
    expect(page.locator('#notebook a')).to_have_count(1)
    page.locator('a[href="/eramatch"]').click()
    page.locator('#calculate').click(timeout=60000)
    expect(page.locator('#headline')).to_contain_text('25타석',timeout=30000)
    page.goto(url+'/eramatch?mode=common')
    page.locator('#run').click(timeout=60000)
    expect(page.locator('#commonFacts')).to_be_visible(timeout=30000)
    assert not errors,errors
    print('PASS: Render home, training, count report, session isolation, duel and cross-league comparison')
