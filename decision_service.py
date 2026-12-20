"""Deterministic inventory decision support; AI text is deliberately optional."""
from dataclasses import dataclass, asdict
from datetime import date, datetime, timezone
import hashlib, json, uuid
from ai_advice import AIAdviceClient, AIAdviceError
from unit_converter import UnitConverter

RULE_VERSION = '1.0'

# Small, deterministic bilingual vocabulary for the bundled catalog.  This is
# deliberately local: name lookup must still work when optional AI is offline.
CATALOG_ALIASES = {
    '甲酸': 'formic acid',
    '乙酸': 'acetic acid',
    '醋酸': 'acetic acid',
    '乙腈': 'acetonitrile',
    '甲醇': 'methanol',
    '水': 'water',
    '乙酸铵': 'ammonium acetate',
    '碳酸氢铵': 'ammonium bicarbonate',
    '咖啡因': 'caffeine',
    '对乙酰氨基酚': 'paracetamol',
    '布洛芬': 'ibuprofen',
}

@dataclass(frozen=True)
class DecisionRequest:
    query: str
    quantity: float
    planned_date: str
    package_id: int | None = None
    specification: str = ''
    unit: str = 'labels'
    notes: str = ''
    def validate(self):
        if not self.query.strip(): raise ValueError('Material name is required')
        if self.quantity <= 0: raise ValueError('Quantity must be greater than zero')
        if date.fromisoformat(self.planned_date) < date.today(): raise ValueError('Planned date cannot be in the past')
        if not self.unit.strip(): raise ValueError('Unit is required')

class DecisionService:
    """Compute traceable candidates without allowing model-driven writes."""
    def __init__(self, connection): self.con = connection
    def candidate_catalog(self):
        rows=self.con.execute("""SELECT pk.package_id,p.description product_name,pk.commercial_name,pk.packaging,
          pk.reference supplier_code,s.description supplier FROM packages pk JOIN products p ON p.product_id=pk.product_id
          LEFT JOIN suppliers s ON s.supplier_id=pk.supplier_id WHERE p.status=1 AND pk.status=1 ORDER BY p.description,pk.packaging""").fetchall()
        return [dict(x) for x in rows]

    def calculate(self, request, package_ids=None):
        request.validate(); session_id=uuid.uuid4().hex; args=[]; where='p.status=1 AND pk.status=1'
        if package_ids:
            clean=sorted({int(x) for x in package_ids}); where+=f" AND pk.package_id IN ({','.join('?' for _ in clean)})"; args.extend(clean)
        elif request.package_id is not None:
            where+=' AND pk.package_id=?'; args.append(request.package_id)
        else:
            terms=self._lookup_terms(request.query)
            fields=("lower(p.description)", "lower(COALESCE(pk.commercial_name,''))",
                    "lower(pk.packaging)", "lower(COALESCE(p.reference,''))",
                    "lower(COALESCE(pk.reference,''))")
            clauses=[]
            for term in terms:
                clauses.append('('+' OR '.join(f'{field} LIKE ?' for field in fields)+')')
                args.extend([f'%{term}%']*len(fields))
            where+=' AND ('+' OR '.join(clauses)+')'
        sql=f"""SELECT pk.package_id,p.description product_name,pk.commercial_name,pk.packaging,
          pk.pieces_per_label,pk.labels_per_unit,
          s.description supplier,COALESCE(l.description,'') location,
          COUNT(CASE WHEN lb.status=1 AND b.status=1 AND (b.expiration IS NULL OR b.expiration>=?) THEN 1 END) available,
          GROUP_CONCAT(CASE WHEN lb.status=1 AND b.status=1 AND (b.expiration IS NULL OR b.expiration>=?)
            THEN b.description || ':' || COALESCE(b.expiration,'unknown') END) batches
          FROM packages pk JOIN products p ON p.product_id=pk.product_id
          LEFT JOIN suppliers s ON s.supplier_id=pk.supplier_id LEFT JOIN locations l ON l.location_id=pk.location_id
          LEFT JOIN batches b ON b.package_id=pk.package_id LEFT JOIN labels lb ON lb.batch_id=b.batch_id
          WHERE {where} GROUP BY pk.package_id ORDER BY p.description,pk.packaging"""
        rows=self.con.execute(sql,(request.planned_date,request.planned_date,*args)).fetchall(); candidates=[]
        for rank,row in enumerate(rows,1):
            r=dict(row); batches=self._eligible_batches(r['package_id'],request.planned_date)
            available=float(sum(x['quantity'] for x in batches)); transit=self._in_transit(r['package_id'])
            demand_labels=UnitConverter.label_quantity(request.quantity,request.unit,r['packaging'],
              r['pieces_per_label'],r['labels_per_unit'])
            unit_supported=demand_labels is not None
            shortage=max(0.0,demand_labels-available-transit) if unit_supported else None
            cid=f"{session_id}:{r['package_id']}"; r['batches']='; '.join(f"{x['lot']}:{x['expiration']}" for x in batches)
            insufficient=[]
            if self._unknown_expiration_count(r['package_id']): insufficient.append('Batch expiration is unknown')
            if not unit_supported: insufficient.append(f"No explicit conversion from {request.unit} to inventory labels")
            candidates.append({'candidate_id':cid,'rank':rank,**r,'available':available,'in_transit':transit,
             'shortage':shortage,'unit':request.unit,'requested_quantity':request.quantity,
             'demand_labels':demand_labels,'conversion_basis':self._conversion_basis(request,r,demand_labels),
             'eligible_batches':batches,'insufficient_data':insufficient,
             'status':'data_insufficient' if insufficient else ('available' if shortage==0 else ('partial' if available+transit>0 else 'unavailable'))})
        candidates.sort(key=self._fefo_candidate_key)
        for rank,candidate in enumerate(candidates,1): candidate['rank']=rank
        fingerprint=self._fingerprint(candidates)
        result={'session_id':session_id,'rule_version':RULE_VERSION,'data_timestamp':datetime.now(timezone.utc).isoformat(),
         'request':asdict(request),'candidates':candidates,
         'inventory_fingerprint':fingerprint,'data_sources':['products','packages','batches','labels','requests','items','deliveries'],
         'limitations':['Historical inventory events may be incomplete before this version.'],
         'ai_status':'not_configured','ai_explanation':None}
        self._save(result); return result
    @staticmethod
    def _lookup_terms(query):
        normalized=' '.join(query.strip().lower().split())
        terms=[normalized]
        alias=CATALOG_ALIASES.get(normalized)
        if alias and alias not in terms: terms.append(alias)
        return terms
    def calculate_many(self, requests):
        """Calculate one traceable session per requested material (maximum five)."""
        requests=list(requests)
        if not 1 <= len(requests) <= 5: raise ValueError('A decision request must contain 1 to 5 materials')
        return [self.calculate(request) for request in requests]
    @staticmethod
    def _fefo_candidate_key(candidate):
        batches=candidate.get('eligible_batches') or []
        first_expiration=batches[0]['expiration'] if batches else '9999-12-31'
        return (first_expiration,candidate['product_name'],candidate['packaging'],candidate['package_id'])
    @staticmethod
    def _conversion_basis(request,row,demand_labels):
        if demand_labels is None: return None
        return {'requested_quantity':request.quantity,'requested_unit':request.unit,
          'packaging':row['packaging'],'pieces_per_label':row['pieces_per_label'],
          'labels_per_unit':row['labels_per_unit'],'demand_in_labels':demand_labels}
    def _in_transit(self,package_id):
        row=self.con.execute("""SELECT COALESCE(SUM(MAX(i.quantity-COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0),0)),0) qty
          FROM items i JOIN requests r ON r.request_id=i.request_id WHERE i.package_id=? AND i.status=1 AND r.status=2""",(package_id,)).fetchone()
        return float(row['qty'] or 0)
    def _eligible_batches(self,package_id,planned_date):
        rows=self.con.execute("""SELECT b.batch_id,b.description lot,b.expiration,COUNT(lb.label_id) quantity
          FROM batches b JOIN labels lb ON lb.batch_id=b.batch_id
          WHERE b.package_id=? AND b.status=1 AND lb.status=1 AND b.expiration IS NOT NULL AND b.expiration>=?
          GROUP BY b.batch_id ORDER BY b.expiration,b.description,b.batch_id""",(package_id,planned_date)).fetchall()
        return [dict(x) for x in rows]
    def _unknown_expiration_count(self,package_id):
        row=self.con.execute("""SELECT COUNT(*) count FROM batches b JOIN labels lb ON lb.batch_id=b.batch_id
          WHERE b.package_id=? AND b.status=1 AND lb.status=1 AND b.expiration IS NULL""",(package_id,)).fetchone()
        return int(row['count'] if isinstance(row,dict) else row[0])
    @staticmethod
    def _fingerprint(candidates):
        snapshot=[(c['package_id'],c['available'],c['in_transit'],c['batches']) for c in candidates]
        return hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()
    def _save(self,result):
        req=result['request']; sid=result['session_id']
        self.con.execute("INSERT INTO decision_sessions(session_id,planned_date,status,rule_version,request_json,result_json,data_time,ai_status,limitation) VALUES(?,?,?,?,?,?,?,?,?)",(sid,req['planned_date'],'calculated',RULE_VERSION,json.dumps(req),json.dumps(result),result['data_timestamp'],result['ai_status'],json.dumps(result['limitations'])))
        for c in result['candidates']:
            first_batch=(c.get('eligible_batches') or [{}])[0].get('batch_id')
            self.con.execute("INSERT INTO decision_candidates(candidate_id,session_id,package_id,requested_quantity,available_quantity,in_transit_quantity,shortage_quantity,rank_no,details_json,batch_id,available_qty,unit) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(c['candidate_id'],sid,c['package_id'],req['quantity'],c['available'],c['in_transit'],c['shortage'] if c['shortage'] is not None else 0,c['rank'],json.dumps(c),first_batch,c['available'],c['unit']))
        self.con.execute("INSERT INTO decision_audits(session_id,action,details,basis_json) VALUES(?,?,?,?)",(sid,'calculated','Deterministic calculation completed',json.dumps({'rule_version':RULE_VERSION,'data_time':result['data_timestamp'],'sources':result['data_sources']})))
    def confirm(self,session_id,candidate_id):
        row=self.con.execute("""SELECT c.candidate_id,s.request_json,s.result_json FROM decision_candidates c
          JOIN decision_sessions s ON s.session_id=c.session_id WHERE c.session_id=? AND c.candidate_id=?""",(session_id,candidate_id)).fetchone()
        if not row: raise ValueError('Candidate does not belong to this decision session')
        saved=json.loads(row['result_json']); req=DecisionRequest(**json.loads(row['request_json']))
        current=[]
        for c in saved['candidates']:
            batches=self._eligible_batches(c['package_id'],req.planned_date)
            current.append({**c,'available':float(sum(x['quantity'] for x in batches)),'in_transit':self._in_transit(c['package_id']),
              'batches':'; '.join(f"{x['lot']}:{x['expiration']}" for x in batches)})
        if self._fingerprint(current) != saved.get('inventory_fingerprint'):
            raise ValueError('Inventory or purchasing data changed; calculate again before confirming')
        cur=self.con.execute("UPDATE decision_sessions SET status='confirmed',confirmed_candidate_id=?,confirmed_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE session_id=? AND status='calculated'",(candidate_id,session_id))
        if cur.rowcount != 1: raise ValueError('Decision is no longer awaiting confirmation')
        self.con.execute("UPDATE decision_candidates SET selected=CASE WHEN candidate_id=? THEN 1 ELSE 0 END WHERE session_id=?",(candidate_id,session_id))
        self.con.execute("INSERT INTO decision_audits(session_id,action,details,operator_choice) VALUES(?,?,?,?)",(session_id,'confirmed',candidate_id,candidate_id)); return True

    def abandon(self, session_id):
        cur=self.con.execute("UPDATE decision_sessions SET status='abandoned' WHERE session_id=? AND status='calculated'",(session_id,))
        if cur.rowcount != 1: raise ValueError('Only an unconfirmed decision can be abandoned')
        self.con.execute("INSERT INTO decision_audits(session_id,action,details) VALUES(?,?,?)",(session_id,'abandoned','User abandoned the suggestion'))
        return True

    def create_purchase_draft(self, session_id):
        """Create one local draft after explicit confirmation; never send it."""
        prior=self.con.execute("SELECT entity_id FROM decision_business_actions WHERE session_id=? AND action='purchase_draft'",(session_id,)).fetchone()
        if prior: return prior['entity_id'] if isinstance(prior,dict) else prior[0]
        row=self.con.execute("SELECT status,confirmed_candidate_id,result_json FROM decision_sessions WHERE session_id=?",(session_id,)).fetchone()
        if not row or row['status']!='confirmed': raise ValueError('Confirm a candidate before creating a purchase draft')
        result=json.loads(row['result_json']); candidate=next((x for x in result['candidates'] if x['candidate_id']==row['confirmed_candidate_id']),None)
        if not candidate or candidate['shortage'] is None or candidate['shortage']<=0: raise ValueError('The confirmed candidate has no determinate purchase shortage')
        quantity=int(candidate['shortage']) if float(candidate['shortage']).is_integer() else int(candidate['shortage'])+1
        try:
            self.con.execute('SAVEPOINT decision_purchase_draft')
            reference=f"AI-{session_id[:8].upper()}"
            cur=self.con.execute("INSERT INTO requests(reference,issued,status) VALUES(?,date('now'),1)",(reference,)); request_id=cur.lastrowid
            self.con.execute("INSERT INTO items(request_id,package_id,quantity,note,status) VALUES(?,?,?,?,1)",(request_id,candidate['package_id'],quantity,f"Decision session {session_id}"))
            self.con.execute("INSERT INTO decision_business_actions(session_id,action,entity_id) VALUES(?,'purchase_draft',?)",(session_id,request_id))
            self.con.execute("UPDATE decision_sessions SET status='business_action_completed' WHERE session_id=?",(session_id,))
            self.con.execute("INSERT INTO decision_audits(session_id,action,details) VALUES(?,?,?)",(session_id,'purchase_draft_created',str(request_id)))
            self.con.execute('RELEASE SAVEPOINT decision_purchase_draft'); return request_id
        except Exception:
            self.con.execute('ROLLBACK TO SAVEPOINT decision_purchase_draft')
            self.con.execute('RELEASE SAVEPOINT decision_purchase_draft')
            raise

    def add_ai_advice(self, result, client=None):
        """Attach optional model wording while preserving deterministic values."""
        client=client or AIAdviceClient()
        try:
            advice=client.explain(result); result['ai_status']='completed'; result['ai_explanation']=advice
            detail=f"AI explanation completed with {client.model}"
        except AIAdviceError as exc:
            result['ai_status']='unavailable'; result['ai_explanation']=None; result['ai_error']=str(exc); detail=str(exc)
        self.save_ai_outcome(result, detail)
        return result

    def save_ai_outcome(self, result, detail):
        """Persist an AI outcome on the database-owning thread."""
        self.con.execute("UPDATE decision_sessions SET result_json=?,ai_status=?,updated_at=CURRENT_TIMESTAMP WHERE session_id=?",(json.dumps(result),result['ai_status'],result['session_id']))
        summary=(result.get('ai_explanation') or {}).get('summary')
        self.con.execute("INSERT INTO decision_audits(session_id,action,details,ai_summary) VALUES(?,?,?,?)",(result['session_id'],'ai_'+result['ai_status'],detail,summary))
