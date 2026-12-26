import re
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def check_layout(page):
    assert page.locator("main").evaluate("e => e.scrollWidth <= e.clientWidth")
    assert page.locator(".composer").evaluate("e => e.scrollWidth <= e.clientWidth")
    for button in page.locator("button:visible").all():
        box = button.bounding_box()
        assert box["x"] >= -1 and box["x"] + box["width"] <= page.viewport_size["width"] + 1


def verify(browser):
    page = browser.new_page(viewport={"width": 1350, "height": 810}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://127.0.0.1:18787/")
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    textbox = page.get_by_role("textbox", name="输入消息")
    expect(page.locator(".model")).not_to_be_empty()
    check_layout(page)
    button("收起会话栏").click()
    button("展开会话栏").click()
    button("跟随系统").click()
    page.get_by_role("menuitem", name="深色").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    button("执行详情").click()
    expect(page.locator(".inspector")).to_be_visible()
    button("关闭执行详情").click()
    for width in [1024, 768, 390, 320]:
        page.set_viewport_size({"width": width, "height": 740})
        expect(page.locator(".sidebar")).to_have_count(int(width > 960))
        check_layout(page)
    button("展开会话栏").click()
    button("收起会话栏").click()
    button("汇总实验").click()
    if page.get_by_text("实验文件", exact=True).is_visible():
        button("experiment_b2.jsonl").click()
    expect(page.get_by_text("本地预览", exact=True)).to_be_visible()
    expect(page.locator(".stats")).to_contain_text("60%")
    expect(page.locator(".stats")).to_contain_text("10,000 Token")
    button("在对话中使用此实验").click()
    page.get_by_title("移除实验文件").click()
    textbox.fill("")
    print("本地预览、主题、侧栏和移动端布局通过", flush=True)

    # 使用独立空白会话，仅发送公开算术题。
    page.set_viewport_size({"width": 1380, "height": 810})
    expect(page.locator(".sidebar")).to_be_visible()
    question = "请用 Markdown 加粗，仅回复 12 乘以 17 的结果。"
    textbox.fill(question)
    textbox.press("Enter")
    expect(page.locator(".markdown strong")).to_have_text("204", timeout=40000)
    expect(page.locator(".actions")).to_contain_text("Token", timeout=10000)
    button("查看本轮执行详情").click()
    expect(page.locator(".inspector")).to_contain_text("已完成")
    check_layout(page)
    page.reload()
    expect(page.locator(".markdown strong")).to_have_text("204")
    button("查看本轮执行详情").click()
    expect(page.locator(".inspector")).to_contain_text("Token")
    print("真实模型、Markdown、执行记录、历史恢复通过", flush=True)
    button("关闭执行详情").click()
    textbox.fill("请计算一到一百的总和。")
    button("发送消息").click()
    button("停止生成").click()
    expect(page.get_by_text("已停止生成，本轮未保存。")).to_be_visible()
    page.reload()
    expect(page.locator("article")).to_have_count(1)
    page.locator(".more").first.click()
    page.get_by_role("menuitem", name="重命名").click()
    name = "验证会话 " + uuid4().hex[:8]
    page.get_by_label("会话标题").fill(name)
    button("保存").click()
    expect(page.locator("h1")).to_have_text(name)
    button("新建对话").click()
    page.get_by_label("搜索会话").fill(name)
    button(name).click()
    expect(page.locator(".markdown strong")).to_have_text("204")
    button("管理会话 " + name).click()
    page.get_by_role("menuitem", name="删除会话").click()
    button("确认删除").click()
    expect(page.locator("h1")).to_have_text("新对话")
    expect(page.get_by_role("button", name=re.compile(name))).to_have_count(0)
    assert not errors, errors
    print("停止生成、会话重命名、搜索、删除通过")
    page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        verify(browser)
        browser.close()
