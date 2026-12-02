"""Run with: python tests/browser_projects.py (requires Playwright Chromium)."""
import json
import logging
import sys
import tempfile
import threading
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

import app as application
from tests import support


def run():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    original = application.app.config["DATABASE"]
    with tempfile.TemporaryDirectory() as temp:
        application.app.config["DATABASE"] = str(Path(temp) / "projects.sqlite")
        application.init_db()
        client = application.app.test_client()
        support.login(client)
        support.seed_categories(client)
        gift = next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == "伴手礼")
        client.post("/api/items", json={"name": "项目礼盒", "category_id": gift, "stock_enabled": True, "stock_qty": 5, "needs_return": True})
        client.post("/api/records", json={"date": date.today().isoformat(), "item_name": "项目礼盒", "quantity": 1, "person": "历史测试员"})
        server = make_server("127.0.0.1", 0, application.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(viewport={"width": 1280, "height": 900})
                context.route("https://cdn.jsdmirror.com/**", lambda route: route.abort())
                errors, dialogs = [], []
                context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
                context.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.accept()))
                admin = context.new_page()
                phone = context.new_page()
                phone.set_viewport_size({"width": 390, "height": 844})
                phone.goto(base + "/apply")
                expect(phone.locator("#applyCategory option")).to_have_count(4)
                phone.locator("#itemName").fill("项目礼盒")
                phone.locator("#itemDropdown .dept-option[data-v]").click()
                expect(phone.locator("#applyProjectFields")).to_be_hidden()
                phone.locator("#person").fill("项目测试员")
                phone.locator("#department").fill("市场营销中心")

                support.browser_login(admin, base)
                admin.locator('[data-tab="items"]').click()
                admin.get_by_role("button", name="分类管理", exact=True).click()
                row = admin.locator("#categoryList .category-row").filter(has=admin.locator('input[aria-label="分类名称：伴手礼"]'))
                expect(row.locator('input[type="checkbox"]')).not_to_be_checked()
                row.locator('input[type="checkbox"]').check()
                row.get_by_role("button", name="保存", exact=True).click()
                expect(row.locator('input[type="checkbox"]')).to_be_checked()
                admin.wait_for_function("itemCategories.some(c => c.name === '伴手礼' && c.project_info_required === 1)")
                # The phone loaded the old rule; server validation must reveal the newly required fields.
                phone.locator("#submitBtn").click()
                expect(phone.locator("#applyProjectFields")).to_be_visible()
                expect(phone.locator("#projectCode")).to_have_attribute("required", "")
                assert len(client.get("/api/records").get_json()) == 1
                assert next(i["stock_qty"] for i in client.get("/api/items").get_json() if i["name"] == "项目礼盒") == 4
                phone.locator("#submitBtn").click()
                assert phone.locator("#projectCode").evaluate("el => !el.validity.valid")
                phone.locator("#projectCode").fill("001-A")
                phone.locator("#projectName").fill('城市项目 "<>&\'')
                phone.locator("#projectManager").fill("李经理")
                screenshots = Path(application.BASE_DIR) / "exports" / "project-preview"
                screenshots.mkdir(parents=True, exist_ok=True)
                phone.screenshot(path=str(screenshots / "apply-project-mobile.png"), full_page=True)
                assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                admin.screenshot(path=str(screenshots / "category-project-desktop.png"))
                phone.locator("#submitBtn").click()
                expect(phone.locator("#successPage")).to_be_visible()
                record = next(r for r in client.get("/api/records").get_json() if r["person"] == "项目测试员")
                assert record["project_code"] == "001-A" and record["project_info_required"] == 1
                phone.get_by_role("button", name="继续领用").click()
                expect(phone.locator("#applyProjectFields")).to_be_hidden()
                phone.locator("#applyCategory").select_option(label="伴手礼")
                phone.locator("#itemName").click()
                phone.locator("#itemDropdown .dept-option[data-v]").click()
                expect(phone.locator("#applyProjectFields")).to_be_visible()
                phone.locator("#projectCode").fill("不应带入其他分类")
                phone.locator("#applyCategory").select_option(label="办公用品")
                expect(phone.locator("#applyProjectFields")).to_be_hidden()
                expect(phone.locator("#projectCode")).to_have_value("")
                expect(phone.locator("#projectCode")).to_be_disabled()

                editor = context.new_page()
                support.browser_login(editor, base)
                editor.goto(base + "/records_manage")
                expect(editor.locator("#editItemOptions option").filter(has_text="项目礼盒")).to_have_count(1)
                editor.locator("#filterPerson").fill("历史测试员")
                editor.get_by_role("button", name="🔍 查询", exact=True).click()
                expect(editor.locator("#recordsTable")).to_contain_text("历史测试员")
                editor.locator("#recordsTable tr").filter(has_text="历史测试员").get_by_role("button", name="✏️ 编辑", exact=True).click()
                assert not editor.locator("#editProjectCode").evaluate("el => el.required")
                editor.locator("#editRemark").fill("旧记录不补填项目")
                editor.locator("#editModal").get_by_role("button", name="💾 保存", exact=True).click()
                expect(editor.locator("#recordsTable")).to_contain_text("旧记录不补填项目")

                # Turn the rule off; existing required records must still enforce their saved rule.
                row.locator('input[type="checkbox"]').uncheck()
                row.get_by_role("button", name="保存", exact=True).click()
                admin.wait_for_function("itemCategories.some(c => c.name === '伴手礼' && c.project_info_required === 0)")
                editor.locator("#filterPerson").fill("项目测试员")
                editor.locator("#filterProject").fill("001")
                editor.get_by_role("button", name="🔍 查询", exact=True).click()
                expect(editor.locator("#recordsTable")).to_contain_text("001-A")
                editor.locator("#recordsTable tr").filter(has_text="项目测试员").get_by_role("button", name="✏️ 编辑", exact=True).click()
                expect(editor.locator("#editProjectCode")).to_have_value("001-A")
                assert editor.locator("#editProjectCode").evaluate("el => el.required")
                editor.locator("#editProjectManager").fill("")
                editor.locator("#editModal").get_by_role("button", name="💾 保存", exact=True).click()
                expect(editor.locator("#editModal")).to_be_visible()
                assert dialogs == ["请填写项目编码、项目名称、项目经理"], dialogs
                editor.locator("#editProjectManager").fill("王经理")
                editor.locator("#editModal").get_by_role("button", name="💾 保存", exact=True).click()
                expect(editor.locator("#recordsTable")).to_contain_text("王经理")
                editor.evaluate("window.open = url => window.testExportUrl = url")
                editor.get_by_role("button", name="📥 导出", exact=True).click()
                export_url = editor.evaluate("window.testExportUrl")
                assert "project_keyword=" in export_url
                assert "王经理" in editor.request.get(base + export_url).text()

                returned = context.new_page()
                returned.goto(base + "/return/" + record["return_token"])
                expect(returned.locator("#projectCode")).to_have_text("001-A")
                expect(returned.locator("#projectManager")).to_have_text("王经理")
                returned.get_by_role("button", name="确认归还", exact=True).click()
                expect(returned.locator("#successTitle")).to_have_text("归还成功")
                admin.locator("#categoryModal").get_by_role("button", name="关闭", exact=True).click()
                admin.locator('[data-tab="returns"]').click()
                admin.locator("#filterReturnProject").fill("王经理")
                admin.locator("#returnsPanel").get_by_role("button", name="🔍 查询", exact=True).click()
                expect(admin.locator("#returnsTable")).to_contain_text("王经理")
                admin.evaluate("window.open = url => window.testExportUrl = url")
                admin.locator("#returnsPanel").get_by_role("button", name="📥 导出", exact=True).click()
                assert "王经理" in admin.request.get(base + admin.evaluate("window.testExportUrl")).text()
                admin.locator('[data-tab="records"]').click()
                admin.locator("#filterProject").fill("城市项目")
                admin.locator("#recordsPanel").get_by_role("button", name="🔍 查询", exact=True).click()
                expect(admin.locator("#recordsTable")).to_contain_text("王经理")
                admin.locator("#recordsPanel").get_by_role("button", name="📥 导出", exact=True).click()
                assert "project_keyword=" in admin.evaluate("window.testExportUrl")
                assert not errors, errors
                browser.close()
                print(json.dumps({"result": "PASS", "desktop_and_mobile": True, "stale_rules": True, "history_and_returns": True, "page_errors": errors}))
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            application.app.config["DATABASE"] = original


if __name__ == "__main__":
    run()
