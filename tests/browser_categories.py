"""Run with: python tests/browser_categories.py (requires Playwright Chromium)."""
import json
import logging
import sys
import tempfile
import threading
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
        application.app.config["DATABASE"] = str(Path(temp) / "browser.sqlite")
        application.init_db()
        client = application.app.test_client()
        support.login(client)
        categories = support.seed_categories(client)
        support.seed_items(client, categories["办公用品"])
        server = make_server("127.0.0.1", 0, application.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                errors = []
                dialogs = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.accept()))
                # The category UI should also work when the external QR library is unavailable.
                page.route("https://cdn.jsdmirror.com/**", lambda route: route.abort())
                support.browser_login(page, base)
                page.locator('[data-tab="items"]').click()
                page.locator("#itemsPagination select").select_option("200")
                expect(page.locator("#itemsList tr")).to_have_count(16)
                expect(page.locator("#newItemCategory")).to_have_value("1")
                page.get_by_role("button", name="分类管理", exact=True).click()
                expect(page.locator("#categoryList .category-row")).to_have_count(3)

                special_name = '活动物料 "<>&\''
                page.locator("#newCategoryName").fill(special_name)
                page.locator("#categoryModal").get_by_role("button", name="+ 添加分类").click()
                expect(page.locator("#categoryList .category-row")).to_have_count(4)
                page.locator("#newCategoryName").fill("办公用品")
                page.locator("#categoryModal").get_by_role("button", name="+ 添加分类").click()
                expect(page.locator("#categoryMessage")).to_contain_text("已存在")
                page.locator("#categoryModal").get_by_role("button", name="关闭", exact=True).click()

                page.locator("#newItemCategory").select_option(label=special_name)
                page.locator("#newItemName").fill('测试礼盒 "<>&\'')
                page.get_by_role("button", name="+ 添加物品", exact=True).click()
                expect(page.locator("#itemsList tr")).to_have_count(17)
                row = page.locator("#itemsList tr").filter(has_text='测试礼盒 "<>&\'')
                row.get_by_role("button", name="编辑", exact=True).click()
                expect(page.locator("#itemEditInput")).to_have_value('测试礼盒 "<>&\'')
                page.locator("#itemEditCategory").select_option(label="伴手礼")
                page.locator("#itemEditModal").get_by_role("button", name="保存", exact=True).click()
                expect(row).to_contain_text("伴手礼")
                row.locator('input[type="checkbox"]').check()
                expect(page.locator("#selectedItemCount")).to_have_text("已选 1 件")
                page.locator("#batchItemCategory").select_option(label=special_name)
                page.get_by_role("button", name="批量调整分类", exact=True).click()
                expect(row).to_contain_text(special_name)

                page.get_by_role("button", name="分类管理", exact=True).click()
                category_row = page.locator("#categoryList .category-row").filter(has=page.locator('input[aria-label="分类名称：' + '办公用品' + '"]'))
                expect(category_row.get_by_role("button", name="删除", exact=True)).to_be_disabled()
                expect(category_row.get_by_role("button", name="删除", exact=True)).to_have_attribute("title", "分类下有物品，不能删除")
                expect(category_row).to_contain_text("不能删除")
                category_row = page.locator("#categoryList .category-row").nth(3)
                category_row.locator('input[type="text"]').fill("活动礼品")
                category_row.get_by_role("button", name="保存", exact=True).click()
                expect(page.locator("#newItemCategory option").filter(has_text="活动礼品")).to_have_count(1)
                page.locator("#categoryModal").get_by_role("button", name="关闭", exact=True).click()
                expect(row).to_contain_text("活动礼品")
                page.locator("#itemCategoryTabs").get_by_role("button", name="活动礼品（1）", exact=True).click()
                expect(page.locator("#itemsList tr")).to_have_count(1)
                page.locator("#selectAllItems").check()
                expect(page.locator("#selectedItemCount")).to_have_text("已选 1 件")

                page.locator('[data-tab="inventory"]').click()
                page.locator("#inventoryCategory").select_option(label="活动礼品")
                expect(page.locator("#inventoryTable tr")).to_have_count(1)
                expect(page.locator("#inventoryTable")).to_contain_text("活动礼品")

                page.goto(base + "/apply")
                expect(page.locator("#applyCategory option")).to_have_count(5)
                page.locator("#applyCategory").select_option(label="活动礼品")
                page.locator("#itemName").click()
                expect(page.locator("#itemDropdown .dept-option[data-v]")).to_have_count(1)
                page.locator("#itemDropdown .dept-option[data-v]").click()
                page.locator("#person").fill("浏览器测试员")
                page.locator("#department").fill("市场营销中心")
                page.locator("#submitBtn").click()
                expect(page.locator("#successPage")).to_be_visible()

                support.browser_login(page, base)
                page.goto(base + "/records_manage")
                expect(page.locator("#filterCategory option").filter(has_text="活动礼品")).to_have_count(1)
                page.locator("#filterCategory").select_option(label="活动礼品")
                page.get_by_role("button", name="🔍 查询", exact=True).click()
                expect(page.locator("#recordsTable tr")).to_have_count(1)
                expect(page.locator("#recordsTable")).to_contain_text("浏览器测试员")
                page.locator("#recordsTable").get_by_role("button", name="✏️ 编辑", exact=True).click()
                expect(page.locator("#editPerson")).to_have_value("浏览器测试员")
                expect(page.locator("#editDept")).to_have_value("市场营销中心")
                page.locator("#editRemark").fill("分类测试备注")
                page.locator("#editModal").get_by_role("button", name="💾 保存", exact=True).click()
                expect(page.locator("#recordsTable")).to_contain_text("分类测试备注")
                page.evaluate("window.open = function(url) { window.testExportUrl = url; }")
                page.get_by_role("button", name="📥 导出", exact=True).click()
                export_url = page.evaluate("window.testExportUrl")
                assert "category=" in export_url, export_url
                response = page.request.get(base + export_url)
                assert "活动礼品" in response.text()

                # Verify list/export and return filters follow the current item category.
                page.goto(base)
                expect(page.locator("#filterCategory option").filter(has_text="活动礼品")).to_have_count(1)
                page.locator("#filterCategory").select_option(label="活动礼品")
                page.locator("#filterPerson").fill("浏览器测试员")
                page.get_by_role("button", name="🔍 查询", exact=True).first.click()
                expect(page.locator("#recordsTable")).to_contain_text("浏览器测试员")
                page.evaluate("window.open = function(url) { window.testExportUrl = url; }")
                page.locator("#recordsPanel").get_by_role("button", name="📥 导出", exact=True).click()
                export_url = page.evaluate("window.testExportUrl")
                assert "category=" in export_url and "person=" in export_url, export_url
                assert "活动礼品" in page.request.get(base + export_url).text()
                client = application.app.test_client()
                support.login(client)
                category_id = next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == "活动礼品")
                client.post("/api/items", json={"name": "借阅资料", "category_id": category_id, "needs_return": True})
                record = client.post("/api/records", json={"date": "2026-10-20", "item_name": "借阅资料", "quantity": 1, "person": "归还测试员"}).get_json()
                client.patch(f"/api/categories?id={category_id}", json={"name": "活动礼品新版"})
                client.post('/api/returns/' + record["return_token"], json={"action": "returned"})
                page.reload()
                page.locator('[data-tab="returns"]').click()
                expect(page.locator("#filterReturnCategory option").filter(has_text="活动礼品新版")).to_have_count(1)
                page.locator("#filterReturnCategory").select_option(label="活动礼品新版")
                page.locator("#returnsPanel").get_by_role("button", name="🔍 查询", exact=True).click()
                expect(page.locator("#returnsTable")).to_contain_text("归还测试员")
                expect(page.locator("#returnsTable")).to_contain_text("活动礼品")
                page.evaluate("window.open = function(url) { window.testExportUrl = url; }")
                page.locator("#returnsPanel").get_by_role("button", name="📥 导出", exact=True).click()
                assert "活动礼品" in page.request.get(base + page.evaluate("window.testExportUrl")).text()
                screenshot_dir = Path(application.BASE_DIR) / "exports" / "category-preview"
                screenshot_dir.mkdir(parents=True, exist_ok=True)
                page.locator('[data-tab="items"]').click()
                page.locator("#itemsPagination select").select_option("200")
                expect(page.locator("#itemsList tr")).to_have_count(18)
                page.screenshot(path=str(screenshot_dir / "items-desktop.png"), full_page=True)
                page.get_by_role("button", name="分类管理", exact=True).click()
                expect(page.locator("#categoryList .category-row")).to_have_count(4)
                page.screenshot(path=str(screenshot_dir / "categories-desktop.png"))

                mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                mobile.on("pageerror", lambda error: errors.append(str(error)))
                mobile.route("https://cdn.jsdmirror.com/**", lambda route: route.abort())
                mobile.goto(base + "/apply")
                expect(mobile.locator("#applyCategory option")).to_have_count(5)
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                mobile.screenshot(path=str(screenshot_dir / "apply-mobile.png"), full_page=True)
                support.browser_login(mobile, base)
                mobile.locator('[data-tab="items"]').click()
                mobile.get_by_role("button", name="分类管理", exact=True).click()
                expect(mobile.locator("#categoryList .category-row")).to_have_count(4)
                assert mobile.locator("#categoryModal .modal").evaluate("el => el.scrollWidth <= el.clientWidth")
                assert not errors, errors
                assert not dialogs, dialogs
                browser.close()
                print(json.dumps({"result": "PASS", "desktop_and_mobile": True, "page_errors": errors}, ensure_ascii=False))
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            application.app.config["DATABASE"] = original


if __name__ == "__main__":
    run()
