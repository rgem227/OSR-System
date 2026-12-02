"""Run with: python tests/browser_category_sync.py (requires Playwright Chromium)."""
import csv
import io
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
        application.app.config['DATABASE'] = str(Path(temp) / 'sync.sqlite')
        application.init_db()
        client = application.app.test_client()
        support.login(client)
        support.seed_categories(client)
        client.post('/api/items', json={'name': '徽章', 'needs_return': True})
        for number in range(3):
            record = client.post('/api/records', json={
                'date': date.today().isoformat(), 'item_name': '徽章', 'quantity': 1, 'person': f'徽章人员{number}',
            }).get_json()
            if number < 2:
                result = client.post('/api/returns/' + record['return_token'], json={
                    'action': 'returned' if number == 0 else 'lost', 'remark': '历史处理',
                })
                assert result.status_code == 200
        manual = client.post('/api/records', json={
            'date': date.today().isoformat(), 'item_name': '笔记本，笔，徽章', 'quantity': 1, 'person': '手工人员',
        }).get_json()['id']
        server = make_server('127.0.0.1', 0, application.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={'width': 1280, 'height': 900})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: dialog.accept())
                page.route('https://cdn.jsdmirror.com/**', lambda route: route.abort())
                support.browser_login(page, base)

                def check_records(category):
                    for tab, panel, selector, table, count, column in (
                        ('records', 'recordsPanel', 'filterCategory', 'recordsTable', 3, 7),
                        ('returns', 'returnsPanel', 'filterReturnCategory', 'returnsTable', 2, 9),
                    ):
                        page.locator(f'[data-tab="{tab}"]').click()
                        page.locator('#' + selector).select_option(label=category)
                        page.locator('#' + panel).get_by_role('button', name='🔍 查询', exact=True).click()
                        expect(page.locator('#' + table + ' tr')).to_have_count(count)
                        expect(page.locator('#' + table + ' tr td:nth-child(' + str(column + 1) + ')')).to_have_text([category] * count)
                        page.evaluate('window.open = url => { window.testExportUrl = url; }')
                        page.locator('#' + panel).get_by_role('button', name='📥 导出', exact=True).click()
                        rows = list(csv.DictReader(io.StringIO(page.request.get(base + page.evaluate('window.testExportUrl')).text().lstrip('\ufeff'))))
                        assert len(rows) == count and all(row['分类'] == category for row in rows)

                page.locator('[data-tab="items"]').click()
                page.locator('#itemsPagination select').select_option('200')
                row = page.locator('#itemsList tr').filter(has=page.get_by_role('cell', name='徽章', exact=True))
                row.get_by_role('button', name='编辑', exact=True).click()
                page.locator('#itemEditCategory').select_option(label='伴手礼')
                page.locator('#itemEditModal').get_by_role('button', name='保存', exact=True).click()
                expect(row).to_contain_text('伴手礼')
                check_records('伴手礼')

                page.locator('[data-tab="items"]').click()
                row.locator('input[type="checkbox"]').check()
                page.locator('#batchItemCategory').select_option(label='宣传册')
                page.get_by_role('button', name='批量调整分类', exact=True).click()
                expect(row).to_contain_text('宣传册')
                check_records('宣传册')

                page.locator('[data-tab="items"]').click()
                page.get_by_role('button', name='分类管理', exact=True).click()
                category_row = page.locator('#categoryList .category-row').filter(has=page.locator('input[aria-label="分类名称：宣传册"]'))
                category_row.locator('input[type="text"]').fill('活动物料')
                category_row.get_by_role('button', name='保存', exact=True).click()
                expect(page.locator('#filterReturnCategory option').filter(has_text='活动物料')).to_have_count(1)
                page.locator('#categoryModal').get_by_role('button', name='关闭', exact=True).click()
                check_records('活动物料')

                records = client.get('/api/records').get_json()
                assert next(r for r in records if r['id'] == manual)['item_category'] == '办公用品'
                assert not errors, errors
                browser.close()
                print(json.dumps({'result': 'PASS', 'single_batch_rename': True, 'lists_and_exports': True, 'page_errors': errors}))
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            application.app.config['DATABASE'] = original


if __name__ == '__main__':
    run()
