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
        self.unit=tk.StringVar(value='标签'); self.notes=tk.StringVar(); self.planned=tk.StringVar(value=datetime.date.today().isoformat())
        self.status=tk.StringVar(value=_('Enter a material and calculate. AI explanation is optional; rules remain available offline.'))
        self.result=None; self.candidates={}
        self.use_ai=tk.BooleanVar(value=True)
        self._build()
        self.show()
    def _build(self):
        body=ttk.PanedWindow(self,orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH,expand=True,padx=10,pady=10)

        form=ttk.LabelFrame(body,text=_('Decision request'),padding=14,style='App.TLabelframe',width=320)
        body.add(form,weight=0)
        form.columnconfigure(0,weight=1)

        def field(label,variable,row,width=28):
            ttk.Label(form,text=label).grid(row=row,column=0,sticky='w',pady=(8,2))
            entry=ttk.Entry(form,textvariable=variable,width=width)
            entry.grid(row=row+1,column=0,sticky='ew',pady=(0,4))
            return entry

        field(_('Material name'),self.query,0)
        field(_('Specification / concentration'),self.specification,2)
        ttk.Label(form,text=_('Required quantity')).grid(row=4,column=0,sticky='w',pady=(8,2))
        qty=ttk.Frame(form); qty.grid(row=5,column=0,sticky='ew',pady=(0,4)); qty.columnconfigure(0,weight=1)
        ttk.Entry(qty,textvariable=self.quantity,width=12).grid(row=0,column=0,sticky='ew')
        ttk.Combobox(qty,textvariable=self.unit,values=('标签','件','个','毫升','升','克','千克'),width=8,state='readonly').grid(row=0,column=1,padx=(6,0))
        field(_('Planned date (YYYY-MM-DD)'),self.planned,6,16)
        field(_('Purpose / notes'),self.notes,8)
        ttk.Checkbutton(form,text=_('Use AI explanation when configured'),variable=self.use_ai,style='App.TCheckbutton').grid(row=10,column=0,sticky='w',pady=(10,6))
        ttk.Button(form,text=_('Calculate'),command=self.calculate,style='App.TButton').grid(row=11,column=0,sticky='ew',pady=(6,0))
        ttk.Button(form,text=_('Close'),command=self.on_cancel,style='Secondary.TButton').grid(row=12,column=0,sticky='ew',pady=(6,0))

        results=ttk.Frame(body,style='Content.TFrame',padding=(10,0,0,0))
        body.add(results,weight=1)
        ttk.Label(results,text=_('Candidates and calculation basis'),style='Title.TLabel').pack(anchor=tk.W,pady=(0,4))
        ttk.Label(results,textvariable=self.status,wraplength=720).pack(fill=tk.X,pady=(0,8))
        cols=('product','package','available','transit','shortage','location','batches')
        self.tree=ttk.Treeview(results,columns=cols,show='headings',height=12)
        labels=tuple(_(x) for x in ('Product','Package','Available labels','In transit','Shortage','Location','Eligible batches'))
        widths=(125,110,72,68,68,90,145)
        for c,l,w in zip(cols,labels,widths): self.tree.heading(c,text=l); self.tree.column(c,width=w,anchor='center')
        self.tree.pack(fill=tk.BOTH,expand=True)
        ai=ttk.LabelFrame(results,text=_('AI explanation'),padding=6,style='App.TLabelframe'); ai.pack(fill=tk.X,pady=(8,0))
        self.ai_text=tk.Text(ai,height=5,wrap=tk.WORD,state=tk.DISABLED,background='#FFFFFF',foreground='#1F2937',relief=tk.FLAT); self.ai_text.pack(fill=tk.X)
        bottom=ttk.Frame(results,style='Content.TFrame'); bottom.pack(fill=tk.X,pady=(10,0))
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
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)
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
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)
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
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)

    def abandon(self):
        if not self.result: return
        try:
            DecisionService(self.engine.con).abandon(self.result['session_id'])
            self.status.set(_('Suggestion abandoned. No business record was changed.'))
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)

    def open_stock(self):
        self.main_window.on_warehouse()

    def create_draft(self):
        if not self.result: return
        try:
            request_id=DecisionService(self.engine.con).create_purchase_draft(self.result['session_id'])
            self.status.set(_('Purchase draft created:')+f' {request_id}. '+_('Review and send it in Requests.'))
            self.draft_button.config(state=tk.DISABLED); self.main_window.on_open_requests()
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)
