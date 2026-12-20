"""Optional OpenAI Responses API adapter for decision explanations."""
import json
import os
import configparser
from urllib.request import Request, urlopen
from app_config import get_config_path

DEFAULT_ENDPOINT = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-6-luna"

class AIAdviceError(RuntimeError): pass

class AIAdviceClient:
    """Send only validated request/candidate summaries; never receives a database."""
    def __init__(self, api_key=None, endpoint=None, model=None, timeout=90, opener=urlopen):
        config=configparser.ConfigParser(); config.read(get_config_path())
        saved_api_key=config.get('ai','api_key',fallback='').strip()
        saved_endpoint=config.get('ai','ai_endpoint',fallback=config.get('ai','endpoint',fallback=DEFAULT_ENDPOINT))
        saved_model=config.get('ai','ai_model',fallback=config.get('ai','model',fallback=DEFAULT_MODEL))
        saved_timeout=config.getint('ai','ai_timeout_seconds',fallback=config.getint('ai','timeout_seconds',fallback=timeout))
        supplied=[api_key,os.getenv('OPENAI_API_KEY'),saved_api_key]
        self.api_key=next((value for value in supplied if self._valid_key(value)),None)
        if self.api_key is None: self.api_key=next((value for value in supplied if value),None)
        self.endpoint=endpoint or os.getenv('OPENAI_RESPONSES_URL',saved_endpoint)
        self.model=model or os.getenv('OPENAI_MODEL',saved_model)
        self.timeout=int(os.getenv('OPENAI_TIMEOUT_SECONDS',str(saved_timeout)))
        self.opener=opener
    @property
    def configured(self):
        """Only advertise credentials that urllib can safely put in a header."""
        return self._valid_key(self.api_key)
    @staticmethod
    def _valid_key(value):
        return bool(value and value.isascii() and not any(ch.isspace() for ch in value))
    @property
    def configuration_error(self):
        if not self.api_key: return 'A valid OpenAI API key has not been configured. Open Settings and enter one.'
        return 'The configured OpenAI API key is invalid. It must contain only ASCII characters and no spaces.'
    def _require_configured(self):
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
        body={'model':self.model,'instructions':instructions,'input':json.dumps(safe,ensure_ascii=False)}
        req=Request(self.endpoint,data=json.dumps(body).encode(),headers={'Authorization':f'Bearer {self.api_key}','Content-Type':'application/json'},method='POST')
        try:
            with self.opener(req,timeout=self.timeout) as response: raw=json.loads(response.read().decode())
            return self._validate(json.loads(self._output_text(raw)),allowed)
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
        body={'model':self.model,'instructions':instructions,'input':json.dumps({'request':request,'catalog':safe_catalog},ensure_ascii=False)}
        req=Request(self.endpoint,data=json.dumps(body).encode(),headers={'Authorization':f'Bearer {self.api_key}','Content-Type':'application/json'},method='POST')
        try:
            with self.opener(req,timeout=self.timeout) as response: raw=json.loads(response.read().decode())
            data=json.loads(self._output_text(raw)); ids=[]
            for value in data.get('package_ids',[])[:5]:
                try: value=int(value)
                except (TypeError,ValueError): continue
                if value in allowed and value not in ids: ids.append(value)
            return {'package_ids':ids,'reasons':{str(i):str(data.get('reasons',{}).get(str(i),'')) for i in ids},
              'clarifying_questions':[str(x) for x in data.get('clarifying_questions',[])[:3]]}
        except AIAdviceError: raise
        except Exception as exc: raise AIAdviceError(f'AI semantic matching unavailable: {exc}') from exc
    @staticmethod
    def _output_text(response):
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
