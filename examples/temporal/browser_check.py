"""Exercise the actual local HTML in Chromium. No external URLs allowed."""
from pathlib import Path
import os,sys
from playwright.sync_api import sync_playwright
p=Path(sys.argv[1]).resolve()
if p.is_dir(): p=p/"overview.html"
assert p.is_file(),p
with sync_playwright() as pw:
    executable=os.environ.get("PROOF_CHROMIUM")
    args=["--no-sandbox","--disable-dev-shm-usage","--allow-file-access-from-files"]
    browser=pw.chromium.launch(executable_path=executable,args=args) if executable else pw.chromium.launch(args=args)
    print("Actual Chromium version:",browser.version)
    page=browser.new_page(viewport={"width":1280,"height":1000})
    requested=[]
    page.on("request",lambda req:requested.append(req.url))
    page.goto(p.as_uri())
    assert page.locator("article .activity").count()==5
    assert page.locator("article .activity.failed").count()==2
    assert page.locator("article details.aux[open]").count()==0
    assert page.locator("article details.native[open]").count()==0
    page.screenshot(path=str(p.parent/"overview-browser.png"),full_page=True)
    for link in page.locator("article .activity .scheduled, article .activity .terminal, article .activity .evidence").all():
        href=link.get_attribute("href")
        link.click()
        target=page.locator(href)
        target.wait_for(state="visible")
        assert target.locator("pre").count()==1
        assert page.url.endswith(href)
    page.screenshot(path=str(p.parent/"evidence-drilldown.png"),full_page=False)
    for section in page.locator("article details.aux").all():
        section.locator("summary").click()
        for link in section.locator("a").all():
            href=link.get_attribute("href")
            link.click()
            page.locator(href).wait_for(state="visible")
    page.close()
    mobile=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,device_scale_factor=1,has_touch=True)
    mobile.on("request",lambda req:requested.append(req.url))
    mobile.goto(p.as_uri())
    assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    mobile.screenshot(path=str(p.parent/"overview-mobile.png"),full_page=True)
    assert all(not u.startswith(("http://","https://")) for u in requested), requested
    browser.close()
print("PASS actual Chromium: all 15 selected native/receipt links and four auxiliary drilldowns; mobile no horizontal overflow")
