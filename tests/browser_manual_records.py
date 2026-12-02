"""Run with: python tests/browser_manual_records.py (requires Playwright Chromium)."""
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
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    original = application.app.config['DATABASE']
    with tempfile.TemporaryDirectory() as temp:
        application.app.config['DATABASE'] = str(Path(temp) / 'manual.sqlite')
        application.init_db()
        client = application.app.test_client()
        support.login(client)
        categories = support.seed_categories(client)
        office = categories['办公用品']
        gift = categories['伴手礼']
        support.seed_items(client, office)
        client.patch(f'/api/categories?id={gift}', json={'project_info_required': True})
        client.post('/api/items', json={'name': '受控礼盒', 'category_id': gift,
                                      'stock_enabled': True, 'stock_qty': 2, 'needs_return': True})
        server = make_server('127.0.0.1', 0, application.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(viewport={'width': 390, 'height': 844})
                context.route('https://cdn.jsdmirror.com/**', lambda route: route.abort())
                errors = []
                context.on('page', lambda page: page.on('pageerror', lambda error: errors.append(str(error))))
                context.on('dialog', lambda dialog: dialog.accept())
                phone = context.new_page()
                phone.goto(base + '/apply')
                expect(phone.locator('#applyCategory option')).to_have_count(4)
                phone.locator('#applyCategory').select_option(str(gift))
                phone.locator('#itemName').fill('手工用品 "<>&\'')
                expect(phone.locator('#itemCategoryHint')).to_contain_text('未匹配到已有物品，将按办公用品登记')
                expect(phone.locator('#applyProjectFields')).to_be_hidden()
                phone.locator('#person').fill('手工测试员')
                phone.locator('#department').fill('测试部门')
                phone.locator('#submitBtn').click()
                expect(phone.locator('#successPage')).to_be_visible()
                record = client.get('/api/records').get_json()[0]
                assert record['item_category'] == '办公用品' and record['item_id'] is None
                assert not any(i['name'] == record['item_name'] for i in client.get('/api/items').get_json())

                editor = context.new_page()
                editor.set_viewport_size({'width': 1280, 'height': 900})
                support.browser_login(editor, base)
                editor.goto(base + '/records_manage')
                expect(editor.locator('#editItemOptions option')).to_have_count(17)
                editor.locator('#recordsTable').get_by_role('button', name='✏️ 编辑', exact=True).click()
                expect(editor.locator('#editItem')).to_have_value(record['item_name'])
                editor.locator('#editItem').fill('更名后的手工用品')
                expect(editor.locator('#editItemHint')).to_contain_text('办公用品')
                editor.locator('#editRemark').fill('手工记录可更名')
                editor.locator('#editModal').get_by_role('button', name='💾 保存', exact=True).click()
                expect(editor.locator('#recordsTable')).to_contain_text('更名后的手工用品')

                phone.get_by_role('button', name='继续领用', exact=True).click()
                # The browser has the old office rule. Backend rejection must reveal required fields.
                client.patch(f'/api/categories?id={office}', json={'project_info_required': True})
                phone.locator('#itemName').fill('新的手工用品')
                phone.locator('#person').fill('项目手工测试员')
                phone.locator('#department').fill('测试部门')
                expect(phone.locator('#applyProjectFields')).to_be_hidden()
                phone.locator('#submitBtn').click()
                expect(phone.locator('#applyProjectFields')).to_be_visible()
                phone.locator('#projectCode').fill('001-M')
                phone.locator('#projectName').fill('手工项目')
                phone.locator('#projectManager').fill('王经理')
                phone.locator('#submitBtn').click()
                expect(phone.locator('#successPage')).to_be_visible()
                assert len(client.get('/api/records').get_json()) == 2

                editor.reload()
                expect(editor.locator('#recordsTable tr')).to_have_count(2)
                old_row = editor.locator('#recordsTable tr').filter(has_text='更名后的手工用品')
                old_row.get_by_role('button', name='✏️ 编辑', exact=True).click()
                assert not editor.locator('#editProjectCode').evaluate('el => el.required')
                editor.locator('#editRemark').fill('旧记录仍不补项目资料')
                editor.locator('#editModal').get_by_role('button', name='💾 保存', exact=True).click()
                expect(old_row).to_contain_text('旧记录仍不补项目资料')
                old_row.get_by_role('button', name='✏️ 编辑', exact=True).click()
                editor.locator('#editItem').fill('受控礼盒')
                expect(editor.locator('#editItemHint')).to_contain_text('伴手礼')
                assert editor.locator('#editProjectCode').evaluate('el => el.required')
                editor.locator('#editProjectCode').fill('002-G')
                editor.locator('#editProjectName').fill('礼盒项目')
                editor.locator('#editProjectManager').fill('李经理')
                editor.locator('#editModal').get_by_role('button', name='💾 保存', exact=True).click()
                expect(editor.locator('#recordsTable')).to_contain_text('受控礼盒')
                updated = next(r for r in client.get('/api/records').get_json() if r['id'] == record['id'])
                assert updated['return_status'] == 'pending' and updated['item_category'] == '伴手礼'
                assert next(i['stock_qty'] for i in client.get('/api/items').get_json() if i['name'] == '受控礼盒') == 1

                phone.get_by_role('button', name='继续领用', exact=True).click()
                # Category filtering is for suggestions; exact names use their actual category.
                phone.locator('#applyCategory').select_option(str(office))
                phone.locator('#itemName').fill('受控礼盒')
                expect(phone.locator('#itemCategoryHint')).to_contain_text('伴手礼')
                expect(phone.locator('#applyProjectFields')).to_be_visible()
                assert phone.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                screenshots = Path(application.BASE_DIR) / 'exports' / 'manual-preview'
                screenshots.mkdir(parents=True, exist_ok=True)
                phone.locator('#itemName').fill('未建档的临时用品')
                phone.screenshot(path=str(screenshots / 'manual-mobile.png'), full_page=True)
                assert not errors, errors
                browser.close()
                print(json.dumps({'result': 'PASS', 'manual_submit_edit': True, 'stale_rule': True,
                                  'stock_and_category': True, 'page_errors': errors}))
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            application.app.config['DATABASE'] = original


if __name__ == '__main__':
    run()
