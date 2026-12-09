"""Optional OpenAI Responses API adapter for decision explanations."""
import json
import os
import configparser
from pathlib import Path
from urllib.request import Request, urlopen

DEFAULT_ENDPOINT = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-6-luna"

class AIAdviceError(RuntimeError): pass

class AIAdviceClient:
    """Send only validated request/candidate summaries; never receives a database."""
    def __init__(self, api_key=None, endpoint=None, model=None, timeout=90, opener=urlopen):
        config=configparser.ConfigParser(); config.read(Path(__file__).with_name('config.ini'))
        saved_endpoint=config.get('ai','endpoint',fallback=DEFAULT_ENDPOINT)
        saved_model=config.get('ai','model',fallback=DEFAULT_MODEL)
        saved_timeout=config.getint('ai','timeout_seconds',fallback=timeout)
        self.api_key=api_key or os.getenv('OPENAI_API_KEY')
        self.endpoint=endpoint or os.getenv('OPENAI_RESPONSES_URL',saved_endpoint)
        self.model=model or os.getenv('OPENAI_MODEL',saved_model)
        self.timeout=int(os.getenv('OPENAI_TIMEOUT_SECONDS',str(saved_timeout)))
        self.opener=opener
    @property
    def configured(self): return bool(self.api_key)
    def explain(self, result):
        if not self.configured: raise AIAdviceError('OPENAI_API_KEY is not configured')
        allowed={c['candidate_id'] for c in result['candidates']}
        safe={'request':result['request'],'data_timestamp':result['data_timestamp'],'rule_version':result['rule_version'],
          'candidates':[{'candidate_id':c['candidate_id'],'product_name':c['product_name'],'commercial_name':c.get('commercial_name'),
            'packaging':c['packaging'],'available':c['available'],'in_transit':c['in_transit'],'shortage':c['shortage'],
            'location':c['location'],'batches':c.get('batches'),'status':c['status']} for c in result['candidates']]}
        instructions=("Explain laboratory inventory decision-support results. Never change numeric values. Do not give chemical safety, "
          "experimental procedure, purchasing approval, or inventory-write instructions. Return JSON only with summary (string), "
          "clarifying_questions (array, maximum 3), candidate_explanations (array of candidate_id/explanation objects), and limitations (array).")
        body={'model':self.model,'instructions':instructions,'input':json.dumps(safe,ensure_ascii=False)}
        req=Request(self.endpoint,data=json.dumps(body).encode(),headers={'Authorization':f'Bearer {self.api_key}','Content-Type':'application/json'},method='POST')
        try:
            with self.opener(req,timeout=self.timeout) as response: raw=json.loads(response.read().decode())
            return self._validate(json.loads(self._output_text(raw)),allowed)
        except AIAdviceError: raise
        except Exception as exc: raise AIAdviceError(f'AI advice unavailable: {exc}') from exc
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
