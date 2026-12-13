"""Inventory decision assistant UI with deterministic fallback."""
import datetime
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from decision_service import DecisionRequest, DecisionService
from ai_advice import AIAdviceClient, AIAdviceError
from i18n import _
from views.parent_view import ParentView

class UI(ParentView):
    def __init__(self, parent):
        super().__init__(parent, name='decision_assistant')
        if self._reusing:
            return
        self.title(_('Inventory Decision Assistant'))
        self.query=tk.StringVar(); self.specification=tk.StringVar(); self.quantity=tk.DoubleVar(value=1)
        self.unit=tk.StringVar(value='labels'); self.notes=tk.StringVar(); self.planned=tk.StringVar(value=datetime.date.today().isoformat())
        self.status=tk.StringVar(value=_('Enter a material and calculate. AI explanation is optional; rules remain available offline.'))
        self.result=None; self.candidates={}
        self.use_ai=tk.BooleanVar(value=True)
        self._build()
        self.show()
    def _build(self):
        form=ttk.LabelFrame(self,text=_('Decision request'),padding=10,style='App.TLabelframe'); form.pack(fill=tk.X,padx=10,pady=10)
        ttk.Label(form,text=_('Material name')).grid(row=0,column=0,sticky='w'); ttk.Entry(form,textvariable=self.query,width=36).grid(row=0,column=1,padx=6)
        ttk.Label(form,text=_('Specification / concentration')).grid(row=0,column=2,sticky='w'); ttk.Entry(form,textvariable=self.specification,width=18).grid(row=0,column=3,padx=6)
        ttk.Label(form,text=_('Required quantity')).grid(row=0,column=4,sticky='w'); ttk.Entry(form,textvariable=self.quantity,width=8).grid(row=0,column=5,padx=4)
        ttk.Combobox(form,textvariable=self.unit,values=('labels','件','个','mL','L','g','kg'),width=7).grid(row=0,column=6,padx=4)
        ttk.Label(form,text=_('Planned date (YYYY-MM-DD)')).grid(row=1,column=0,sticky='w',pady=(6,0)); ttk.Entry(form,textvariable=self.planned,width=14).grid(row=1,column=1,padx=6,pady=(6,0))
        ttk.Label(form,text=_('Purpose / notes')).grid(row=1,column=2,sticky='w',pady=(6,0)); ttk.Entry(form,textvariable=self.notes,width=28).grid(row=1,column=3,columnspan=2,padx=6,pady=(6,0),sticky='ew')
        ttk.Checkbutton(form,text=_('Use AI explanation when configured'),variable=self.use_ai).grid(row=2,column=1,columnspan=3,sticky='w',pady=(6,0))
        ttk.Button(form,text=_('Calculate'),command=self.calculate,style='App.TButton').grid(row=0,column=7,padx=8)
        cols=('product','package','available','transit','shortage','location','batches')
        self.tree=ttk.Treeview(self,columns=cols,show='headings',height=14)
        labels=tuple(_(x) for x in ('Product','Package','Available labels','In transit','Shortage','Location','Eligible batches'))
        widths=(150,130,90,80,80,110,220)
        for c,l,w in zip(cols,labels,widths): self.tree.heading(c,text=l); self.tree.column(c,width=w,anchor='center')
        self.tree.pack(fill=tk.BOTH,expand=True,padx=10)
        ai=ttk.LabelFrame(self,text=_('AI explanation'),padding=6,style='App.TLabelframe'); ai.pack(fill=tk.X,padx=10,pady=(8,0))
        self.ai_text=tk.Text(ai,height=5,wrap=tk.WORD,state=tk.DISABLED,background='#FFFFFF',foreground='#1F2937',relief=tk.FLAT); self.ai_text.pack(fill=tk.X)
        bottom=ttk.Frame(self); bottom.pack(fill=tk.X,padx=10,pady=10)
        ttk.Label(bottom,textvariable=self.status,wraplength=700).pack(side=tk.LEFT,fill=tk.X,expand=True)
        self.draft_button=ttk.Button(bottom,text=_('Create purchase draft'),command=self.create_draft,state=tk.DISABLED,style='Warning.TButton'); self.draft_button.pack(side=tk.RIGHT,padx=4)
        self.stock_button=ttk.Button(bottom,text=_('Open stock'),command=self.open_stock,state=tk.DISABLED,style='App.TButton'); self.stock_button.pack(side=tk.RIGHT,padx=4)
        ttk.Button(bottom,text=_('Abandon suggestion'),command=self.abandon,style='Secondary.TButton').pack(side=tk.RIGHT,padx=4)
        ttk.Button(bottom,text=_('Confirm selected suggestion'),command=self.confirm,style='Success.TButton').pack(side=tk.RIGHT,padx=4)
    def calculate(self):
        try:
            req=DecisionRequest(self.query.get(),float(self.quantity.get()),self.planned.get(),None,
              self.specification.get(),self.unit.get(),self.notes.get())
            req.validate(); client=AIAdviceClient()
            if self.use_ai.get() and client.configured:
                catalog=DecisionService(self.engine.con).candidate_catalog()
                self.status.set(_('AI is matching the request to the verified catalog...'))
                threading.Thread(target=self._load_match,args=(req,catalog,client),daemon=True).start(); return
            self._calculate_rules(req,None,None)
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)
    def _load_match(self,req,catalog,client):
        try: outcome=(client.match_candidates(req.__dict__,catalog),None)
        except AIAdviceError as exc: outcome=(None,str(exc))
        self.after(0,lambda:self._calculate_rules(req,outcome[0],outcome[1]))
    def _calculate_rules(self,req,match,error):
        try:
            package_ids=match['package_ids'] if match and match['package_ids'] else None
            self.result=DecisionService(self.engine.con).calculate(req,package_ids)
            if match: self.result['semantic_match']=match
            if error: self.result['semantic_match_error']=error
            for item in self.tree.get_children(): self.tree.delete(item)
            self.candidates={}
            for c in self.result['candidates']:
                self.candidates[c['candidate_id']]=c
                self.tree.insert('',tk.END,iid=c['candidate_id'],values=(c['product_name'],c['packaging'],c['available'],c['in_transit'],c['shortage'],c['location'],c['batches'] or _('Unknown')))
            insufficient=sum(bool(c.get('insufficient_data')) for c in self.result['candidates'])
            self.status.set(_('Candidate calculation summary').format(
                count=len(self.candidates),
                insufficient=insufficient,
                rule=self.result['rule_version'],
                data_time=self.result['data_timestamp'],
            ))
            if self.use_ai.get():
                self.status.set(self.status.get()+' '+_('Requesting optional AI explanation...'))
                snapshot=self.result
                threading.Thread(target=self._load_ai,args=(snapshot,),daemon=True).start()
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)
    def _load_ai(self,result):
        client=AIAdviceClient()
        try:
            advice=client.explain(result); outcome=('completed',advice,None,f'AI explanation completed with {client.model}')
        except AIAdviceError as exc:
            outcome=('unavailable',None,str(exc),str(exc))
        self.after(0,lambda:self._apply_ai(result,outcome))
    def _apply_ai(self,result,outcome):
        if not self.result or self.result['session_id'] != result['session_id']: return
        status,advice,error,detail=outcome; result['ai_status']=status; result['ai_explanation']=advice
        if error: result['ai_error']=error
        DecisionService(self.engine.con).save_ai_outcome(result,detail)
        self._show_ai(result)
    def _show_ai(self,result):
        self.ai_text.config(state=tk.NORMAL); self.ai_text.delete('1.0',tk.END)
        if result['ai_status']=='completed':
            advice=result['ai_explanation']; lines=[advice['summary']]
            lines += [f"{_('Question:')} {q}" for q in advice['clarifying_questions']]
            lines += [f"{x['candidate_id']}: {x['explanation']}" for x in advice['candidate_explanations']]
            lines += [f"{_('Limitation:')} {x}" for x in advice['limitations']]
            self.ai_text.insert('1.0','\n'.join(lines)); self.status.set(_('Rule calculation complete; AI explanation received. Review before confirming.'))
        else:
            self.ai_text.insert('1.0',_('AI unavailable. Deterministic candidates and shortage remain valid.')+'\n'+result.get('ai_error',''))
            self.status.set(_('Rule calculation complete; AI unavailable, so fallback results are shown.'))
        self.ai_text.config(state=tk.DISABLED)
    def confirm(self):
        selected=self.tree.selection()
        if not self.result or not selected:
            messagebox.showwarning(_('Inventory Decision Assistant'),_('Select a calculated candidate first.'),parent=self); return
        try:
            DecisionService(self.engine.con).confirm(self.result['session_id'],selected[0])
            c=self.candidates[selected[0]]
            self.status.set(_('Suggestion confirmed without business write').format(product=c['product_name']))
            self.stock_button.config(state=tk.NORMAL); self.draft_button.config(state=tk.NORMAL if c.get('shortage') else tk.DISABLED)
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)

    def abandon(self):
        if not self.result: return
        try:
            DecisionService(self.engine.con).abandon(self.result['session_id'])
            self.status.set(_('Suggestion abandoned. No business record was changed.'))
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)

    def open_stock(self):
        self.main_window.on_warehouse()

    def create_draft(self):
        if not self.result: return
        try:
            request_id=DecisionService(self.engine.con).create_purchase_draft(self.result['session_id'])
            self.status.set(_('Purchase draft created:')+f' {request_id}. '+_('Review and send it in Requests.'))
            self.draft_button.config(state=tk.DISABLED); self.main_window.on_open_requests()
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)
