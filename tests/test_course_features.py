import datetime
import ast
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import json
import os
import time
from pathlib import Path

from decision_service import DecisionRequest, DecisionService
from schema_migrations import ensure_schema
from ai_advice import AIAdviceClient, AIAdviceError
from views.decision_assistant import UI as DecisionAssistantUI
from engine import Engine
from delivery_service import DeliveryCommand, DeliveryService
from controller import Controller
from dbms import DBMS
from unit_converter import UnitConverter

ROOT=Path(__file__).resolve().parents[1]

class InventoryController(DBMS, Controller):
    def get_tick(self): return 123456789

class FakeResponse:
    def __init__(self,payload): self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self): return json.dumps(self.payload).encode()

class CourseFeaturesTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Path(self.tmp.name)/'test.db'
        self.con=sqlite3.connect(self.db); self.con.row_factory=sqlite3.Row
        self.con.executescript((ROOT/'sql'/'init.sql').read_text(encoding='utf-8'))
        ensure_schema(self.con)
    def tearDown(self): self.con.close(); self.tmp.cleanup()
    def test_migration_is_idempotent(self):
        self.assertEqual(ensure_schema(self.con),6); self.assertEqual(ensure_schema(self.con),6)
        names={r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({'inventory_events','decision_sessions','decision_candidates','decision_audits','delivery_commits','decision_business_actions'} <= names)
        self.assertNotIn('app_users',names); self.assertNotIn('auth_audit',names)
        session_columns={r['name'] for r in self.con.execute('PRAGMA table_info(decision_sessions)')}
        candidate_columns={r['name'] for r in self.con.execute('PRAGMA table_info(decision_candidates)')}
        self.assertTrue({'data_time','ai_status','limitation','updated_at'} <= session_columns)
        self.assertTrue({'batch_id','available_qty','unit','selected'} <= candidate_columns)

    def test_backup_and_compaction_use_the_active_database(self):
        self.con.close()
        from engine import Engine, _EngineMeta
        Engine._instance=None; _EngineMeta._instance=None
        engine=Engine(str(self.db))
        backup=self.db.with_name('active-backup.db')
        try:
            self.assertEqual(engine.backup_database(str(backup)),os.path.abspath(backup))
            copied=sqlite3.connect(backup)
            try:
                self.assertEqual(copied.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            finally:
                copied.close()
            before,after=engine.compact_database()
            self.assertGreater(before,0); self.assertGreater(after,0)
        finally:
            engine.close(); Engine._instance=None; _EngineMeta._instance=None
        self.con=sqlite3.connect(self.db); self.con.row_factory=sqlite3.Row

    def test_delivery_is_atomic_and_idempotent(self):
        before={t:self.con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('batches','deliveries','labels','inventory_events')}
        cmd=DeliveryCommand('delivery-test-1',5,3,1,'DDT-T','2026-12-10',1,lot='atomic-lot',expiration='2099-12-31')
        service=DeliveryService(self.con,lambda:99000001)
        with self.assertRaisesRegex(RuntimeError,'Injected'):
            service.commit(cmd,fail_after='labels')
        after_failure={t:self.con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in before}
        self.assertEqual(before,after_failure)
        first=service.commit(cmd); second=service.commit(cmd)
        self.assertEqual(first,second)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM delivery_commits WHERE correlation_id=?",(cmd.correlation_id,)).fetchone()[0],1)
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

    def test_bundled_catalog_matches_formic_acid_in_english_and_chinese_offline(self):
        service=DecisionService(self.con); today=datetime.date.today().isoformat()
        english=service.calculate(DecisionRequest('Formic Acid LC-MS Grade',1,today))
        chinese=service.calculate(DecisionRequest('甲酸',1,today))
        self.assertEqual([x['package_id'] for x in english['candidates']],
                         [x['package_id'] for x in chinese['candidates']])
        self.assertTrue(chinese['candidates'])

    def test_decision_supports_engine_dictionary_rows(self):
        self.con.row_factory=lambda cursor,row:{column[0]:row[index] for index,column in enumerate(cursor.description)}
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()['package_id']
        result=DecisionService(self.con).calculate(
            DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        self.assertTrue(result['candidates'])

    def test_fefo_batches_have_stable_expiration_order(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        for lot,expiry,tick in [('later','2099-12-31',771),('earlier-b','2098-01-01',772),('earlier-a','2098-01-01',773)]:
            self.con.execute('INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,1)',(package,lot,expiry))
            batch=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
            self.con.execute('INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)',(batch,tick))
        result=DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        added=[x['lot'] for x in result['candidates'][0]['eligible_batches'] if x['lot'] in {'later','earlier-a','earlier-b'}]
        self.assertEqual(added,['earlier-a','earlier-b','later'])

    def test_disabled_batch_never_enters_available_candidates(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        self.con.execute("INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,0)",(package,'disabled-lot','2099-12-31'))
        batch=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
        self.con.execute('INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)',(batch,774))
        result=DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        self.assertNotIn('disabled-lot',result['candidates'][0]['batches'])

    def test_twenty_rule_calculations_finish_within_target(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        started=time.perf_counter()
        for _ in range(20): DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        self.assertLess(time.perf_counter()-started,5.0)
    def test_confirmation_is_idempotent(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        result=DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        candidate=result['candidates'][0]['candidate_id']; service=DecisionService(self.con)
        self.assertTrue(service.confirm(result['session_id'],candidate))
        with self.assertRaises(ValueError): service.confirm(result['session_id'],candidate)

    def test_confirmed_shortage_creates_only_one_purchase_draft(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        service=DecisionService(self.con); result=service.calculate(DecisionRequest('material',999,datetime.date.today().isoformat(),package))
        service.confirm(result['session_id'],result['candidates'][0]['candidate_id'])
        first=service.create_purchase_draft(result['session_id']); second=service.create_purchase_draft(result['session_id'])
        self.assertEqual(first,second)
        request=self.con.execute('SELECT status FROM requests WHERE request_id=?',(first,)).fetchone()
        self.assertEqual(request['status'],1)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM items WHERE request_id=?',(first,)).fetchone()[0],1)

    def test_abandon_does_not_write_business_records(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        before=self.con.execute('SELECT COUNT(*) FROM requests').fetchone()[0]
        service=DecisionService(self.con); result=service.calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        self.assertTrue(service.abandon(result['session_id']))
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM requests').fetchone()[0],before)
    def test_invalid_request_rejected(self):
        with self.assertRaises(ValueError): DecisionRequest('',0,datetime.date.today().isoformat()).validate()

    def test_unknown_expiration_and_unknown_unit_are_not_silently_usable(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        self.con.execute("INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,NULL,1)",(package,'unknown-expiry'))
        batch=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
        self.con.execute("INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)",(batch,880001))
        result=DecisionService(self.con).calculate(DecisionRequest('material',2,datetime.date.today().isoformat(),package,unit='毫克'))
        candidate=result['candidates'][0]
        self.assertNotIn('unknown-expiry',candidate['batches'])
        self.assertIsNone(candidate['shortage'])
        self.assertEqual(candidate['status'],'data_insufficient')

    def test_unit_converter_uses_explicit_package_relationships(self):
        self.assertEqual(UnitConverter.convert(2500,'毫升','2.5L'),1)
        self.assertEqual(UnitConverter.convert(1,'升','500mL'),2)
        self.assertEqual(UnitConverter.convert(1,'千克','500g'),2)
        self.assertEqual(UnitConverter.convert(50,'件','Box 100',100,1),0.5)
        self.assertFalse(UnitConverter.can_convert('克','50mL'))

    def test_decision_calculates_shortage_after_explicit_unit_conversion(self):
        package=self.con.execute("SELECT package_id FROM packages WHERE packaging='50mL'").fetchone()[0]
        result=DecisionService(self.con).calculate(DecisionRequest('material',100,datetime.date.today().isoformat(),package,unit='毫升'))
        candidate=result['candidates'][0]
        self.assertEqual(candidate['demand_labels'],2)
        self.assertEqual(candidate['shortage'],max(0,2-candidate['available']-candidate['in_transit']))
        self.assertIsNotNone(candidate['conversion_basis'])

    def test_multi_material_request_accepts_one_to_five_only(self):
        service=DecisionService(self.con); today=datetime.date.today().isoformat()
        requests=[DecisionRequest(f'material {i}',1,today,1) for i in range(5)]
        results=service.calculate_many(requests)
        self.assertEqual(len(results),5)
        self.assertEqual(len({x['session_id'] for x in results}),5)
        with self.assertRaisesRegex(ValueError,'1 to 5'):
            service.calculate_many(requests+[DecisionRequest('sixth',1,today,1)])

    def test_fefo_statistics_use_the_selected_event_range_without_hidden_limit(self):
        source=(ROOT/'views'/'stats_expiring.py').read_text(encoding='utf-8')
        method=source.split('def load_fefo_analysis',1)[1].split('def load_summary_metrics',1)[0]
        self.assertNotIn('LIMIT 20',method)
        self.assertNotIn('HAVING total_labels > 1',method)
        self.assertGreaterEqual(method.count("date(?) AND date(?)"),2)

    def test_confirmation_rejects_stale_inventory(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        self.con.execute("INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,1)",(package,'stale','2099-12-31'))
        batch=self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
        self.con.execute("INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)",(batch,880002))
        service=DecisionService(self.con); result=service.calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        self.con.execute('UPDATE labels SET status=0 WHERE tick=?',(880002,))
        with self.assertRaisesRegex(ValueError,'changed'):
            service.confirm(result['session_id'],result['candidates'][0]['candidate_id'])

    def test_real_ai_adapter_parses_responses_api_and_filters_unknown_ids(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        result=DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        valid=result['candidates'][0]['candidate_id']; captured={}
        def opener(req,timeout):
            captured['body']=json.loads(req.data); captured['timeout']=timeout
            answer={'summary':'Use the verified candidate after review.','clarifying_questions':['Confirm unit?'],
              'candidate_explanations':[{'candidate_id':valid,'explanation':'Matches the requested package.'},{'candidate_id':'invented','explanation':'bad'}],
              'limitations':['Human confirmation required.']}
            return FakeResponse({'output':[{'type':'reasoning','summary':[]},
              {'type':'message','content':[{'type':'output_text','text':json.dumps(answer)}]}]})
        advice=AIAdviceClient(api_key='test-key',model='test-model',opener=opener).explain(result)
        self.assertEqual(advice['summary'],'Use the verified candidate after review.')
        self.assertEqual(len(advice['candidate_explanations']),1); self.assertNotIn('test-key',json.dumps(captured['body']))

    def test_non_ascii_placeholder_is_not_treated_as_an_api_key(self):
        client=AIAdviceClient(api_key='请填写真实密钥',endpoint='https://api.openai.com/v1/responses')
        self.assertFalse(client.configured)
        with self.assertRaisesRegex(AIAdviceError,'ASCII'):
            client.match_candidates({},[])

    def test_local_ollama_needs_no_key_or_authorization_header(self):
        captured={}
        def opener(req,timeout):
            captured['headers']=dict(req.header_items())
            captured['url']=req.full_url; captured['body']=json.loads(req.data.decode())
            return FakeResponse({'message':{'content':json.dumps({'package_ids':[],'reasons':{},'clarifying_questions':[]})}})
        client=AIAdviceClient(api_key=None,endpoint='http://localhost:11434/v1/responses',model='qwen3:4b',opener=opener)
        self.assertTrue(client.configured)
        client.match_candidates({'query':'test'},[])
        self.assertNotIn('Authorization',captured['headers'])
        self.assertEqual(captured['url'],'http://localhost:11434/v1/responses')
        self.assertFalse(captured['body']['think'])
        self.assertEqual(captured['body']['text']['format']['type'],'json_schema')

    def test_local_model_fenced_json_is_accepted(self):
        parsed=AIAdviceClient._parse_json_text('```json\n{"package_ids": []}\n```')
        self.assertEqual(parsed['package_ids'],[])

    def test_ai_semantic_match_can_only_return_real_catalog_ids(self):
        catalog=DecisionService(self.con).candidate_catalog(); valid=catalog[0]['package_id']
        def opener(req,timeout):
            return FakeResponse({'output_text':json.dumps({'package_ids':[valid,999999,valid],
              'reasons':{str(valid):'Alias and specification match.'},'clarifying_questions':['Confirm concentration?']})})
        matched=AIAdviceClient(api_key='test-key',opener=opener).match_candidates(
          {'query':'common alias','specification':'HPLC','quantity':1,'unit':'labels'},catalog)
        self.assertEqual(matched['package_ids'],[valid])
        self.assertEqual(len(matched['clarifying_questions']),1)

    def test_ai_failure_keeps_deterministic_result(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        service=DecisionService(self.con); result=service.calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        class FailingClient:
            model='test-model'
            def explain(self,result): raise AIAdviceError('offline')
        updated=service.add_ai_advice(result,FailingClient())
        self.assertEqual(updated['ai_status'],'unavailable'); self.assertTrue(updated['candidates'])

    def test_decision_ui_index_does_not_create_circular_json_reference(self):
        package=self.con.execute('SELECT package_id FROM packages LIMIT 1').fetchone()[0]
        result=DecisionService(self.con).calculate(DecisionRequest('material',1,datetime.date.today().isoformat(),package))
        index=DecisionAssistantUI._candidate_index([result])
        candidate_id=str(result['candidates'][0]['candidate_id'])
        self.assertIs(index[candidate_id][1],result)
        encoded=json.dumps(result)
        self.assertIn('candidates',encoded)
        self.assertNotIn('_result',encoded)

    def test_legacy_gbk_config_is_migrated_and_ai_settings_persist(self):
        config_path=Path(self.tmp.name)/'config.ini'
        config_path.write_bytes(('[database]\npath = D:/作业/备份.db\n\n[printer]\nenabled = 1\nname = 标签机\n').encode('gb18030'))
        engine=object.__new__(Engine)
        errors=[]; engine.on_log=lambda *args: errors.append(args)
        with patch('engine.get_config_path',return_value=str(config_path)):
            self.assertEqual(engine.get_ai_settings()['model'],'qwen3:4b')
            self.assertTrue(engine.set_ai_settings('', 'qwen3:4b', 'http://localhost:11434/v1/responses'),errors)
            loaded=engine.get_ai_settings()
        self.assertEqual(loaded['model'],'qwen3:4b')
        self.assertEqual(loaded['endpoint'],'http://localhost:11434/v1/responses')
        migrated=config_path.read_text(encoding='utf-8')
        self.assertIn('D:/作业/备份.db',migrated)
        self.assertIn('name = 标签机',migrated)
        with patch('ai_advice.get_config_path',return_value=str(config_path)), patch.dict(
          os.environ,{'OPENAI_MODEL':'gpt-6-luna','OPENAI_RESPONSES_URL':'https://api.openai.com/v1/responses'}):
            client=AIAdviceClient()
        self.assertEqual(client.model,'qwen3:4b')
        self.assertEqual(client.endpoint,'http://localhost:11434/v1/responses')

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

    def test_simplified_chinese_language_is_available(self):
        from i18n import I18N, LANGUAGES
        self.assertEqual(LANGUAGES['zh_CN'], '简体中文')
        translator = I18N('zh_CN')
        self.assertEqual(translator('Warehouse'), '库存管理')
        self.assertEqual(translator('Inventory Decision Assistant'), 'AI 智能物资辅助决策助手')
        self.assertEqual(translator('Confirm selected suggestion'), '确认所选建议')

    def test_every_static_ui_message_has_chinese_translation(self):
        from i18n_zh import ZH_TRANSLATIONS
        used = set()
        source_files = (
            list(ROOT.glob('*.py'))
            + list((ROOT / 'views').glob('*.py'))
            + list((ROOT / 'reports').glob('*.py'))
        )
        for source_file in source_files:
            tree = ast.parse(source_file.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                    continue
                if node.func.id != '_' or not node.args:
                    continue
                value = node.args[0]
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    used.add(value.value)
        self.assertEqual(sorted(used - set(ZH_TRANSLATIONS)), [])

    def test_label_generator_uses_a_chinese_capable_font(self):
        from barcode_label import BarcodeLabel
        class LabelEngine:
            def get_font(self): return None
            def get_file(self, name): return str(Path(self_dir.name) / name)
            def get_setting(self, name, default=""): return "实验室" if name == "lab_name" else default
            def get_tick(self): return 20261213
        self_dir = tempfile.TemporaryDirectory()
        try:
            generator = BarcodeLabel(LabelEngine())
            self.assertIsNotNone(generator.font_path)
            self.assertIsNotNone(generator._get_font(20).getmask("中文物资").getbbox())
            output = Path(generator.generate_simple_label(["中文物资", "批次 A"], "实验室", 28))
            self.assertTrue(output.is_file())
        finally:
            self_dir.cleanup()

if __name__=='__main__': unittest.main()
