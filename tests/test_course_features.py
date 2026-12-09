import datetime
import sqlite3
import tempfile
import unittest
from pathlib import Path

from decision_service import DecisionRequest, DecisionService
from schema_migrations import ensure_schema
from controller import Controller
from dbms import DBMS

ROOT=Path(__file__).resolve().parents[1]

class InventoryController(DBMS, Controller):
    def get_tick(self): return 123456789

class CourseFeaturesTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Path(self.tmp.name)/'test.db'
        self.con=sqlite3.connect(self.db); self.con.row_factory=sqlite3.Row
        self.con.executescript((ROOT/'sql'/'init.sql').read_text(encoding='utf-8'))
        ensure_schema(self.con)
    def tearDown(self): self.con.close(); self.tmp.cleanup()
    def test_migration_is_idempotent(self):
        self.assertEqual(ensure_schema(self.con),2); self.assertEqual(ensure_schema(self.con),2)
        names={r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({'inventory_events','decision_sessions','decision_candidates','decision_audits'} <= names)
    def test_candidate_excludes_expired_and_calculates_shortage(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        self.con.execute("INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,1)",(package,'eligible','2099-12-31'))
        eligible=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
        self.con.execute("INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)",(eligible,990001))
        self.con.execute("INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,1)",(package,'expired','2000-01-01'))
        expired=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
        self.con.execute("INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)",(expired,990002))
        r=DecisionService(self.con).calculate(DecisionRequest('material',3,datetime.date.today().isoformat(),package))
        c=r['candidates'][0]; self.assertGreaterEqual(c['available'],1); self.assertNotIn('expired',c['batches']); self.assertEqual(c['shortage'],max(0,3-c['available']-c['in_transit']))
    def test_confirmation_is_idempotent(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        result=DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        candidate=result['candidates'][0]['candidate_id']; service=DecisionService(self.con)
        self.assertTrue(service.confirm(result['session_id'],candidate))
        with self.assertRaises(ValueError): service.confirm(result['session_id'],candidate)
    def test_invalid_request_rejected(self):
        with self.assertRaises(ValueError): DecisionRequest('',0,datetime.date.today().isoformat()).validate()

    def test_request_metrics_do_not_count_drafts_as_pending_orders(self):
        self.con.close(); ctl=InventoryController(str(self.db)); metrics=ctl.get_dashboard_request_metrics()
        self.assertGreaterEqual(metrics['drafts'],0)
        expected=ctl.read(False,"""SELECT COUNT(*) cnt FROM items i JOIN requests r ON r.request_id=i.request_id
          WHERE r.status=2 AND i.status=1 AND i.quantity>COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0)""")['cnt']
        self.assertEqual(metrics['pending_items'],expected)
        ctl.close(); self.con=sqlite3.connect(self.db); self.con.row_factory=sqlite3.Row

    def test_label_state_changes_create_events_once(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        self.con.execute("INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,1)",(package,'event-lot','2099-12-31'))
        batch=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]; self.con.commit(); self.con.close()
        ctl=InventoryController(str(self.db)); label=ctl.load_label(batch)
        self.assertTrue(label); self.assertTrue(ctl.unload_label(label)); self.assertIsNone(ctl.unload_label(label)); self.assertTrue(ctl.restore_label(label))
        events=ctl.read(True,'SELECT event_type FROM inventory_events WHERE label_id=? ORDER BY event_id',(label,))
        self.assertEqual([e['event_type'] for e in events],['load','unload','restore'])
        ctl.close(); self.con=sqlite3.connect(self.db); self.con.row_factory=sqlite3.Row

if __name__=='__main__': unittest.main()
