"""Deterministic inventory decision support; AI text is deliberately optional."""
from dataclasses import dataclass, asdict
from datetime import date
import json, uuid
from ai_advice import AIAdviceClient, AIAdviceError

RULE_VERSION = '1.0'

@dataclass(frozen=True)
class DecisionRequest:
    query: str
    quantity: float
    planned_date: str
    package_id: int | None = None
    def validate(self):
        if not self.query.strip(): raise ValueError('Material name is required')
        if self.quantity <= 0: raise ValueError('Quantity must be greater than zero')
        if date.fromisoformat(self.planned_date) < date.today(): raise ValueError('Planned date cannot be in the past')

class DecisionService:
    """Compute traceable candidates without allowing model-driven writes."""
    def __init__(self, connection): self.con = connection
    def calculate(self, request):
        request.validate(); session_id=uuid.uuid4().hex; args=[]; where='p.status=1 AND pk.status=1'
        if request.package_id is not None:
            where+=' AND pk.package_id=?'; args.append(request.package_id)
        else:
            where+=" AND (lower(p.description) LIKE ? OR lower(COALESCE(pk.commercial_name,'')) LIKE ? OR lower(pk.packaging) LIKE ?)"
            token=f"%{request.query.strip().lower()}%"; args.extend([token,token,token])
        sql=f"""SELECT pk.package_id,p.description product_name,pk.commercial_name,pk.packaging,
          s.description supplier,COALESCE(l.description,'') location,
          COUNT(CASE WHEN lb.status=1 AND b.status=1 AND (b.expiration IS NULL OR b.expiration>=?) THEN 1 END) available,
          GROUP_CONCAT(CASE WHEN lb.status=1 AND b.status=1 AND (b.expiration IS NULL OR b.expiration>=?)
            THEN b.description || ':' || COALESCE(b.expiration,'unknown') END) batches
          FROM packages pk JOIN products p ON p.product_id=pk.product_id
          LEFT JOIN suppliers s ON s.supplier_id=pk.supplier_id LEFT JOIN locations l ON l.location_id=pk.location_id
          LEFT JOIN batches b ON b.package_id=pk.package_id LEFT JOIN labels lb ON lb.batch_id=b.batch_id
          WHERE {where} GROUP BY pk.package_id ORDER BY available DESC,p.description,pk.packaging"""
        rows=self.con.execute(sql,(request.planned_date,request.planned_date,*args)).fetchall(); candidates=[]
        for rank,row in enumerate(rows,1):
            r=dict(row); transit=self._in_transit(r['package_id']); available=float(r['available'] or 0)
            shortage=max(0.0,request.quantity-available-transit); cid=f"{session_id}:{r['package_id']}"
            candidates.append({'candidate_id':cid,'rank':rank,**r,'available':available,'in_transit':transit,
             'shortage':shortage,'status':'available' if shortage==0 else ('partial' if available+transit>0 else 'unavailable')})
        result={'session_id':session_id,'rule_version':RULE_VERSION,'data_timestamp':date.today().isoformat(),
         'request':asdict(request),'candidates':candidates,
         'limitations':['Historical inventory events may be incomplete before this version.'],
         'ai_status':'not_configured','ai_explanation':None}
        self._save(result); return result
    def _in_transit(self,package_id):
        row=self.con.execute("""SELECT COALESCE(SUM(MAX(i.quantity-COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0),0)),0) qty
          FROM items i JOIN requests r ON r.request_id=i.request_id WHERE i.package_id=? AND i.status=1 AND r.status=2""",(package_id,)).fetchone()
        return float(row['qty'] or 0)
    def _save(self,result):
        req=result['request']; sid=result['session_id']
        self.con.execute("INSERT INTO decision_sessions(session_id,planned_date,status,rule_version,request_json,result_json) VALUES(?,?,?,?,?,?)",(sid,req['planned_date'],'calculated',RULE_VERSION,json.dumps(req),json.dumps(result)))
        for c in result['candidates']:
            self.con.execute("INSERT INTO decision_candidates(candidate_id,session_id,package_id,requested_quantity,available_quantity,in_transit_quantity,shortage_quantity,rank_no,details_json) VALUES(?,?,?,?,?,?,?,?,?)",(c['candidate_id'],sid,c['package_id'],req['quantity'],c['available'],c['in_transit'],c['shortage'],c['rank'],json.dumps(c)))
        self.con.execute("INSERT INTO decision_audits(session_id,action,details) VALUES(?,?,?)",(sid,'calculated','Deterministic calculation completed'))
    def confirm(self,session_id,candidate_id):
        row=self.con.execute("SELECT candidate_id FROM decision_candidates WHERE session_id=? AND candidate_id=?",(session_id,candidate_id)).fetchone()
        if not row: raise ValueError('Candidate does not belong to this decision session')
        cur=self.con.execute("UPDATE decision_sessions SET status='confirmed',confirmed_candidate_id=?,confirmed_at=CURRENT_TIMESTAMP WHERE session_id=? AND status='calculated'",(candidate_id,session_id))
        if cur.rowcount != 1: raise ValueError('Decision is no longer awaiting confirmation')
        self.con.execute("INSERT INTO decision_audits(session_id,action,details) VALUES(?,?,?)",(session_id,'confirmed',candidate_id)); return True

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
        self.con.execute("UPDATE decision_sessions SET result_json=? WHERE session_id=?",(json.dumps(result),result['session_id']))
        self.con.execute("INSERT INTO decision_audits(session_id,action,details) VALUES(?,?,?)",(result['session_id'],'ai_'+result['ai_status'],detail))
