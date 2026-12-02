import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as application
from tests import support


class CategorySyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = application.app.config['DATABASE']
        self.path = Path(self.temp.name) / 'sync.sqlite'
        application.app.config.update(DATABASE=str(self.path), TESTING=True)
        application.init_db()
        self.client = application.app.test_client()
        support.login(self.client)
        self.office = support.create_category(self.client, '办公用品')
        self.gift = support.create_category(self.client, '伴手礼')
        self.brochure = support.create_category(self.client, '宣传册')
        self.item = self.client.post('/api/items', json={
            'name': '徽章', 'category_id': self.office, 'stock_enabled': True,
            'stock_qty': 20, 'needs_return': True,
        }).get_json()['id']
        self.record_ids = []
        for person in ('已归还人员', '已丢失人员', '待归还人员'):
            record = self.client.post('/api/records', json={
                'date': '2026-10-21', 'item_name': '徽章', 'quantity': 1, 'person': person,
                'project_code': '001', 'project_name': '旧项目', 'project_manager': '旧经理',
            }).get_json()
            self.record_ids.append(record['id'])
            if person != '待归还人员':
                result = 'returned' if person == '已归还人员' else 'lost'
                response = self.client.post('/api/returns/' + record['return_token'], json={'action': result, 'remark': '历史处理备注'})
                self.assertEqual(response.status_code, 200, response.get_json())
        self.manual = self.client.post('/api/records', json={
            'date': '2026-10-21', 'item_name': '笔记本，笔，徽章', 'quantity': 1, 'person': '手工人员',
        }).get_json()['id']
        # A historical manual record may have the exact same name; never infer a link.
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO records (date,item_name,quantity,person,item_category) VALUES ('2026-10-21','徽章',1,'同名手工人员','办公用品')")
            conn.execute('UPDATE return_records SET item_id=NULL')

    def tearDown(self):
        application.app.config['DATABASE'] = self.original
        self.temp.cleanup()

    def snapshot(self, path=None):
        with closing(sqlite3.connect(path or self.path)) as conn:
            conn.row_factory = sqlite3.Row
            return {table: [dict(row) for row in conn.execute(f'SELECT * FROM {table} ORDER BY id')]
                    for table in ('items', 'records', 'return_records')}

    def assert_synced(self, before, category):
        after = self.snapshot()
        for table in ('records', 'return_records'):
            for old, new in zip(before[table], after[table]):
                linked = old['id'] in self.record_ids if table == 'records' else old['record_id'] in self.record_ids
                self.assertEqual(new, {**old, 'item_category': category} if linked else old)
        self.assertEqual(
            [(i['id'], i['stock_qty'], i['needs_return'], i['warn_qty']) for i in before['items']],
            [(i['id'], i['stock_qty'], i['needs_return'], i['warn_qty']) for i in after['items']],
        )
        return after

    def test_single_item_syncs_all_statuses_without_changing_projects_or_inventory(self):
        before = self.snapshot()
        self.client.patch(f'/api/categories?id={self.gift}', json={'project_info_required': True})
        result = self.client.patch(f'/api/items?id={self.item}', json={'category_id': self.gift})
        self.assertEqual(result.status_code, 200, result.get_json())
        self.assert_synced(before, '伴手礼')
        self.assertEqual(len(self.client.get('/api/records?category=伴手礼').get_json()), 3)
        self.assertEqual(len(self.client.get('/api/return-records?category=伴手礼').get_json()), 2)
        self.assertEqual(len(self.client.get('/api/records?category=办公用品').get_json()), 2)
        for endpoint, count in (('/api/export', 3), ('/api/return-export', 2)):
            rows = list(csv.DictReader(io.StringIO(self.client.get(endpoint + '?category=伴手礼').data.decode('utf-8-sig'))))
            self.assertEqual(len(rows), count)
            self.assertTrue(all(r['分类'] == '伴手礼' for r in rows))
        # Existing records remain optional; new records follow the category's current rule.
        record_id = self.record_ids[-1]
        result = self.client.patch(f'/api/records?id={record_id}', json={
            'date': '2026-10-21', 'item_name': '徽章', 'quantity': 1, 'person': '待归还人员', 'remark': '仅修改备注',
        })
        self.assertEqual(result.status_code, 200, result.get_json())
        self.assertEqual(self.client.post('/api/records', json={
            'date': '2026-10-21', 'item_name': '徽章', 'quantity': 1, 'person': '新人员',
        }).status_code, 400)

    def test_batch_sync_and_invalid_batch_is_atomic(self):
        before = self.snapshot()
        result = self.client.patch('/api/items/batch-category', json={
            'item_ids': [self.item, 999999], 'category_id': self.brochure,
        })
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.snapshot(), before)
        result = self.client.patch('/api/items/batch-category', json={
            'item_ids': [self.item, self.item], 'category_id': self.brochure,
        })
        self.assertEqual(result.status_code, 200)
        self.assert_synced(before, '宣传册')

    def test_category_rename_and_future_return_follow_new_classification(self):
        before = self.snapshot()
        result = self.client.patch(f'/api/categories?id={self.office}', json={'name': '日常办公'})
        self.assertEqual(result.status_code, 200, result.get_json())
        after = self.assert_synced(before, '日常办公')
        pending = next(r for r in after['records'] if r['id'] == self.record_ids[-1])
        self.assertEqual(self.client.post('/api/returns/' + pending['return_token'], json={'action': 'returned'}).status_code, 200)
        returned = self.client.get('/api/return-records?category=日常办公').get_json()
        self.assertEqual(len(returned), 3)
        self.assertEqual(len(self.client.get('/api/return-records?category=办公用品').get_json()), 0)

    def test_sync_failure_rolls_back_item_records_and_category_rename(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript("""
                CREATE TRIGGER reject_sync BEFORE UPDATE OF item_category ON return_records
                BEGIN SELECT RAISE(ABORT, 'simulated sync failure'); END;
            """)
        before = self.snapshot()
        for endpoint, data in (
            (f'/api/items?id={self.item}', {'category_id': self.gift}),
            ('/api/items/batch-category', {'item_ids': [self.item], 'category_id': self.gift}),
            (f'/api/categories?id={self.office}', {'name': '日常办公'}),
        ):
            response = self.client.patch(endpoint, json=data)
            self.assertIn(response.status_code, (400, 500), response.get_json())
            self.assertEqual(self.snapshot(), before)
            self.assertEqual(self.client.get('/api/categories').get_json()[0]['name'], '办公用品')

    def test_sql_and_automatic_sync_are_equivalent_and_repeatable(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM app_migrations WHERE name='sync_record_categories_v1'")
            conn.execute("UPDATE items SET category_id=?, category='伴手礼' WHERE id=?", (self.gift, self.item))
        before = self.snapshot()
        automatic = Path(self.temp.name) / 'automatic.sqlite'
        sql = (Path(application.BASE_DIR) / 'db_migrations' / '20261021_sync_record_categories.sql').read_text(encoding='utf-8')
        with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(automatic)) as target:
            source.backup(target)
            source.executescript(sql)
        manual = self.assert_synced(before, '伴手礼')
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(sql)
        self.assertEqual(self.snapshot(), manual)
        application.app.config['DATABASE'] = str(automatic)
        application.init_db()
        application.init_db()
        self.assertEqual(self.snapshot(automatic), manual)


if __name__ == '__main__':
    unittest.main()
