"""Stage five interactions against generated reports in Chromium."""
import json

import pytest

from latex_review.local_history import _readonly_html
from test_report_reading import browser_page, reading_report
from test_review_rounds import generate, manuscript
from test_revision_tools import build, PAPER, OLD, add_comment
from test_review_checklist import create_thread
from test_report_annotations_browser import annotated_page

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.fixture(autouse=True)
def short_interaction_timeout(request):
    for name in ("browser_page", "annotated_page"):
        if name in request.fixturenames:
            page = request.getfixturevalue(name)
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            yield
            assert not errors
            return
    yield


def desk(page, view="tasks"):
    if not page.locator("#review-workspace").is_visible():
        page.locator("#toggle-workspace").click()
    page.locator(f"[data-view={view}]").click()


def command(page, query):
    page.keyboard.press("Control+Shift+p")
    field = page.get_by_role("combobox", name="搜索命令")
    field.fill(query)
    field.press("Enter")
    expect(page.locator("#command-palette")).to_be_hidden()


def mark(page, title, note=""):
    page.wait_for_function("!reviewMotion.sliding")
    page.keyboard.press("Alt+b")
    page.locator("#bookmark-name").fill(title)
    page.locator("#bookmark-note").fill(note)
    target = page.locator("#bookmark-target").input_value()
    page.locator("#bookmark-editor .desk-primary").click()
    return target


@pytest.mark.parametrize("width", [390, 1440])
def test_combined_queue_drilldown_and_live_counts(build, browser_page, width):
    p = browser_page
    p.set_viewport_size(dict(width=width, height=860))
    p.goto(build().single_html.as_uri())
    p.wait_for_function("reviewAnnotations.isReady()")
    total = p.locator(".change-card").count()
    desk(p)
    expect(p.locator("[data-queue=checks]")).to_contain_text("尚未检查")
    p.locator("[data-queue=checks]").click()
    findings = p.locator(".finding").count()
    assert findings > 1
    p.keyboard.press("Escape")
    p.locator("[data-queue=replies]").click()
    add_comment(p, "Reviewer 1\n1. Explain equation\n2. Explain results")
    p.keyboard.press("Escape")
    expect(p.locator(".desk-summary strong")).to_have_text(f"{total+findings+2} 项待办")
    p.locator("[data-queue=changes]").click()
    p.locator(".desk-item").last.click()
    expect(p.locator("#current-change")).to_contain_text(f"第 {total} /")
    assert p.locator("#review-workspace").is_visible() == (width >= 1100)
    desk(p)
    p.locator("#desk-next").click()
    expect(p.locator(".finding[data-located]")).to_be_visible()
    p.locator(".finding[data-located] button").first.click()
    p.keyboard.press("Escape")
    desk(p)
    expect(p.locator(".desk-summary strong")).to_have_text(f"{total+findings+1} 项待办")
    p.locator("[data-queue=replies]").click()
    p.locator(".desk-item").last.click()
    expect(p.locator("#response-sheet blockquote")).to_have_text("Explain results")
    p.locator("#author-response").fill("See Table 1.")
    p.get_by_role("button", name="标记完成").click()
    p.keyboard.press("Escape")
    desk(p)
    expect(p.locator("[data-queue=replies]")).to_contain_text("待办 1 / 2")
    p.reload()
    desk(p)
    expect(p.locator(".desk-summary strong")).to_have_text(f"{total+findings} 项待办")


def test_checked_empty_and_diagnostics_are_distinct(build, browser_page):
    p = browser_page
    p.goto(build("Before", r"See \ref{missing}.").single_html.as_uri())
    desk(p)
    p.locator("[data-queue=checks]").click()
    p.keyboard.press("Escape")
    expect(p.locator("[data-queue=checks]")).to_contain_text("已检查 · 无提示")
    p.locator("[data-queue=issues]").click()
    p.locator(".desk-item").first.click()
    expect(p.locator(".search-target")).to_be_visible()
    p.locator(".desk-group .desk-mini").first.click()
    p.locator(".task-row > button").first.click()
    p.keyboard.press("Escape")
    expect(p.locator("[data-queue=issues]")).to_contain_text("全部完成")


def test_desk_counts_a_thread_only_once_and_visits_review(annotated_page):
    p = annotated_page
    desk(p)
    create_thread(p, "Stable", "An unresolved suggestion", "Changed")
    expect(p.locator("[data-queue=notes]")).to_contain_text("待办 1 / 1")
    p.locator("[data-queue=notes]").click()
    p.locator(".desk-item").click()
    expect(p.locator(".annotation-review[open]")).to_be_visible()
    p.get_by_role("button", name="已修改，待复核").click()
    expect(p.locator(".desk-item")).to_contain_text("待复核")
    p.get_by_role("button", name="复核通过并解决").click()
    expect(p.locator("[data-queue=notes]")).to_contain_text("全部完成")


def test_history_restores_filters_scroll_and_truncates_future(reading_report, browser_page):
    p = browser_page
    p.goto(reading_report.single_html.as_uri())
    p.locator("#toggle-changes").click()
    p.locator("#category-filter").select_option("equation")
    p.locator("#next-change").click()
    p.wait_for_function("!reviewMotion.sliding && !document.getAnimations().some(a => a.id === 'fold')")
    before = p.evaluate("[reviewNavigation.selected(), scrollY]")
    command(p, "仅显示表格")
    expect(p.locator("#category-filter")).to_have_value("table")
    p.keyboard.press("Alt+j")
    expect(p.locator("#category-filter")).to_have_value("equation")
    expect(p.locator("#reading-mode")).to_have_value("full")
    p.wait_for_timeout(150)
    assert p.evaluate("reviewNavigation.selected()") == before[0]
    assert abs(p.evaluate("scrollY")-before[1]) < 3
    p.keyboard.press("Alt+l")
    expect(p.locator("#reading-mode")).to_have_value("context")
    expect(p.locator("#category-filter")).to_have_value("table")
    p.keyboard.press("Alt+j")
    p.locator("#toggle-sections").click()
    p.locator(".section-jump").last.click()
    expect(p.locator("#go-forward")).to_be_disabled()
    desk(p, "history")
    expect(p.locator(".desk-item[aria-current]")).to_contain_text("当前位置")
    p.locator(".desk-item").last.click()
    expect(p.locator("#go-forward")).to_be_enabled()


def test_bookmark_roundtrip_private_backup_readonly_and_export(build, browser_page, tmp_path):
    p = browser_page
    report = build()
    p.goto(report.single_html.as_uri())
    p.wait_for_function("window.reviewAnnotationDeliveryReady===true")
    p.locator("#next-change").click()
    target = mark(p, "Private marker","private-note")
    assert target == p.evaluate("reviewNavigation.selected()")
    desk(p,"marks")
    p.get_by_role("button",name="编辑",exact=True).click()
    p.locator("#bookmark-name").fill("Private equation")
    p.locator("#bookmark-editor .desk-primary").click()
    p.reload()
    expect(p.locator(".desk-item")).to_contain_text("Private equation")
    p.locator(".desk-item").click()
    assert p.evaluate("reviewNavigation.selected()") == target
    p.locator("#reader-tools summary").first.click()
    with p.expect_download() as download:
        p.locator("#review-export").click()
    backup = download.value.path()
    assert json.loads(backup.read_text())["ui"]["bookmarks"][0]["note"] == "private-note"
    html = p.evaluate("reviewAnnotationDelivery.exportHTML()")
    assert "Private equation" not in html and "private-note" not in html
    p.once("dialog", lambda d: d.accept())
    p.get_by_role("button",name="删除",exact=True).click()
    expect(p.locator(".desk-item")).to_have_count(0)
    p.locator("#review-import").set_input_files(backup)
    expect(p.locator(".desk-item")).to_contain_text("Private equation")
    path = tmp_path / "readonly.html"
    path.write_text(_readonly_html(report.html.read_text()))
    p.goto(path.as_uri())
    expect(p.locator("#toggle-workspace")).to_be_hidden()
    expect(p.locator("#review-workspace")).to_have_count(0)


def test_only_reliable_bookmarks_follow_changed_ordinals(generate, browser_page):
    p = browser_page
    first = generate("first", manuscript(1))
    second = generate("second", manuscript(2))
    p.goto(first.single_html.as_uri())
    p.locator("#next-change").click()
    first_id = mark(p,"unchanged")
    p.locator("#next-change").click()
    mark(p,"revised")
    p.goto(second.single_html.as_uri())
    desk(p,"marks")
    expect(p.locator(".desk-item")).to_have_count(1)
    expect(p.locator(".desk-item")).to_contain_text("unchanged")
    p.locator(".desk-item").click()
    assert p.evaluate("reviewNavigation.selected()") != first_id
    expect(p.locator(".inline-change[open]")).to_contain_text("multiscale")


def test_position_link_handles_old_side_and_wrong_report(build, browser_page):
    p = browser_page
    p.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>window.copied=s}})")
    report = build()
    p.goto(report.single_html.as_uri())
    p.keyboard.press("Alt+b")
    select = p.locator("#bookmark-target")
    target = p.locator(".preview-side[data-side=old] .node-equation").first.get_attribute("id")
    select.select_option(target)
    p.locator("#place-link").click()
    url = p.evaluate("window.copied")
    p.keyboard.press("Escape")
    p.goto(url)
    expect(p.locator("#layout-mode")).to_have_value("compare")
    expect(p.locator(".search-target")).to_have_attribute("id",target)
    p.goto(url.split("#")[0]+"#place=wrong/"+target)
    expect(p.locator("#review-feedback")).to_contain_text("其他版本")


def test_preferences_and_shortcuts_apply_across_reports(build, browser_page):
    p = browser_page
    p.goto(build().single_html.as_uri())
    desk(p)
    p.locator("#desk-options").click()
    p.locator("#pref-theme").select_option("system")
    p.emulate_media(color_scheme="dark")
    expect(p.locator("html")).to_have_attribute("data-theme","night")
    p.locator("#pref-preset").select_option("relaxed")
    p.locator("#pref-original").select_option("sans")
    p.get_by_text("差异标记",exact=True).click()
    p.locator("#pref-palette").select_option("accessible")
    p.get_by_text("自定义快捷键",exact=True).click()
    p.locator("#pref-next-change").select_option("N")
    p.locator("#reader-preferences .desk-primary").click()
    p.goto(build(OLD, PAPER.replace("CNN","DNN")).single_html.as_uri())
    expect(p.locator("html")).to_have_attribute("data-theme","night")
    expect(p.locator("html")).to_have_attribute("data-palette","accessible")
    expect(p.locator(".preview-side[data-side=new]")).to_have_css("font-size","20px")
    p.keyboard.press("Alt+ArrowDown")
    assert p.evaluate("reviewNavigation.selected()") is None
    p.keyboard.press("Alt+n")
    expect(p.locator("#current-change")).to_contain_text("第 1 /")
    p.locator(".inline-change[open] textarea").press("Alt+n")
    expect(p.locator("#current-change")).to_contain_text("第 1 /")
    command(p,"偏好")
    p.locator("#reset-preferences").click()
    expect(p.locator("html")).to_have_attribute("data-theme","light")


def test_command_palette_and_print_are_separate(browser_page, reading_report):
    p = browser_page
    p.goto(reading_report.single_html.as_uri())
    p.evaluate("() => { window.print=async()=>{window.printCalls=(window.printCalls||0)+1}; }")
    p.keyboard.press("Control+Shift+p")
    expect(p.locator("#command-palette")).to_be_visible()
    p.keyboard.press("ArrowDown")
    expect(p.locator("#cmd-1")).to_have_attribute("aria-selected","true")
    p.keyboard.press("Escape")
    p.keyboard.press("Meta+Shift+p")
    expect(p.locator("#command-palette")).to_be_visible()
    p.keyboard.press("Escape")
    assert not p.evaluate("window.printCalls")
    p.keyboard.press("Control+p")
    assert p.evaluate("window.printCalls")==1


def test_resizable_rail_and_mobile_sheet(browser_page, reading_report):
    p = browser_page
    p.goto(reading_report.single_html.as_uri())
    desk(p)
    rail = p.locator("#review-workspace")
    grip = rail.locator("[role=separator]")
    box = grip.bounding_box()
    p.mouse.move(box["x"]+4,box["y"]+10)
    p.mouse.down()
    p.mouse.move(404,box["y"]+10,steps=4)
    p.mouse.up()
    expect(grip).to_have_attribute("aria-valuenow","404")
    grip.press("ArrowRight")
    expect(grip).to_have_attribute("aria-valuenow","424")
    p.reload()
    expect(rail).to_be_visible()
    expect(grip).to_have_attribute("aria-valuenow","424")
    p.set_viewport_size(dict(width=390,height=820))
    expect(rail).to_be_hidden()
    desk(p)
    assert rail.bounding_box()["y"] > 0
    for width in [320,360,390,430,768,920,1100,1440]:
        p.set_viewport_size(dict(width=width,height=820))
        # The margin cards are laid out by ResizeObserver on the next animation frame.
        p.wait_for_function("document.documentElement.scrollWidth<=innerWidth")
        assert rail.evaluate("e=>e.scrollWidth<=e.clientWidth")
    p.locator("#desk-close").click()
    expect(rail).to_be_hidden()


def test_direct_links_in_desk_and_click_history(build, browser_page):
    p = browser_page
    p.goto(build().single_html.as_uri())
    desk(p)
    p.locator("[data-queue=checks]").click()
    p.keyboard.press("Escape")
    p.locator("[data-queue=checks]").click()
    p.locator(".desk-links button").first.click()
    expect(p.locator(".search-target")).to_contain_text("95.2%")
    p.locator("[data-queue=replies]").click()
    add_comment(p, "Reviewer 1\n1. Check formula.")
    p.get_by_role("button", name="＋ 关联修改").click()
    p.locator(".response-picker button").first.click()
    p.keyboard.press("Escape")
    p.locator("[data-queue=replies]").click()
    p.locator(".desk-links button").first.click()
    expect(p.locator("#current-change")).to_contain_text("第 1 /")
    expect(p.locator(".search-target")).to_have_count(0)
    p.keyboard.press("Alt+j")
    expect(p.locator(".search-target")).to_contain_text("95.2%")
    p.keyboard.press("Alt+l")
    expect(p.locator("#current-change")).to_contain_text("第 1 /")


def test_position_link_uses_resident_paper_url(browser_page, build):
    from latex_review.ui import local_template
    p = browser_page
    report = build()
    url = "http://paper.test/papers/abc/diff/"
    shell = (local_template("local_report.html").replace("__WORKER_BASE__", "worker")
             .replace("__GENERATION__", "1").replace("__TITLE__", "Test paper"))

    def serve(route):
        if route.request.url == url:
            return route.fulfill(content_type="text/html", body=shell)
        if route.request.url == url+"worker/report.html":
            return route.fulfill(content_type="text/html", body=report.single_html.read_text())
        return route.abort()

    p.route("http://paper.test/**", serve)
    p.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>window.copied=s}})")
    p.goto(url)
    frame = p.frame_locator("iframe")
    frame.locator("#next-change").click()
    p.keyboard.press("Alt+b")
    frame.locator("#place-link").click()
    link = p.frames[1].evaluate("window.copied")
    assert link.startswith(url+"#place=")
    p.keyboard.press("Escape")
    frame.locator("#next-change").click()
    expect(frame.locator("#current-change")).to_contain_text("第 2 /")
    p.goto(link)
    expect(frame.locator("#current-change")).to_contain_text("第 1 /")
