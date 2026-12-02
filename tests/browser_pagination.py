"""Run with: python tests/browser_pagination.py (requires Playwright Chromium)."""
import csv
import io
import json
import logging
import sqlite3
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


def check_sizes(page, pager_id, table_id, total):
    pager = page.locator('#' + pager_id)
    expect(pager.locator('select')).to_have_value('10')
    expect(page.locator('#' + table_id + ' tr')).to_have_count(10)
    expect(pager.locator('.pagination-total')).to_contain_text(f'共 {total} 条')
    for size in (20, 30, 50, 100, 200):
        pager.locator('select').select_option(str(size))
        expect(page.locator('#' + table_id + ' tr')).to_have_count(size)
        expect(pager.locator('.pagination-position')).to_contain_text('第 1 /')
    pager.get_by_role('button', name='末页', exact=True).click()
    expect(page.locator('#' + table_id + ' tr')).to_have_count(total - 200)
    expect(pager.get_by_role('button', name='下一页', exact=True)).to_be_disabled()
    pager.locator('select').select_option('10')
    expect(pager.locator('.pagination-position')).to_contain_text('第 1 /')
    expect(pager.get_by_role('button', name='上一页', exact=True)).to_be_disabled()
    first_row = page.locator('#' + table_id + ' tr').first.inner_text()
    pager.get_by_role('button', name='下一页', exact=True).click()
    assert page.locator('#' + table_id + ' tr').first.inner_text() != first_row
    pager.get_by_role('button', name='上一页', exact=True).click()
    assert page.locator('#' + table_id + ' tr').first.inner_text() == first_row
    pager.locator('input').fill('3')
    pager.get_by_role('button', name='跳转', exact=True).click()
    expect(pager.locator('.pagination-position')).to_contain_text('第 3 /')
    pager.get_by_role('button', name='首页', exact=True).click()


def check_export(page, base, panel_id, total):
    page.evaluate('window.open = function(url) { window.testExportUrl = url; }')
    page.locator('#' + panel_id).get_by_role('button', name='📥 导出', exact=True).click()
    response = page.request.get(base + page.evaluate('window.testExportUrl'))
    assert response.ok
    assert len(list(csv.reader(io.StringIO(response.text())))) == total + 1


def run():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    original = application.app.config['DATABASE']
    with tempfile.TemporaryDirectory() as temp:
        database = str(Path(temp) / 'pagination.sqlite')
        application.app.config['DATABASE'] = database
        application.init_db()
        client = application.app.test_client()
        support.login(client)
        support.seed_categories(client)
        today = date.today().isoformat()
        with sqlite3.connect(database) as conn:
            initial_items = conn.execute('SELECT COUNT(*) FROM items').fetchone()[0]
            for number in range(205):
                name = f'分页物品{number:03d}'
                category_id, category = (2, '伴手礼') if number < 11 else (1, '办公用品')
                item_id = conn.execute(
                    'INSERT INTO items (name, category, category_id) VALUES (?, ?, ?)',
                    (name, category, category_id),
                ).lastrowid
                record_id = conn.execute('''
                    INSERT INTO records (date, item_name, item_id, item_category, quantity,
                        unit, department, person, project_code, project_name, project_manager,
                        return_status)
                    VALUES (?, ?, ?, ?, 1, '个', '测试部门', ?, ?, '分页项目', '分页经理', 'returned')
                ''', (today, name, item_id, category, f'分页人员{number:03d}',
                      '尾页' if number < 11 else '普通')).lastrowid
                conn.execute('''
                    INSERT INTO return_records (record_id, item_id, item_name, item_category,
                        quantity, unit, department, person, issue_date, return_date, result)
                    VALUES (?, ?, ?, ?, 1, '个', '测试部门', ?, ?, ?, 'returned')
                ''', (record_id, item_id, name, category, f'分页人员{number:03d}', today, today))
        conn.close()
        server = make_server('127.0.0.1', 0, application.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(viewport={'width': 1280, 'height': 900})
                context.route('https://cdn.jsdmirror.com/**', lambda route: route.abort())
                errors = []
                context.on('page', lambda page: page.on('pageerror', lambda error: errors.append(str(error))))
                context.on('dialog', lambda dialog: dialog.accept())
                page = context.new_page()
                support.browser_login(page, base)
                check_sizes(page, 'recordsPagination', 'recordsTable', 205)
                check_export(page, base, 'recordsPanel', 205)
                page.locator('#recordsPagination [data-page="last"]').click()
                page.locator('#filterProject').fill('尾页')
                page.locator('#recordsPanel').get_by_role('button', name='🔍 查询', exact=True).click()
                expect(page.locator('#recordsPagination .pagination-position')).to_have_text('第 1 / 2 页')
                check_export(page, base, 'recordsPanel', 11)
                page.locator('#filterProject').fill('不存在的项目')
                page.locator('#recordsPanel').get_by_role('button', name='🔍 查询', exact=True).click()
                expect(page.locator('#recordsTable')).to_contain_text('暂无记录')
                expect(page.locator('#recordsPagination .pagination-total')).to_have_text('共 0 条，显示 0–0 条')
                expect(page.locator('#recordsPagination [data-page="next"]')).to_be_disabled()

                page.locator('[data-tab="returns"]').click()
                check_sizes(page, 'returnsPagination', 'returnsTable', 205)
                check_export(page, base, 'returnsPanel', 205)
                page.locator('#returnsPagination [data-page="next"]').click()
                page.locator('#returnsTable tr').first.get_by_role('button', name='编辑备注', exact=True).click()
                page.locator('#remarkInput').fill('第二页归还备注')
                page.locator('#remarkModal').get_by_role('button', name='保存', exact=True).click()
                expect(page.locator('#returnsTable')).to_contain_text('第二页归还备注')
                expect(page.locator('#returnsPagination .pagination-position')).to_have_text('第 2 / 21 页')
                page.locator('#filterReturnProject').fill('尾页')
                page.locator('#returnsPanel').get_by_role('button', name='🔍 查询', exact=True).click()
                expect(page.locator('#returnsPagination .pagination-position')).to_have_text('第 1 / 2 页')
                check_export(page, base, 'returnsPanel', 11)

                page.locator('[data-tab="items"]').click()
                check_sizes(page, 'itemsPagination', 'itemsList', initial_items + 205)
                page.locator('#selectAllItems').check()
                expect(page.locator('#selectedItemCount')).to_have_text('已选 10 件')
                page.locator('#itemsPagination [data-page="next"]').click()
                expect(page.locator('#selectedItemCount')).to_have_text('已选 0 件')
                expect(page.locator('#selectAllItems')).not_to_be_checked()
                page.locator('#itemCategoryTabs').get_by_role('button', name='伴手礼（11）', exact=True).click()
                expect(page.locator('#itemsPagination .pagination-position')).to_have_text('第 1 / 2 页')
                page.locator('#itemsPagination [data-page="last"]').click()
                expect(page.locator('#itemsList tr')).to_have_count(1)
                page.locator('#itemsList').get_by_role('button', name='删除', exact=True).click()
                expect(page.locator('#itemsPagination .pagination-position')).to_have_text('第 1 / 1 页')
                expect(page.locator('#itemsList tr')).to_have_count(10)
                page.locator('#itemCategoryTabs').get_by_role('button', name='宣传册（0）', exact=True).click()
                expect(page.locator('#itemsList')).to_contain_text('该分类暂无物品')
                expect(page.locator('#itemsPagination .pagination-total')).to_have_text('共 0 条，显示 0–0 条')

                support.browser_login(page, base)
                page.goto(base + '/records_manage')
                check_sizes(page, 'recordsPagination', 'recordsTable', 205)
                # Processed return records cannot be edited/deleted; add valid active issues.
                for number in range(11):
                    response = page.request.post(base + '/api/records', data={
                        'date': today, 'item_name': '笔记本', 'quantity': 1,
                        'person': f'可编辑人员{number:03d}', 'project_code': '可编辑',
                    })
                    assert response.ok, response.text()
                page.locator('#filterProject').fill('可编辑')
                page.get_by_role('button', name='🔍 查询', exact=True).click()
                expect(page.locator('#recordsPagination .pagination-position')).to_have_text('第 1 / 2 页')
                page.locator('#recordsPagination [data-page="next"]').click()
                expect(page.locator('#recordsTable tr')).to_have_count(1)
                person = page.locator('#recordsTable tr').first.locator('td').nth(5).inner_text()
                page.locator('#recordsTable tr').first.get_by_role('button', name='✏️ 编辑', exact=True).click()
                expect(page.locator('#editPerson')).to_have_value(person)
                page.locator('#editRemark').fill('第二页领用备注')
                page.locator('#editModal').get_by_role('button', name='💾 保存', exact=True).click()
                expect(page.locator('#recordsTable')).to_contain_text('第二页领用备注')
                expect(page.locator('#recordsPagination .pagination-position')).to_have_text('第 2 / 2 页')
                page.locator('#recordsTable').get_by_role('button', name='× 删除', exact=True).click()
                expect(page.locator('#recordsPagination .pagination-position')).to_have_text('第 1 / 1 页')
                expect(page.locator('#recordsTable tr')).to_have_count(10)

                page.set_viewport_size({'width': 390, 'height': 844})
                page.goto(base)
                for tab, pager_id in [('records', 'recordsPagination'), ('returns', 'returnsPagination'), ('items', 'itemsPagination')]:
                    page.locator(f'[data-tab="{tab}"]').click()
                    pager = page.locator('#' + pager_id)
                    expect(pager.locator('.pagination-total')).to_contain_text('共 ')
                    box = pager.bounding_box()
                    assert box['x'] >= 0 and box['x'] + box['width'] <= 390, box
                    assert pager.evaluate('el => el.scrollWidth <= el.clientWidth')
                screenshots = Path(application.BASE_DIR) / 'exports' / 'pagination-preview'
                screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshots / 'items-mobile.png'), full_page=True)
                assert not errors, errors
                browser.close()
                print(json.dumps({'result': 'PASS', 'records': 205, 'page_sizes': [10, 20, 30, 50, 100, 200], 'page_errors': errors}))
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            application.app.config['DATABASE'] = original


if __name__ == '__main__':
    run()
