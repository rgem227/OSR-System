import csv
import io
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as application
from tests import support


class DefaultCategoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = application.app.config['DATABASE']
        self.database = Path(self.temp.name) / 'default.sqlite'
        application.app.config.update(DATABASE=str(self.database), TESTING=True)
        application.init_db()
        self.client = application.app.test_client()
        support.login(self.client)
        self.office = support.create_category(self.client, '办公用品')
        self.gift = support.create_category(self.client, '伴手礼')

    def tearDown(self):
        application.app.config['DATABASE'] = self.original
        self.temp.cleanup()

    def test_app_starts_without_migration_directory(self):
        deploy = Path(self.temp.name) / 'deploy'
        deploy.mkdir()
        shutil.copyfile(application.__file__, deploy / 'app.py')
        result = subprocess.run(
            [sys.executable, '-E', '-c', 'import app; app.init_db(); app.init_db()'],
            cwd=deploy, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(deploy / 'data' / 'database.sqlite')) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM app_migrations").fetchone()[0], 5)

    def submit(self, name='手工临时用品', **extra):
        return self.client.post('/api/records', json={
            'date': '2026-10-21', 'item_name': name, 'quantity': 1, 'person': '测试人员', **extra,
        })

    def edit(self, record_id, name='手工临时用品', **extra):
        return self.client.patch(f'/api/records?id={record_id}', json={
            'date': '2026-10-21', 'item_name': name, 'quantity': 1, 'person': '测试人员', **extra,
        })

    def record(self, record_id):
        return next(r for r in self.client.get('/api/records').get_json() if r['id'] == record_id)

    def test_manual_record_defaults_and_query_export(self):
        before = self.client.get('/api/items').get_json()
        result = self.submit(category='伴手礼', stock_enabled=True, needs_return=True, item_id=1)
        self.assertEqual(result.status_code, 200, result.get_json())
        record = self.record(result.get_json()['id'])
        self.assertEqual((record['item_category'], record['item_id'], record['stock_enabled'],
                          record['return_required'], record['return_status'], record['return_token']),
                         ('办公用品', None, 0, 0, 'none', ''))
        self.assertEqual(self.client.get('/api/items').get_json(), before)
        self.assertEqual(len(self.client.get('/api/records?category=办公用品').get_json()), 1)
        self.assertEqual(self.client.get('/api/records?category=伴手礼').get_json(), [])
        exported = self.client.get('/api/export?category=办公用品').data.decode('utf-8-sig')
        rows = list(csv.DictReader(io.StringIO(exported)))
        self.assertEqual((rows[0]['品名'], rows[0]['分类']), ('手工临时用品', '办公用品'))

    def test_manual_project_requirement_and_historical_rule(self):
        old_id = self.submit().get_json()['id']
        self.client.patch(f'/api/categories?id={self.office}', json={'project_info_required': True})
        missing = self.submit('新的临时用品')
        self.assertEqual(missing.status_code, 400)
        self.assertTrue(missing.get_json()['project_info_required'])
        self.assertEqual(len(self.client.get('/api/records').get_json()), 1)
        projects = {'project_code': '001-T', 'project_name': '临时项目', 'project_manager': '李经理'}
        result = self.submit('新的临时用品', **projects)
        self.assertEqual(result.status_code, 200)
        new_id = result.get_json()['id']
        self.assertEqual(self.record(new_id)['project_info_required'], 1)
        self.assertEqual(self.edit(old_id, remark='历史手工记录无需补填').status_code, 200)
        self.assertEqual(self.edit(old_id, '改为另一个临时名称').status_code, 400)
        self.client.patch(f'/api/categories?id={self.office}', json={'project_info_required': False})
        # Same manual name keeps the saved requirement and omitted project fields.
        self.assertEqual(self.edit(new_id, '新的临时用品', remark='补充').status_code, 200)
        self.assertEqual(self.record(new_id)['project_code'], '001-T')
        self.assertEqual(self.edit(new_id, '新的临时用品', project_code='').status_code, 400)

    def test_manual_edit_to_existing_item_obeys_inventory_and_category(self):
        gift = self.gift
        item = self.client.post('/api/items', json={
            'name': '借用礼盒', 'category_id': gift, 'stock_enabled': True,
            'stock_qty': 2, 'needs_return': True,
        }).get_json()['id']
        record_id = self.submit().get_json()['id']
        self.assertEqual(self.edit(record_id, '借用礼盒', quantity=3).status_code, 400)
        self.assertIsNone(self.record(record_id)['item_id'])
        self.assertEqual(self.edit(record_id, '借用礼盒', quantity=2).status_code, 200)
        record = self.record(record_id)
        self.assertEqual((record['item_id'], record['item_category'], record['return_status']), (item, '伴手礼', 'pending'))
        self.assertTrue(record['return_token'])
        self.assertEqual(next(i for i in self.client.get('/api/items').get_json() if i['id'] == item)['stock_qty'], 0)
        self.assertEqual(self.edit(record_id, '新手填名称').status_code, 200)
        self.assertEqual(self.record(record_id)['item_category'], '办公用品')
        self.assertIsNone(self.record(record_id)['item_id'])
        self.assertEqual(self.record(record_id)['return_status'], 'none')
        self.assertEqual(next(i for i in self.client.get('/api/items').get_json() if i['id'] == item)['stock_qty'], 2)

    def test_manual_to_existing_item_enforces_required_projects_without_stock_changes(self):
        self.client.patch(f'/api/categories?id={self.office}', json={'project_info_required': True})
        self.client.post('/api/items', json={'name': '受控物品', 'stock_enabled': True, 'stock_qty': 3})
        self.assertEqual(self.submit('受控物品', category='伴手礼').status_code, 400)
        self.assertEqual(next(i for i in self.client.get('/api/items').get_json() if i['name'] == '受控物品')['stock_qty'], 3)
        result = self.submit('受控物品', project_code='001', project_name='项目', project_manager='经理')
        self.assertEqual(result.status_code, 200)
        self.assertIsNotNone(self.record(result.get_json()['id'])['item_id'])

    def test_manual_record_not_automatically_linked_when_item_added_later(self):
        record_id = self.submit().get_json()['id']
        self.client.post('/api/items', json={'name': '手工临时用品', 'stock_enabled': True, 'stock_qty': 5})
        application.init_db()
        application.init_db()
        record = self.record(record_id)
        self.assertIsNone(record['item_id'])
        self.assertEqual(record['stock_enabled'], 0)
        self.assertEqual(self.edit(record_id, remark='补备注仍保留手工记录').status_code, 200)
        self.assertIsNone(self.record(record_id)['item_id'])
        self.assertEqual(self.client.delete(f'/api/records?id={record_id}').status_code, 200)
        self.assertEqual(next(i for i in self.client.get('/api/items').get_json() if i['name'] == '手工临时用品')['stock_qty'], 5)

    def test_missing_or_blank_item_category_always_uses_office(self):
        for number, category in enumerate(({}, {'category_id': None}, {'category_id': ''}, {'category': '  '})):
            response = self.client.post('/api/items', json={'name': f'无分类{number}', **category})
            self.assertEqual(response.status_code, 200, response.get_json())
            item_id = response.get_json()['id']
            self.assertEqual(self.client.patch(f'/api/items?id={item_id}', json={'category_id': None}).status_code, 200)
        self.assertTrue(all(i['category_id'] == self.office for i in self.client.get('/api/items').get_json()))
        # A removed/renamed office category must not cause defaults to use the first other category.
        self.client.patch(f'/api/categories?id={self.office}', json={'name': '旧办公分类'})
        result = self.submit()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.record(result.get_json()['id'])['item_category'], '办公用品')

    def test_sql_and_auto_repair_preserve_business_data_and_are_repeatable(self):
        sql = (Path(application.BASE_DIR) / 'db_migrations' / '20261021_default_office_category.sql').read_text(encoding='utf-8')
        # 初始化不再预置物品，这里按历史库结构准备三条物品记录。
        self.client.post('/api/items', json={'name': '历史物品一', 'category_id': self.office})
        self.client.post('/api/items', json={'name': '历史物品二', 'category_id': self.gift})
        self.client.post('/api/items', json={'name': '历史物品三', 'category_id': self.office})
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("DELETE FROM app_migrations WHERE name='default_office_category_v1'")
            conn.execute("UPDATE categories SET project_info_required=1 WHERE id=?", (self.office,))
            conn.execute("UPDATE items SET category=NULL, category_id=NULL WHERE id=1")
            conn.execute("UPDATE items SET category=NULL, category_id=2 WHERE id=2")
            conn.execute("UPDATE items SET category='旧专用分类', category_id=NULL WHERE id=3")
            for number, category in enumerate((None, '', '  ', '历史礼品'), 1):
                conn.execute('''INSERT INTO records
                    (id, date, item_name, quantity, person, remark, item_category)
                    VALUES (?, '2026-10-21', '无对应手工物品', 2, '历史人员', '保留备注', ?)''', (number, category))
                conn.execute('''INSERT INTO return_records
                    (record_id, item_name, item_category, quantity, person, issue_date, return_date, result)
                    VALUES (?, '无对应手工物品', ?, 2, '历史人员', '2026-10-21', '2026-10-21', 'returned')''', (number, category))
        automatic = Path(self.temp.name) / 'automatic.sqlite'
        with closing(sqlite3.connect(self.database)) as conn, closing(sqlite3.connect(automatic)) as target:
            conn.backup(target)
            before = {table: conn.execute(f'SELECT * FROM {table} ORDER BY id').fetchall() for table in ('records', 'return_records')}
            conn.executescript(sql)
            repaired = {table: conn.execute(f'SELECT * FROM {table} ORDER BY id').fetchall() for table in ('records', 'return_records')}
            for table in before:
                columns = [row[1] for row in conn.execute(f'PRAGMA table_info({table})')]
                category_column = columns.index('item_category')
                for old, new in zip(before[table], repaired[table]):
                    self.assertEqual(old[:category_column] + old[category_column + 1:], new[:category_column] + new[category_column + 1:])
                self.assertEqual([r[category_column] for r in repaired[table]], ['办公用品'] * 3 + ['历史礼品'])
            items = conn.execute('SELECT category, category_id FROM items WHERE id<=3 ORDER BY id').fetchall()
            self.assertEqual(items[0], ('办公用品', self.office))
            self.assertEqual(items[1], ('伴手礼', 2))
            self.assertEqual(items[2][0], '旧专用分类')
            self.assertEqual(conn.execute('SELECT project_info_required FROM categories WHERE id=?', (self.office,)).fetchone()[0], 1)
            conn.executescript(sql)
            self.assertEqual(repaired['records'], conn.execute('SELECT * FROM records ORDER BY id').fetchall())
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        application.app.config['DATABASE'] = str(automatic)
        application.init_db()
        application.init_db()
        with closing(sqlite3.connect(automatic)) as conn:
            self.assertEqual(items, conn.execute('SELECT category, category_id FROM items WHERE id<=3 ORDER BY id').fetchall())
            for table in repaired:
                self.assertEqual(repaired[table], conn.execute(f'SELECT * FROM {table} ORDER BY id').fetchall())


if __name__ == '__main__':
    unittest.main()
