"""Optional OpenAI Responses API adapter for decision explanations."""
import json
import os
import configparser
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from app_config import get_config_path, read_config

DEFAULT_ENDPOINT = "http://localhost:11434/v1/responses"
DEFAULT_MODEL = "qwen3:4b"

class AIAdviceError(RuntimeError): pass

class AIAdviceClient:
    """Send only validated request/candidate summaries; never receives a database."""
    def __init__(self, api_key=None, endpoint=None, model=None, timeout=90, opener=urlopen):
        config=read_config(get_config_path())
        saved_api_key=config.get('ai','api_key',fallback='').strip()
        saved_endpoint=config.get('ai','ai_endpoint',fallback=config.get('ai','endpoint',fallback=DEFAULT_ENDPOINT))
        saved_model=config.get('ai','ai_model',fallback=config.get('ai','model',fallback=DEFAULT_MODEL))
        saved_timeout=config.getint('ai','ai_timeout_seconds',fallback=config.getint('ai','timeout_seconds',fallback=timeout))
        supplied=[api_key,os.getenv('OPENAI_API_KEY'),saved_api_key]
        self.api_key=next((value for value in supplied if self._valid_key(value)),None)
        if self.api_key is None: self.api_key=next((value for value in supplied if value),None)
        # Values saved in Inventarium settings are authoritative.  A workstation's
        # unrelated cloud environment variables must not override local Ollama.
        self.endpoint=endpoint or saved_endpoint or os.getenv('OPENAI_RESPONSES_URL',DEFAULT_ENDPOINT)
        self.model=model or saved_model or os.getenv('OPENAI_MODEL',DEFAULT_MODEL)
        self.timeout=int(os.getenv('OPENAI_TIMEOUT_SECONDS',str(saved_timeout)))
        self.opener=opener
    @property
    def configured(self):
        """Only advertise credentials that urllib can safely put in a header."""
        return self.is_local or self._valid_key(self.api_key)
    @property
    def is_local(self):
        try: return urlparse(self.endpoint).hostname in {'localhost','127.0.0.1','::1'}
        except ValueError: return False
    @staticmethod
    def _valid_key(value):
        return bool(value and value.isascii() and not any(ch.isspace() for ch in value))
    @property
    def configuration_error(self):
        if self.is_local: return 'Ollama is not available. Install/start Ollama and download the configured local model.'
        if not self.api_key: return 'A valid OpenAI API key has not been configured. Open Settings and enter one.'
        return 'The configured OpenAI API key is invalid. It must contain only ASCII characters and no spaces.'
    def _require_configured(self):
        if self.is_local: return
        if not self.api_key:
            raise AIAdviceError('OPENAI_API_KEY is not configured')
        if not self.api_key.isascii() or any(ch.isspace() for ch in self.api_key):
            raise AIAdviceError('OPENAI_API_KEY must be an ASCII API key without spaces; remove placeholder text and configure a real key')
    def explain(self, result):
        self._require_configured()
        allowed={c['candidate_id'] for c in result['candidates']}
        safe={'request':result['request'],'data_timestamp':result['data_timestamp'],'rule_version':result['rule_version'],
          'candidates':[{'candidate_id':c['candidate_id'],'product_name':c['product_name'],'commercial_name':c.get('commercial_name'),
            'packaging':c['packaging'],'available':c['available'],'in_transit':c['in_transit'],'shortage':c['shortage'],
            'location':c['location'],'batches':c.get('batches'),'status':c['status']} for c in result['candidates']]}
        instructions=("Respond in Simplified Chinese. Explain laboratory inventory decision-support results. Never change numeric values. Do not give chemical safety, "
          "experimental procedure, purchasing approval, or inventory-write instructions. Return JSON only with summary (string), "
          "clarifying_questions (array, maximum 3), candidate_explanations (array of candidate_id/explanation objects), and limitations (array).")
        prompt=json.dumps(safe,ensure_ascii=False)
        if self.is_local: prompt += '\n所有字符串字段必须使用简体中文。'
        schema={'type':'object','properties':{
          'summary':{'type':'string'},'clarifying_questions':{'type':'array','items':{'type':'string'},'maxItems':3},
          'candidate_explanations':{'type':'array','items':{'type':'object','properties':{
            'candidate_id':{'type':'integer'},'explanation':{'type':'string'}},'required':['candidate_id','explanation'],'additionalProperties':False}},
          'limitations':{'type':'array','items':{'type':'string'}}},
          'required':['summary','clarifying_questions','candidate_explanations','limitations'],'additionalProperties':False}
        body={'model':self.model,'instructions':instructions,'input':prompt,
          'text':{'format':{'type':'json_schema','name':'decision_explanation','schema':schema,'strict':True}}}
        req=self._request(body)
        try:
            with self.opener(req,timeout=self.timeout) as response: raw=json.loads(response.read().decode())
            return self._validate(self._parse_json_text(self._output_text(raw)),allowed)
        except AIAdviceError: raise
        except Exception as exc: raise AIAdviceError(f'AI advice unavailable: {exc}') from exc
    def match_candidates(self, request, catalog):
        """Map natural-language wording to real catalog IDs; never invent an entity."""
        self._require_configured()
        allowed={int(x['package_id']) for x in catalog}
        safe_catalog=[{k:x.get(k) for k in ('package_id','product_name','commercial_name','packaging','supplier_code','supplier')} for x in catalog]
        instructions=("Respond in Simplified Chinese. Match the inventory request to catalog entries. Distinguish concentration, specification and packaging; do not silently merge ambiguity. "
          "Return JSON only: package_ids (array of integer IDs, maximum 5), reasons (object keyed by ID), clarifying_questions (array, maximum 3). "
          "Use only IDs present in the catalog. Return an empty array when there is no defensible match.")
        prompt=json.dumps({'request':request,'catalog':safe_catalog},ensure_ascii=False)
        if self.is_local: prompt += '\n所有字符串字段必须使用简体中文。'
        schema={'type':'object','properties':{
          'package_ids':{'type':'array','items':{'type':'integer'},'maxItems':5},
          'reasons':{'type':'object','additionalProperties':{'type':'string'}},
          'clarifying_questions':{'type':'array','items':{'type':'string'},'maxItems':3}},
          'required':['package_ids','reasons','clarifying_questions'],'additionalProperties':False}
        body={'model':self.model,'instructions':instructions,'input':prompt,
          'text':{'format':{'type':'json_schema','name':'catalog_match','schema':schema,'strict':True}}}
        req=self._request(body)
        try:
            with self.opener(req,timeout=self.timeout) as response: raw=json.loads(response.read().decode())
            data=self._parse_json_text(self._output_text(raw)); ids=[]
            for value in data.get('package_ids',[])[:5]:
                try: value=int(value)
                except (TypeError,ValueError): continue
                if value in allowed and value not in ids: ids.append(value)
            raw_reasons=data.get('reasons',{})
            if isinstance(raw_reasons,dict): reasons={str(i):str(raw_reasons.get(str(i),raw_reasons.get(i,''))) for i in ids}
            elif isinstance(raw_reasons,list): reasons={str(i):str(raw_reasons[n]) if n<len(raw_reasons) else '' for n,i in enumerate(ids)}
            else: reasons={str(i):'' for i in ids}
            return {'package_ids':ids,'reasons':reasons,
              'clarifying_questions':[str(x) for x in data.get('clarifying_questions',[])[:3]]}
        except AIAdviceError: raise
        except Exception as exc: raise AIAdviceError(f'AI semantic matching unavailable: {exc}') from exc
    def _request(self, body):
        headers={'Content-Type':'application/json'}
        if self.is_local:
            body={**body,'stream':False,'think':False,'max_output_tokens':768,'temperature':0.1}
        else: headers['Authorization']=f'Bearer {self.api_key}'
        return Request(self.endpoint,data=json.dumps(body).encode(),headers=headers,method='POST')
    @staticmethod
    def _parse_json_text(text):
        """Accept plain JSON and common fenced JSON returned by local models."""
        value=text.strip()
        if value.startswith('```'):
            value=value.split('\n',1)[1] if '\n' in value else value[3:]
            if value.endswith('```'): value=value[:-3]
            value=value.strip()
        try: return json.loads(value)
        except json.JSONDecodeError:
            start=value.find('{'); end=value.rfind('}')
            if start>=0 and end>start: return json.loads(value[start:end+1])
            raise AIAdviceError('AI response did not contain valid JSON')
    @staticmethod
    def _output_text(response):
        if isinstance(response.get('message'),dict) and isinstance(response['message'].get('content'),str):
            return response['message']['content']
        if isinstance(response.get('output_text'),str): return response['output_text']
        for item in response.get('output',[]):
            if item.get('type')=='message':
                for part in item.get('content',[]):
                    if part.get('type')=='output_text' and isinstance(part.get('text'),str): return part['text']
        raise AIAdviceError('Responses API returned no output text')
    @staticmethod
    def _validate(advice,allowed):
        if not isinstance(advice,dict) or not isinstance(advice.get('summary'),str): raise AIAdviceError('Invalid AI response schema')
        questions=advice.get('clarifying_questions',[])
        if not isinstance(questions,list): raise AIAdviceError('Invalid clarifying questions')
        explanations=[]
        for item in advice.get('candidate_explanations',[]):
            if isinstance(item,dict) and item.get('candidate_id') in allowed and isinstance(item.get('explanation'),str): explanations.append(item)
        return {'summary':advice['summary'],'clarifying_questions':[str(x) for x in questions[:3]],
          'candidate_explanations':explanations,'limitations':[str(x) for x in advice.get('limitations',[])]}
