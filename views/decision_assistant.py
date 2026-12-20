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
        self.result=None; self.results=[]; self.candidates={}; self.request_items=[]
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
        item_buttons=ttk.Frame(form); item_buttons.grid(row=10,column=0,sticky='ew',pady=(8,2))
        ttk.Button(item_buttons,text=_('Add material'),command=self.add_request_item,style='Secondary.TButton').pack(side=tk.LEFT,fill=tk.X,expand=True)
        ttk.Button(item_buttons,text=_('Remove selected'),command=self.remove_request_item,style='Secondary.TButton').pack(side=tk.LEFT,fill=tk.X,expand=True,padx=(6,0))
        self.request_list=tk.Listbox(form,height=4,exportselection=False)
        self.request_list.grid(row=11,column=0,sticky='ew',pady=(2,4))
        ttk.Label(form,text=_('Add up to 5 materials. If the list is empty, Calculate uses the current form.'),wraplength=290).grid(row=12,column=0,sticky='w')
        ttk.Checkbutton(form,text=_('Use AI explanation when configured'),variable=self.use_ai,style='App.TCheckbutton').grid(row=13,column=0,sticky='w',pady=(10,6))
        ttk.Button(form,text=_('Calculate'),command=self.calculate,style='App.TButton').grid(row=14,column=0,sticky='ew',pady=(6,0))
        ttk.Button(form,text=_('Close'),command=self.on_cancel,style='Secondary.TButton').grid(row=15,column=0,sticky='ew',pady=(6,0))

        results=ttk.Frame(body,style='Content.TFrame',padding=(10,0,0,0))
        body.add(results,weight=1)
        ttk.Label(results,text=_('Candidates and calculation basis'),style='Title.TLabel').pack(anchor=tk.W,pady=(0,4))
        ttk.Label(results,textvariable=self.status,wraplength=720).pack(fill=tk.X,pady=(0,8))
        self.sources=tk.StringVar(value=_('Data sources: not calculated'))
        ttk.Label(results,textvariable=self.sources,wraplength=720).pack(fill=tk.X,pady=(0,8))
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
    def _request_from_form(self):
        return DecisionRequest(self.query.get(),float(self.quantity.get()),self.planned.get(),None,
          self.specification.get(),self.unit.get(),self.notes.get())
    def add_request_item(self):
        try:
            if len(self.request_items)>=5: raise ValueError('A decision request must contain 1 to 5 materials')
            req=self._request_from_form(); req.validate(); self.request_items.append(req)
            self.request_list.insert(tk.END,f"{len(self.request_items)}. {req.query} | {req.quantity:g} {req.unit} | {req.planned_date}")
            self.query.set(''); self.specification.set(''); self.notes.set(''); self.quantity.set(1)
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)
    def remove_request_item(self):
        selected=self.request_list.curselection()
        if not selected: return
        index=selected[0]; self.request_items.pop(index); self.request_list.delete(0,tk.END)
        for number,req in enumerate(self.request_items,1):
            self.request_list.insert(tk.END,f"{number}. {req.query} | {req.quantity:g} {req.unit} | {req.planned_date}")
    def calculate(self):
        try:
            requests=list(self.request_items) if self.request_items else [self._request_from_form()]
            for req in requests: req.validate()
            client=AIAdviceClient()
            if len(requests)==1 and self.use_ai.get() and client.configured:
                req=requests[0]
                catalog=DecisionService(self.engine.con).candidate_catalog()
                self.status.set(_('AI is matching the request to the verified catalog...'))
                threading.Thread(target=self._load_match,args=(req,catalog,client),daemon=True).start(); return
            self._calculate_many_rules(requests)
            if len(requests)==1 and self.use_ai.get() and not client.configured and self.result:
                self.result['ai_status']='unavailable'
                self.result['ai_error']=_(client.configuration_error)
                self._show_ai(self.result)
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)
    def _calculate_many_rules(self,requests):
        try:
            self.results=DecisionService(self.engine.con).calculate_many(requests)
            self.result=self.results[0] if len(self.results)==1 else None
            self._display_results(self.results)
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
            self.results=[self.result]; self._display_results(self.results)
            insufficient=sum(bool(c.get('insufficient_data')) for c in self.result['candidates'])
            self.status.set(_('Candidate calculation summary').format(
                count=len(self.candidates),
                insufficient=insufficient,
                rule=self.result['rule_version'],
                data_time=self.result['data_timestamp'],
            ))
            if self.use_ai.get():
                self.status.set(self.status.get()+' '+_('Requesting optional AI explanation...'))
                self.ai_text.config(state=tk.NORMAL); self.ai_text.delete('1.0',tk.END)
                self.ai_text.insert('1.0',_('Local AI is generating an explanation. This may take 30-60 seconds on CPU.'))
                self.ai_text.config(state=tk.DISABLED)
                snapshot=self.result
                threading.Thread(target=self._load_ai,args=(snapshot,),daemon=True).start()
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)
    def _display_results(self,results):
        for item in self.tree.get_children(): self.tree.delete(item)
        self.candidates=self._candidate_index(results)
        for result in results:
            query=result['request']['query']
            for c in result['candidates']:
                basis=c.get('conversion_basis') or {}
                shortage=_('Cannot determine') if c['shortage'] is None else round(c['shortage'],3)
                batches=c['batches'] or _('Unknown')
                if basis: batches=f"{batches} | {basis['requested_quantity']} {basis['requested_unit']} = {basis['demand_in_labels']:.3g} labels"
                self.tree.insert('',tk.END,iid=c['candidate_id'],values=(f"{query}: {c['product_name']}",c['packaging'],c['available'],c['in_transit'],shortage,c['location'],batches))
        all_candidates=[c for result in results for c in result['candidates']]
        insufficient=sum(bool(c.get('insufficient_data')) for c in all_candidates)
        sources=sorted({source for result in results for source in result['data_sources']})
        self.sources.set(_('Data sources:')+' '+', '.join(sources)+'. '+_('Filters: enabled products/packages/batches, in-stock labels, expiration on or after planned date, sent open purchasing items.'))
        self.status.set(_('Multi-material calculation summary').format(items=len(results),count=len(all_candidates),insufficient=insufficient))
    @staticmethod
    def _candidate_index(results):
        """Keep UI navigation references outside the serializable decision result."""
        return {str(c['candidate_id']):(c,result) for result in results for c in result['candidates']}
    def _load_ai(self,result):
        client=AIAdviceClient()
        try:
            advice=client.explain(result); outcome=('completed',advice,None,f'AI explanation completed with {client.model}')
        except AIAdviceError as exc:
            outcome=('unavailable',None,str(exc),str(exc))
        except Exception as exc:
            error=f'Unexpected local AI error: {exc}'
            outcome=('unavailable',None,error,error)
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
        if not selected:
            messagebox.showwarning(_('Inventory Decision Assistant'),_('Select a calculated candidate first.'),parent=self); return
        try:
            c,result=self.candidates[selected[0]]
            DecisionService(self.engine.con).confirm(result['session_id'],selected[0])
            self.result=result
            self.status.set(_('Suggestion confirmed without business write').format(product=c['product_name']))
            self.stock_button.config(state=tk.NORMAL); self.draft_button.config(state=tk.NORMAL if c.get('shortage') else tk.DISABLED)
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)

    def abandon(self):
        selected=self.tree.selection()
        if selected: self.result=self.candidates[selected[0]][1]
        if not self.result: return
        try:
            DecisionService(self.engine.con).abandon(self.result['session_id'])
            self.status.set(_('Suggestion abandoned. No business record was changed.'))
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),_(str(exc)),parent=self)

    def open_stock(self):
        self.main_window.on_warehouse()

    def create_draft(self):
        selected=self.tree.selection()
        if selected: self.result=self.candidates[selected[0]][1]
        if not self.result: return
        try:
            request_id=DecisionService(self.engine.con).create_purchase_draft(self.result['session_id'])
            self.status.set(_('Purchase draft created:')+f' {request_id}. '+_('Review and send it in Requests.'))
            self.draft_button.config(state=tk.DISABLED); self.main_window.on_open_requests()
        except Exception as exc: messagebox.showerror(_('Inventory Decision Assistant'),str(exc),parent=self)
