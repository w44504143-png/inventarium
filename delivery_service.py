"""Atomic, idempotent delivery posting application service."""
from dataclasses import dataclass
import json


@dataclass(frozen=True)
class DeliveryCommand:
    correlation_id: str
    item_id: int
    package_id: int
    quantity: int
    ddt: str
    delivered: str
    labels_count: int
    batch_id: int | None = None
    lot: str = ''
    expiration: str | None = None


class DeliveryService:
    def __init__(self, connection, tick_factory):
        self.con=connection; self.tick_factory=tick_factory

    def commit(self, cmd: DeliveryCommand, fail_after=None):
        prior=self.con.execute('SELECT result_json FROM delivery_commits WHERE correlation_id=?',(cmd.correlation_id,)).fetchone()
        if prior: return json.loads(prior['result_json'] if isinstance(prior,dict) else prior[0])
        if cmd.quantity < 1 or cmd.labels_count < 1: raise ValueError('Quantity and label count must be positive')
        try:
            self.con.execute('BEGIN IMMEDIATE')
            item=self.con.execute("""SELECT i.request_id,i.quantity ordered,i.status,r.status request_status,
              COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0) delivered
              FROM items i JOIN requests r ON r.request_id=i.request_id WHERE i.item_id=? AND i.package_id=?""",
              (cmd.item_id,cmd.package_id)).fetchone()
            if not item or item['status']!=1 or item['request_status']!=2: raise ValueError('Item is not open for delivery')
            if cmd.quantity > item['ordered']-item['delivered']: raise ValueError('Delivery quantity exceeds remaining quantity')
            batch_id=cmd.batch_id
            if batch_id:
                batch=self.con.execute('SELECT batch_id FROM batches WHERE batch_id=? AND package_id=? AND status=1',(batch_id,cmd.package_id)).fetchone()
                if not batch: raise ValueError('Batch does not belong to this package')
            else:
                if not cmd.lot: raise ValueError('Lot is required')
                cur=self.con.execute('INSERT INTO batches(package_id,description,expiration,status) VALUES(?,?,?,1)',(cmd.package_id,cmd.lot,cmd.expiration)); batch_id=cur.lastrowid
            if fail_after=='batch': raise RuntimeError('Injected failure after batch')
            cur=self.con.execute('INSERT INTO deliveries(item_id,package_id,ddt,delivered,quantity,status) VALUES(?,?,?,?,?,1)',(cmd.item_id,cmd.package_id,cmd.ddt,cmd.delivered,cmd.quantity)); delivery_id=cur.lastrowid
            label_ids=[]
            for _ in range(cmd.labels_count):
                cur=self.con.execute('INSERT INTO labels(batch_id,tick,status) VALUES(?,?,1)',(batch_id,self.tick_factory())); label_ids.append(cur.lastrowid)
                self.con.execute("""INSERT INTO inventory_events(label_id,batch_id,package_id,event_type,previous_status,new_status,source,correlation_id)
                  VALUES(?,?,?,'delivery',NULL,1,'delivery',?)""",(cur.lastrowid,batch_id,cmd.package_id,cmd.correlation_id))
            if fail_after=='labels': raise RuntimeError('Injected failure after labels')
            pending_row=self.con.execute("""SELECT COUNT(*) FROM items i WHERE i.request_id=? AND i.status=1 AND i.quantity>
              COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0)""",(item['request_id'],)).fetchone()
            pending=next(iter(pending_row.values())) if isinstance(pending_row,dict) else pending_row[0]
            closed=pending==0
            if closed: self.con.execute('UPDATE requests SET status=0 WHERE request_id=?',(item['request_id'],))
            result={'delivery_id':delivery_id,'batch_id':batch_id,'label_ids':label_ids,'request_closed':closed}
            self.con.execute('INSERT INTO delivery_commits(correlation_id,delivery_id,item_id,result_json) VALUES(?,?,?,?)',(cmd.correlation_id,delivery_id,cmd.item_id,json.dumps(result)))
            self.con.commit(); return result
        except Exception:
            self.con.rollback(); raise
