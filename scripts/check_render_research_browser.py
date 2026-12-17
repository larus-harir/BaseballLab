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
    page.locator('a[href="/match"]').click(timeout=120000)
    expect(page.locator('#testScores')).to_contain_text('232승 200패')
    page.locator('#transfer summary').click()
    expect(page.locator('#testRows tr')).to_have_count(3)
    page.get_by_role('link',name='새 학습').click()
    expect(page.locator('#trainBtn')).to_be_enabled(timeout=60000)
    expect(page.locator('#corpusKBO')).to_be_checked()
    page.locator('#extraYear').select_option('2025')
    page.locator('#episodes').fill('256')
    page.locator('#trainBtn').click()
    expect(page.locator('#cancelBtn')).to_be_visible()
    job=page.request.get(url+'/api/state').json()['job']
    assert not job.get('report')
    assert page.request.get(url+'/reports/'+job['id']+'/result/report.html').status==404
    parallel=browser.new_page(viewport={'width':1280,'height':840})
    parallel.on('pageerror',lambda error:errors.append(str(error)))
    parallel.goto(url+'/manager')
    parallel.get_by_role('button',name='커리어 시작').click()
    parallel.locator('#quick-draft').click()
    parallel.locator('#advance-series').click()
    expect(parallel.locator('#game-report')).to_be_visible()
    parallel.goto(url+'/eramatch')
    parallel.locator('#calculate').click()
    expect(parallel.locator('#hitRange')).to_contain_text('안타 수')
    parallel.goto(url+'/match/integrated')
    expect(parallel.locator('.test-line')).to_contain_text('328승')
    assert page.request.get(url+'/healthz').ok
    page.reload()
    expect(page.locator('#runs').get_by_role('link',name='결과 보기',exact=True).first).to_be_visible(timeout=180000)
    report=page.locator('#runs').get_by_role('link',name='결과 보기',exact=True).first.get_attribute('href')
    page.goto(url+report)
    page.reload()
    assert page.request.get(url+report.replace('report.html','overview.html')).ok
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
    print('PASS: Render home, transfer study, concurrent career, training, count report, session isolation, duel and cross-league comparison')
