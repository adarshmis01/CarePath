from __future__ import annotations
import hashlib,json,os,re,secrets,sqlite3,uuid
from datetime import datetime,timezone,date
from pathlib import Path
from statistics import median
from typing import Optional,TypedDict
import chromadb
from fastapi import FastAPI,Header,HTTPException,Request
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph,START,END
from pydantic import BaseModel,Field
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data'; DATA.mkdir(exist_ok=True)
OPS_DB=Path(os.getenv('CAREPATH_DB',str(DATA/'carepath.sqlite3'))); OPS_DB.parent.mkdir(parents=True,exist_ok=True)
RUNS_DB=Path(os.getenv('CAREPATH_RUNS_DB',str(DATA/'runs.sqlite'))); RUNS_DB.parent.mkdir(parents=True,exist_ok=True)
CHROMA_DIR=Path(os.getenv('CAREPATH_CHROMA_DIR',str(DATA/'chroma'))); CHROMA_DIR.mkdir(parents=True,exist_ok=True)
ADMIN_TOKEN=os.getenv('CAREPATH_ADMIN_TOKEN',''); ENV=os.getenv('CAREPATH_ENV','development').lower()
if ENV=='production' and not ADMIN_TOKEN: raise RuntimeError('CAREPATH_ADMIN_TOKEN is required in production')
chroma=chromadb.PersistentClient(path=str(CHROMA_DIR)); kb=chroma.get_or_create_collection('payer_policies')
POLICIES=[
{'id':'cms-0057-f','publisher':'CMS','title':'Interoperability and Prior Authorization Final Rule','url':'https://www.cms.gov/newsroom/fact-sheets/cms-interoperability-prior-authorization-final-rule-cms-0057-f','version':'CMS-0057-F','published':'2024-01-17','text':'CMS-0057-F applies to specified payer classes. Operational process provisions generally begin in 2026 and API implementation dates generally begin in 2027, with payer-specific dates. The Prior Authorization API is intended to expose documentation requirements and request/response status for medical items and services; drug prior authorizations are generally excluded. Check exact payer applicability and service requirements.'},
{'id':'cms-pa-faq','publisher':'CMS','title':'Prior Authorization API FAQ','url':'https://www.cms.gov/initiatives/burden-reduction/overview/interoperability/frequently-asked-questions/prior-authorization-api','version':'CMS-0057-F FAQ','published':'2026-09-21','text':'Under CMS-0057-F, an impacted payer response via its Prior Authorization API must approve and specify when the authorization ends, deny with a specific reason, or request additional information. Check payer applicability and current requirements.'},
{'id':'hl7-pas','publisher':'HL7 Da Vinci','title':'Prior Authorization Support FHIR Implementation Guide','url':'https://hl7.org/fhir/us/davinci-pas/','version':'2.2.1','published':'2026-03-27','text':'The Da Vinci PAS implementation guide is based on FHIR R4 and specifies prior authorization request and response exchange. Supporting information needed to process a request is included in the request bundle. A local export is not a conformant or payer-connected submission unless validated against the guide and the trading partner endpoint.'},
{'id':'hl7-dtr','publisher':'HL7 Da Vinci','title':'Documentation Templates and Rules FHIR Implementation Guide','url':'https://hl7.org/fhir/us/davinci-dtr/','version':'2.2.0','published':'2026-03-27','text':'The DTR guide supports retrieval of payer documentation requirements in computable form and associated FHIR questionnaires. Guidance found in an indexed reference should be treated as an aid for human review, not a payer coverage determination.'},
{'id':'hl7-crd','publisher':'HL7 Da Vinci','title':'Coverage Requirements Discovery FHIR Implementation Guide','url':'https://hl7.org/fhir/us/davinci-crd/','version':'2.2.1','published':'2026-03-27','text':'Coverage Requirements Discovery supports identifying coverage and documentation requirements during clinical workflow. Use configured payer endpoints and profiles; do not infer that a service requires authorization from a general reference passage.'},
{'id':'ahrq-coordination','publisher':'AHRQ','title':'Care Coordination Atlas: Care Coordination','url':'https://www.ahrq.gov/ncepcr/care/coordination/atlas/chapter2.html','version':'AHRQ Atlas','published':'2014-06','text':'Care coordination is the deliberate organization of patient care activities across participants, including patients, to support appropriate service delivery. Clear handoffs transfer relevant information and accountability across people and settings.'},
{'id':'hhs-risk-analysis','publisher':'HHS OCR','title':'HIPAA Security Rule Risk Analysis Guidance','url':'https://www.hhs.gov/hipaa/for-professionals/security/guidance/guidance-risk-analysis/index.html','version':'OCR guidance','published':'2026-08-12','text':'Security Rule risk analysis is specific to an organization environment and is an ongoing process. A product feature set alone does not establish compliance. Evaluate systems, data flows, threats, access, safeguards, and operational controls for the deploying organization.'}]
POLICIES.extend([
{'id':'p-0','publisher':'CMS','title':'Prior Authorization API Overview','url':'https://www.cms.gov/newsroom/fact-sheets/cms-interoperability-prior-authorization-final-rule-cms-0057-f','version':'CMS-0057-F','published':'2024-01-17','text':'CMS-0057-F describes FHIR-based prior authorization APIs for specified payer classes and medical items/services. Confirm which payer program and service rules apply before preparing a request.'},
{'id':'p-1','publisher':'HL7 Da Vinci','title':'Documentation Readiness Review','url':'https://hl7.org/fhir/us/davinci-dtr/','version':'DTR 2.2.0','published':'2026-03-27','text':'A documentation readiness check should list required records and missing items explicitly. A checklist does not determine medical necessity or guarantee coverage; verify the current payer requirements.'},
{'id':'p-2','publisher':'HHS OCR','title':'Privacy and Security Risk Analysis','url':'https://www.hhs.gov/hipaa/for-professionals/security/guidance/guidance-risk-analysis/index.html','version':'OCR guidance','published':'2026 review','text':'Minimize sensitive information and evaluate access, storage, transmission, risks, safeguards, and operational processes within the deploying organization. Local identifier masking does not establish de-identification or regulatory compliance.'},
{'id':'p-3','publisher':'HL7 Da Vinci','title':'FHIR Prior Authorization Exchange','url':'https://hl7.org/fhir/us/davinci-pas/','version':'PAS 2.2.1','published':'2026-03-27','text':'Da Vinci PAS defines prior authorization request and response exchange using FHIR R4. A generic FHIR Bundle export must be validated against the guide and connected trading partner before it is considered conformant.'}])
def seed_policies():
 kb.upsert(ids=[x['id'] for x in POLICIES],documents=[x['text'] for x in POLICIES],metadatas=[{k:v for k,v in x.items() if k not in {'text','published'}}|{'published':x['published']} for x in POLICIES])
def db_connect():
 c=sqlite3.connect(OPS_DB,timeout=30); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def now(): return datetime.now(timezone.utc).isoformat()
def log_event(c,event,case_id=None,actor='Analyst',run_id=None,details=None):
 c.execute('INSERT INTO audit_events(run_id,case_id,event,actor,created_at,details_json) VALUES(?,?,?,?,?,?)',(run_id,case_id,event,actor,now(),json.dumps(details or {})))
def initialize_ops_db():
 with db_connect() as c:
  tables={r['name'] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'audit_events' in tables and 'actor' not in {r['name'] for r in c.execute('PRAGMA table_info(audit_events)')}: c.execute('ALTER TABLE audit_events RENAME TO audit_events_legacy')
  c.executescript('''
  CREATE TABLE IF NOT EXISTS app_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,patient_ref TEXT NOT NULL,service TEXT NOT NULL,service_code TEXT NOT NULL DEFAULT '',urgency TEXT NOT NULL,status TEXT NOT NULL,diagnosis TEXT NOT NULL DEFAULT '',payer TEXT NOT NULL,assignee TEXT NOT NULL DEFAULT '',due_at TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,record_origin TEXT NOT NULL DEFAULT 'workspace',version INTEGER NOT NULL DEFAULT 1);
  CREATE TABLE IF NOT EXISTS case_documents(id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(id),name TEXT NOT NULL,category TEXT NOT NULL,status TEXT NOT NULL,sha256 TEXT NOT NULL DEFAULT '',source TEXT NOT NULL DEFAULT 'Manual entry',created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS case_notes(id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(id),body TEXT NOT NULL,author TEXT NOT NULL,created_at TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS case_tasks(id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(id),title TEXT NOT NULL,owner TEXT NOT NULL DEFAULT '',status TEXT NOT NULL,due_at TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS case_submissions(id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(id),channel TEXT NOT NULL,reference TEXT NOT NULL DEFAULT '',submitted_at TEXT NOT NULL,entered_by TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS payer_responses(id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(id),decision TEXT NOT NULL,reason TEXT NOT NULL DEFAULT '',reference TEXT NOT NULL DEFAULT '',received_at TEXT NOT NULL,entered_by TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS workflow_runs(run_id TEXT PRIMARY KEY,case_id TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,result_json TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS audit_events(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT,case_id TEXT,event TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL,details_json TEXT NOT NULL);
  CREATE INDEX IF NOT EXISTS cases_status_idx ON cases(status,urgency,due_at);
  CREATE INDEX IF NOT EXISTS tasks_case_idx ON case_tasks(case_id,status,due_at);
  CREATE INDEX IF NOT EXISTS audit_date_idx ON audit_events(created_at);
  ''')
  if 'audit_events_legacy' in {r['name'] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
   for r in c.execute('SELECT * FROM audit_events_legacy').fetchall():
    details=json.loads(r['details_json'] or '{}'); case_id=details.get('case_id')
    c.execute('INSERT INTO audit_events(id,run_id,case_id,event,actor,created_at,details_json) VALUES(?,?,?,?,?,?,?)',(r['id'],r['run_id'],case_id,r['event'],'System',r['created_at'],r['details_json'] or '{}'))
   c.execute('DROP TABLE audit_events_legacy')
  c.execute("INSERT OR REPLACE INTO app_meta(key,value) VALUES('schema_version','3')")
  if c.execute('SELECT COUNT(*) FROM cases').fetchone()[0]==0:
   seeds=[('PA-731','Patient 104','MRI Lumbar Spine','MRI lumbar','Routine','Needs documentation','Low back pain','Northstar Health','visit note|6 weeks conservative therapy','prior imaging report'),('PA-732','Patient 209','Physical Therapy · 12 visits','PT','Routine','Ready for review','Knee pain','Evergreen Plan','visit note|imaging report|home exercise trial',''),('PA-733','Patient 318','Specialist referral','Referral','Urgent','Human review','Unspecified symptom','Cedar Mutual','referral note','specific diagnosis|clinical notes')]
   for case in seeds:
    stamp=now(); c.execute('INSERT INTO cases(id,patient_ref,service,service_code,urgency,status,diagnosis,payer,created_at,updated_at,record_origin) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(*case[:8],stamp,stamp,'workspace_seed'))
    for doc in filter(None,case[8].split('|')): c.execute('INSERT INTO case_documents VALUES(?,?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),case[0],doc,doc.lower().replace(' ','_'),'received','','Imported workspace record',stamp,stamp))
    for doc in filter(None,case[9].split('|')): c.execute('INSERT INTO case_documents VALUES(?,?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),case[0],doc,doc.lower().replace(' ','_'),'missing','','Imported workspace record',stamp,stamp))
    log_event(c,'case_imported',case[0],'System',details={'origin':'initial workspace records'})
  c.execute('CREATE TRIGGER IF NOT EXISTS audit_append_only_update BEFORE UPDATE ON audit_events BEGIN SELECT RAISE(ABORT,"audit events are append only"); END')
  c.execute('CREATE TRIGGER IF NOT EXISTS audit_append_only_delete BEFORE DELETE ON audit_events BEGIN SELECT RAISE(ABORT,"audit events are append only"); END')
 seed_policies()
initialize_ops_db()
class Flow(TypedDict,total=False): service_category:str; missing_categories:list[str]; requirements_state:str; policy:list[dict]; checklist_result:dict; packet:dict; status:str; steps:list[str]
class CaseCreate(BaseModel):
 patient_ref:str=Field(min_length=2,max_length=100); service:str=Field(min_length=3,max_length=240); service_code:str=''; urgency:str='Routine'; diagnosis:str=''; payer:str=Field(min_length=2,max_length=160); assignee:str=''; due_at:Optional[datetime]=None; documents:list[str]=[]; missing:list[str]=[]
class CaseUpdate(BaseModel): patient_ref:Optional[str]=None; service:Optional[str]=None; service_code:Optional[str]=None; urgency:Optional[str]=None; status:Optional[str]=None; diagnosis:Optional[str]=None; payer:Optional[str]=None; assignee:Optional[str]=None; due_at:Optional[datetime]=None
class DocumentCreate(BaseModel): name:str=Field(min_length=2,max_length=240); category:str=Field(min_length=2,max_length=100); status:str='received'; sha256:str=''; source:str='Manual entry'
class DocumentUpdate(BaseModel): name:Optional[str]=None; category:Optional[str]=None; status:Optional[str]=None; sha256:Optional[str]=None
class NoteCreate(BaseModel): body:str=Field(min_length=1,max_length=10000)
class TaskCreate(BaseModel): title:str=Field(min_length=2,max_length=300); owner:str=''; due_at:Optional[datetime]=None
class TaskUpdate(BaseModel): status:str; owner:Optional[str]=None; due_at:Optional[datetime]=None
class ResponseCreate(BaseModel): decision:str; reason:str=''; reference:str=''; received_at:Optional[datetime]=None
class SubmissionCreate(BaseModel): channel:str=Field(min_length=2,max_length=120); reference:str=''; submitted_at:Optional[datetime]=None
class WorkflowRequest(BaseModel): case_id:str
class ReviewRequest(BaseModel): decision:str='review_recorded'; note:str=''
app=FastAPI(title='CarePath Authorization Operations',version='2.0.0')
origins=[x.strip() for x in os.getenv('CAREPATH_CORS_ORIGINS','http://localhost:5176,http://127.0.0.1:5176').split(',') if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=['GET','POST','PATCH','OPTIONS'],allow_headers=['Authorization','Content-Type','X-Actor'])
@app.middleware('http')
async def protect_api(request:Request,call_next):
 if ADMIN_TOKEN and request.url.path.startswith('/api/') and request.url.path!='/api/health':
  if request.headers.get('Authorization')!=f'Bearer {ADMIN_TOKEN}': return __import__('starlette.responses').responses.JSONResponse({'detail':'Authentication required'},status_code=401)
 return await call_next(request)
def validate_case_id(case_id):
 with db_connect() as c:
  row=c.execute('SELECT * FROM cases WHERE id=?',(case_id,)).fetchone()
 if not row: raise HTTPException(404,'Case not found')
 return dict(row)
def case_detail(c,case_id):
 r=c.execute('SELECT * FROM cases WHERE id=?',(case_id,)).fetchone()
 if not r: raise HTTPException(404,'Case not found')
 d=dict(r)
 d['documents']=[dict(x) for x in c.execute('SELECT * FROM case_documents WHERE case_id=? ORDER BY created_at',(case_id,))]
 d['notes']=[dict(x) for x in c.execute('SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at DESC',(case_id,))]
 d['tasks']=[dict(x) for x in c.execute('SELECT * FROM case_tasks WHERE case_id=? ORDER BY CASE status WHEN "open" THEN 0 WHEN "in_progress" THEN 1 ELSE 2 END,due_at',(case_id,))]
 d['responses']=[dict(x) for x in c.execute('SELECT * FROM payer_responses WHERE case_id=? ORDER BY received_at DESC,id DESC',(case_id,))]
 d['submissions']=[dict(x) for x in c.execute('SELECT * FROM case_submissions WHERE case_id=? ORDER BY submitted_at DESC,id DESC',(case_id,))]
 d['timeline']=[{'id':x['id'],'event':x['event'],'actor':x['actor'],'created_at':x['created_at'],'details':json.loads(x['details_json'])} for x in c.execute('SELECT * FROM audit_events WHERE case_id=? ORDER BY created_at DESC,id DESC',(case_id,))]
 d['missing']=[x['name'] for x in d['documents'] if x['status'] in {'missing','requested'}]
 return d
def scrub(s):
 s=re.sub(r'\b[\w.+-]+@[\w.-]+\.\w+\b','[EMAIL]',s)
 s=re.sub(r'\b\d{3}-\d{2}-\d{4}\b','[ID]',s)
 s=re.sub(r'\b(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b','[PHONE]',s)
 return s
def intake(s): return {'steps':['request type and checklist codes validated']}
def policy_retrieve(s):
 r=kb.query(query_texts=[s['service_category']],n_results=min(3,kb.count())); docs=r['documents'][0] if r.get('documents') else []; meta=r['metadatas'][0] if r.get('metadatas') else []
 return {'policy':[{'text':d,**m} for d,m in zip(docs,meta)],'steps':s['steps']+['Chroma policy reference retrieval']}
def checklist(s):
 miss=list(dict.fromkeys(s.get('missing_categories',[])))
 state='incomplete' if miss else 'unknown'
 return {'checklist_result':{'missing':miss,'requirements_state':state,'ready_for_human_review':False},'steps':s['steps']+['deterministic document checklist; no payer-specific requirements are configured']}
def prepare(s):
 return {'packet':{'service_category':s['service_category'],'missing_categories':s['checklist_result']['missing'],'document_readiness':s['checklist_result']['requirements_state'],'requirements_note':'Payer, plan, service, and effective-date requirements are not configured; absence of recorded missing items does not mean the request is complete.','policy_references':[{'id':x.get('id'),'publisher':x.get('publisher'),'title':x.get('title'),'url':x.get('url'),'version':x.get('version')} for x in s['policy']]},'status':'awaiting_human_review','steps':s['steps']+['human review gate']}
def build_graph(checkpointer):
 graph=StateGraph(Flow)
 for n,f in [('intake',intake),('policy',policy_retrieve),('checklist',checklist),('prepare',prepare)]: graph.add_node(n,f)
 graph.add_edge(START,'intake');graph.add_edge('intake','policy');graph.add_edge('policy','checklist');graph.add_edge('checklist','prepare');graph.add_edge('prepare',END)
 return graph.compile(checkpointer=checkpointer)
checkpoint_conn=sqlite3.connect(str(RUNS_DB),check_same_thread=False);checkpointer=SqliteSaver(checkpoint_conn);checkpointer.setup();graph=build_graph(checkpointer)
@app.get('/api/health')
def health():
 with db_connect() as c: count=c.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
 return {'status':'ok','runtime':'LangGraph deterministic workflow','vector_db':'ChromaDB','policy_references':kb.count(),'database':'SQLite','access_controlled':bool(ADMIN_TOKEN),'case_count':count,'ehr_connected':False,'payer_connected':False,'environment':ENV}
@app.get('/api/cases')
def cases(q:str='',status:str='',urgency:str='',payer:str='',limit:int=200,offset:int=0):
 if not 1<=limit<=500 or offset<0: raise HTTPException(422,'Invalid pagination')
 where=[];args=[]
 if q.strip(): where.append('(c.id LIKE ? OR c.patient_ref LIKE ? OR c.service LIKE ? OR c.diagnosis LIKE ? OR c.payer LIKE ?)');args.extend([f'%{q.strip()}%']*5)
 if status:where.append('c.status=?');args.append(status)
 if urgency:where.append('c.urgency=?');args.append(urgency)
 if payer:where.append('c.payer=?');args.append(payer)
 clause=' WHERE '+' AND '.join(where) if where else ''
 with db_connect() as c:
  total=c.execute('SELECT COUNT(*) FROM cases c'+clause,args).fetchone()[0]
  rows=[dict(r) for r in c.execute('SELECT c.*, (SELECT COUNT(*) FROM case_documents d WHERE d.case_id=c.id AND d.status IN ("missing","requested")) missing_count, (SELECT COUNT(*) FROM case_tasks t WHERE t.case_id=c.id AND t.status!="done") open_tasks FROM cases c'+clause+' ORDER BY CASE urgency WHEN "Urgent" THEN 0 ELSE 1 END,CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,due_at,created_at DESC LIMIT ? OFFSET ?',(*args,limit,offset))]
 return {'cases':rows,'total':total,'limit':limit,'offset':offset}
@app.get('/api/cases/{case_id}')
def get_case(case_id:str):
 with db_connect() as c:return case_detail(c,case_id)
@app.post('/api/cases',status_code=201)
def create_case(body:CaseCreate,x_actor:str=Header(default='Analyst')):
 if body.urgency not in {'Routine','Urgent'}: raise HTTPException(422,'Urgency must be Routine or Urgent')
 if body.due_at and body.due_at.tzinfo is None: raise HTTPException(422,'Due date must include a timezone')
 ident='PA-'+uuid.uuid4().hex[:8].upper();stamp=now();due=body.due_at.isoformat() if body.due_at else None
 with db_connect() as c:
  c.execute('INSERT INTO cases(id,patient_ref,service,service_code,urgency,status,diagnosis,payer,assignee,due_at,created_at,updated_at,record_origin) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(ident,scrub(body.patient_ref),scrub(body.service),body.service_code,body.urgency,'Needs documentation',scrub(body.diagnosis),scrub(body.payer),scrub(body.assignee),due,stamp,stamp,'workspace'))
  for name,status in [(x,'received') for x in body.documents]+[(x,'missing') for x in body.missing]:
   c.execute('INSERT INTO case_documents VALUES(?,?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),ident,scrub(name),re.sub(r'\W+','_',name.lower()).strip('_'),status,'','Manual entry',stamp,stamp))
  log_event(c,'case_created',ident,x_actor,details={'urgency':body.urgency,'document_count':len(body.documents)+len(body.missing)})
  return case_detail(c,ident)
@app.patch('/api/cases/{case_id}')
def update_case(case_id:str,body:CaseUpdate,x_actor:str=Header(default='Analyst')):
 values=body.model_dump(exclude_unset=True)
 if any(key!='due_at' and value is None for key,value in values.items()):raise HTTPException(422,'Only due_at may be cleared')
 if not values: raise HTTPException(422,'Provide at least one field')
 if 'urgency' in values and values['urgency'] not in {'Routine','Urgent'}: raise HTTPException(422,'Invalid urgency')
 allowed={'Needs documentation','Ready for review','Human review','Submitted','Awaiting payer','More information requested','Approved','Denied','Closed'}
 if 'status' in values and values['status'] not in allowed: raise HTTPException(422,'Invalid status')
 for key in ('patient_ref','service','diagnosis','payer','assignee'):
  if key in values: values[key]=scrub(values[key])
 if 'due_at' in values:
  if values['due_at'] is not None and values['due_at'].tzinfo is None: raise HTTPException(422,'Due date must include a timezone')
  values['due_at']=values['due_at'].isoformat() if values['due_at'] else None
 with db_connect() as c:
  old=c.execute('SELECT version,status FROM cases WHERE id=?',(case_id,)).fetchone()
  if not old: raise HTTPException(404,'Case not found')
  if 'status' in values:
   evidence_states={'Submitted','Awaiting payer','More information requested','Approved','Denied','Closed'}
   if values['status'] in evidence_states and values['status']!=old['status']:
    raise HTTPException(409,'Submission and payer-response states must be recorded with source evidence through their workflow endpoint')
   if old['status'] in evidence_states and values['status']!=old['status']:
    raise HTTPException(409,'Evidence-backed case state cannot be changed directly; preserve the response history')
  values.update(updated_at=now(),version=old['version']+1);sql=', '.join(f'{k}=?' for k in values);c.execute(f'UPDATE cases SET {sql} WHERE id=?',(*values.values(),case_id));log_event(c,'case_updated',case_id,x_actor,details={'fields':list(body.model_dump(exclude_none=True))});return case_detail(c,case_id)
@app.post('/api/cases/{case_id}/documents',status_code=201)
def add_document(case_id:str,body:DocumentCreate,x_actor:str=Header(default='Analyst')):
 if body.status not in {'received','missing','requested','verified','waived'}: raise HTTPException(422,'Invalid document status')
 if body.sha256 and not re.fullmatch(r'[a-fA-F0-9]{64}',body.sha256): raise HTTPException(422,'SHA-256 must contain 64 hexadecimal characters')
 with db_connect() as c:
  if not c.execute('SELECT 1 FROM cases WHERE id=?',(case_id,)).fetchone():raise HTTPException(404,'Case not found')
  ident=str(uuid.uuid4());stamp=now();c.execute('INSERT INTO case_documents VALUES(?,?,?,?,?,?,?,?,?)',(ident,case_id,scrub(body.name),body.category,body.status,body.sha256.lower(),body.source,stamp,stamp));log_event(c,'document_registered',case_id,x_actor,details={'document_id':ident,'status':body.status});return dict(c.execute('SELECT * FROM case_documents WHERE id=?',(ident,)).fetchone())
@app.patch('/api/documents/{document_id}')
def update_document(document_id:str,body:DocumentUpdate,x_actor:str=Header(default='Analyst')):
 values=body.model_dump(exclude_unset=True)
 if any(value is None for value in values.values()):raise HTTPException(422,'Document fields cannot be null')
 if not values:raise HTTPException(422,'Provide at least one field')
 if 'status' in values and values['status'] not in {'received','missing','requested','verified','waived'}:raise HTTPException(422,'Invalid document status')
 if 'sha256' in values and values['sha256'] and not re.fullmatch(r'[a-fA-F0-9]{64}',values['sha256']):raise HTTPException(422,'SHA-256 must contain 64 hexadecimal characters')
 with db_connect() as c:
  row=c.execute('SELECT case_id FROM case_documents WHERE id=?',(document_id,)).fetchone()
  if not row:raise HTTPException(404,'Document not found')
  values['updated_at']=now();sql=', '.join(f'{k}=?' for k in values);c.execute(f'UPDATE case_documents SET {sql} WHERE id=?',(*values.values(),document_id));log_event(c,'document_updated',row['case_id'],x_actor,details={'document_id':document_id,'changes':{k:v for k,v in values.items() if k!='updated_at'}});return dict(c.execute('SELECT * FROM case_documents WHERE id=?',(document_id,)).fetchone())
@app.post('/api/cases/{case_id}/notes',status_code=201)
def add_note(case_id:str,body:NoteCreate,x_actor:str=Header(default='Analyst')):
 with db_connect() as c:
  if not c.execute('SELECT 1 FROM cases WHERE id=?',(case_id,)).fetchone():raise HTTPException(404,'Case not found')
  ident=str(uuid.uuid4());stamp=now();c.execute('INSERT INTO case_notes VALUES(?,?,?,?,?)',(ident,case_id,scrub(body.body),x_actor,stamp));log_event(c,'note_added',case_id,x_actor,details={'note_id':ident});return dict(c.execute('SELECT * FROM case_notes WHERE id=?',(ident,)).fetchone())
@app.post('/api/cases/{case_id}/tasks',status_code=201)
def add_task(case_id:str,body:TaskCreate,x_actor:str=Header(default='Analyst')):
 if body.due_at and body.due_at.tzinfo is None:raise HTTPException(422,'Due date must include a timezone')
 with db_connect() as c:
  if not c.execute('SELECT 1 FROM cases WHERE id=?',(case_id,)).fetchone():raise HTTPException(404,'Case not found')
  ident=str(uuid.uuid4());stamp=now();due=body.due_at.isoformat() if body.due_at else None;c.execute('INSERT INTO case_tasks VALUES(?,?,?,?,?,?,?,?)',(ident,case_id,scrub(body.title),scrub(body.owner),'open',due,stamp,stamp));log_event(c,'task_created',case_id,x_actor,details={'task_id':ident});return dict(c.execute('SELECT * FROM case_tasks WHERE id=?',(ident,)).fetchone())
@app.patch('/api/tasks/{task_id}')
def update_task(task_id:str,body:TaskUpdate,x_actor:str=Header(default='Analyst')):
 if body.status not in {'open','in_progress','done'}:raise HTTPException(422,'Invalid task status')
 vals=body.model_dump(exclude_unset=True)
 if any(key!='due_at' and value is None for key,value in vals.items()):raise HTTPException(422,'Only due_at may be cleared')
 if 'owner' in vals: vals['owner']=scrub(vals['owner'])
 if 'due_at' in vals:
  if vals['due_at'] is not None and vals['due_at'].tzinfo is None:raise HTTPException(422,'Due date must include a timezone')
  vals['due_at']=vals['due_at'].isoformat() if vals['due_at'] else None
 with db_connect() as c:
  row=c.execute('SELECT case_id FROM case_tasks WHERE id=?',(task_id,)).fetchone()
  if not row:raise HTTPException(404,'Task not found')
  vals['updated_at']=now();sql=', '.join(f'{k}=?' for k in vals);c.execute(f'UPDATE case_tasks SET {sql} WHERE id=?',(*vals.values(),task_id));log_event(c,'task_updated',row['case_id'],x_actor,details={'task_id':task_id,'status':body.status});return dict(c.execute('SELECT * FROM case_tasks WHERE id=?',(task_id,)).fetchone())
@app.post('/api/cases/{case_id}/submissions',status_code=201)
def add_submission(case_id:str,body:SubmissionCreate,x_actor:str=Header(default='Analyst')):
 submitted_at=body.submitted_at or datetime.now(timezone.utc)
 if submitted_at.tzinfo is None:raise HTTPException(422,'Submission timestamp must include a timezone')
 stamp=submitted_at.astimezone(timezone.utc).isoformat()
 with db_connect() as c:
  c.execute('BEGIN IMMEDIATE')
  if not c.execute('SELECT 1 FROM cases WHERE id=?',(case_id,)).fetchone():raise HTTPException(404,'Case not found')
  ident=str(uuid.uuid4());c.execute('INSERT INTO case_submissions VALUES(?,?,?,?,?,?)',(ident,case_id,scrub(body.channel),scrub(body.reference),stamp,x_actor))
  c.execute("UPDATE cases SET status='Submitted',updated_at=?,version=version+1 WHERE id=?",(now(),case_id))
  log_event(c,'submission_recorded',case_id,x_actor,details={'submission_id':ident,'channel':scrub(body.channel),'reference':scrub(body.reference),'submitted_at':stamp})
  return dict(c.execute('SELECT * FROM case_submissions WHERE id=?',(ident,)).fetchone())
@app.post('/api/cases/{case_id}/responses',status_code=201)
def add_response(case_id:str,body:ResponseCreate,x_actor:str=Header(default='Analyst')):
 if body.decision not in {'approved','denied','more_information','pending','cancelled'}:raise HTTPException(422,'Invalid payer response')
 if body.decision=='denied' and not body.reason.strip():raise HTTPException(422,'Record the payer denial reason')
 received_at=body.received_at or datetime.now(timezone.utc)
 if received_at.tzinfo is None:raise HTTPException(422,'Response timestamp must include a timezone')
 stamp=received_at.astimezone(timezone.utc).isoformat()
 status={'approved':'Approved','denied':'Denied','more_information':'More information requested','pending':'Awaiting payer','cancelled':'Closed'}[body.decision]
 with db_connect() as c:
  c.execute('BEGIN IMMEDIATE')
  if not c.execute('SELECT 1 FROM cases WHERE id=?',(case_id,)).fetchone():raise HTTPException(404,'Case not found')
  latest=c.execute('SELECT received_at FROM payer_responses WHERE case_id=? ORDER BY received_at DESC,id DESC LIMIT 1',(case_id,)).fetchone()
  ident=str(uuid.uuid4());c.execute('INSERT INTO payer_responses VALUES(?,?,?,?,?,?,?)',(ident,case_id,body.decision,scrub(body.reason),scrub(body.reference),stamp,x_actor))
  if not latest or stamp>=latest['received_at']:
   c.execute('UPDATE cases SET status=?,updated_at=?,version=version+1 WHERE id=?',(status,now(),case_id))
  log_event(c,'payer_response_recorded',case_id,x_actor,details={'response_id':ident,'decision':body.decision,'received_at':stamp,'late_event_preserved':bool(latest and stamp<latest['received_at'])})
  return dict(c.execute('SELECT * FROM payer_responses WHERE id=?',(ident,)).fetchone())
@app.get('/api/metrics')
def metrics():
 with db_connect() as c:
  status=[dict(r) for r in c.execute('SELECT status name,COUNT(*) value FROM cases GROUP BY status ORDER BY value DESC')]
  urgency=[dict(r) for r in c.execute('SELECT urgency name,COUNT(*) value FROM cases GROUP BY urgency')]
  payers=[dict(r) for r in c.execute('SELECT payer name,COUNT(*) value FROM cases GROUP BY payer ORDER BY value DESC LIMIT 8')]
  trend=[dict(r) for r in c.execute("SELECT substr(created_at,1,10) day,COUNT(*) cases FROM cases WHERE created_at>=datetime('now','-6 days') AND record_origin='workspace' GROUP BY day ORDER BY day")]
  total=c.execute("SELECT COUNT(*) FROM cases WHERE status NOT IN ('Approved','Denied','Closed')").fetchone()[0];urgent=c.execute("SELECT COUNT(*) FROM cases WHERE urgency='Urgent' AND status NOT IN ('Approved','Denied','Closed')").fetchone()[0]
  missing=c.execute("SELECT COUNT(*) FROM case_documents d JOIN cases c ON c.id=d.case_id WHERE d.status IN ('missing','requested') AND c.status NOT IN ('Approved','Denied','Closed')").fetchone()[0]
  due=c.execute("SELECT COUNT(*) FROM cases WHERE due_at IS NOT NULL AND datetime(due_at)<datetime('now') AND status NOT IN ('Approved','Denied','Closed')").fetchone()[0]
  tasks=c.execute("SELECT COUNT(*) FROM case_tasks WHERE status!='done'").fetchone()[0]
  submitted=[dict(r) for r in c.execute("SELECT case_id,MIN(submitted_at) submitted_at FROM case_submissions GROUP BY case_id")]
  first_response=[];final_decision=[]
  for item in submitted:
   first=c.execute("SELECT received_at FROM payer_responses WHERE case_id=? AND received_at>=? ORDER BY received_at,id LIMIT 1",(item['case_id'],item['submitted_at'])).fetchone()
   final=c.execute("SELECT received_at FROM payer_responses WHERE case_id=? AND decision IN ('approved','denied') AND received_at>=? ORDER BY received_at DESC,id DESC LIMIT 1",(item['case_id'],item['submitted_at'])).fetchone()
   if first:first_response.append((datetime.fromisoformat(first['received_at'])-datetime.fromisoformat(item['submitted_at'])).total_seconds()/3600)
   if final:final_decision.append((datetime.fromisoformat(final['received_at'])-datetime.fromisoformat(item['submitted_at'])).total_seconds()/3600)
 response_median=round(median(first_response),1) if first_response else None
 decision_median=round(median(final_decision),1) if final_decision else None
 return {'queue':total,'urgent':urgent,'missing_docs':missing,'overdue':due,'open_tasks':tasks,'median_hours':decision_median,'median_first_response_hours':response_median,'response_observations':len(first_response),'decision_observations':len(final_decision),'weekly':trend,'states':status,'urgency':urgency,'payers':payers,'measurement_basis':'persisted workspace submission-to-first-response and submission-to-final-decision; one observation per case with timestamped events','updated_at':now()}
@app.get('/api/policies')
def policies(q:str='',limit:int=10):
 if not 1<=limit<=50:raise HTTPException(422,'Invalid limit')
 if q.strip():
  r=kb.query(query_texts=[q],n_results=min(limit,kb.count())); docs=r['documents'][0] if r.get('documents') else [];metas=r['metadatas'][0] if r.get('metadatas') else [];res=[{'text':d,**m} for d,m in zip(docs,metas)]
 else:res=[{'text':x['text'],**{k:v for k,v in x.items() if k!='text'}} for x in POLICIES]
 return {'results':res,'count':len(res)}
@app.post('/api/policies/refresh')
def refresh_policies(x_actor:str=Header(default='Analyst')):
 seed_policies()
 with db_connect() as c:log_event(c,'policy_index_refreshed',actor=x_actor,details={'reference_count':len(POLICIES)})
 return {'indexed':kb.count(),'curated_references':len(POLICIES)}
@app.post('/api/workflow')
def workflow(body:WorkflowRequest,x_actor:str=Header(default='Analyst')):
 case=validate_case_id(body.case_id)
 with db_connect() as c: missing=[r['category'] for r in c.execute("SELECT category FROM case_documents WHERE case_id=? AND status IN ('missing','requested')",(body.case_id,))]
 run_id=str(uuid.uuid4())
 # Checkpoints contain only a generic service category and document category codes, never the case, patient reference, diagnosis, notes, or raw document labels.
 # Keep patient-linked labels and free-form values out of persistent LangGraph state.
 safe_categories={'clinical_note','imaging','lab_result','therapy_record','referral','coverage','other'}
 category_map={'visit_note':'clinical_note','clinical_notes':'clinical_note','prior_imaging':'imaging','prior_imaging_report':'imaging','imaging_report':'imaging','imaging':'imaging','lab_report':'lab_result','therapy_note':'therapy_record'}
 safe_missing=list(dict.fromkeys(category_map.get(re.sub(r'\W+','_',x.lower()).strip('_'),'other') for x in missing))
 code=(case.get('service_code') or '').strip().upper().split()[0] if (case.get('service_code') or '').strip() else ''
 safe_service={'MRI':'imaging authorization','CT':'imaging authorization','XRAY':'imaging authorization','PET':'imaging authorization','PT':'therapy authorization','OT':'therapy authorization','DME':'medical equipment authorization','LAB':'laboratory authorization','REFERRAL':'specialist referral authorization','SURGERY':'surgical service authorization'}
 state=graph.invoke({'service_category':safe_service.get(code,'medical service authorization'),'missing_categories':[x for x in safe_missing if x in safe_categories]},config={'configurable':{'thread_id':run_id}})
 with db_connect() as c:
  doc_rows=[dict(r) for r in c.execute('SELECT id,category,status,sha256,updated_at FROM case_documents WHERE case_id=? ORDER BY id',(body.case_id,))]
  current_case=c.execute('SELECT version FROM cases WHERE id=?',(body.case_id,)).fetchone()
 snapshot={'case_version':current_case['version'],'documents':doc_rows}
 snapshot_hash=hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 payload={'run_id':run_id,'case_id':body.case_id,'case_version':current_case['version'],'input_snapshot_hash':snapshot_hash,**state};stamp=now()
 with db_connect() as c:
  c.execute('INSERT INTO workflow_runs VALUES(?,?,?,?,?)',(run_id,body.case_id,payload['status'],stamp,json.dumps(payload)));log_event(c,'workflow_completed',body.case_id,x_actor,run_id,{'missing_count':len(missing),'step_count':len(payload.get('steps',[]))})
 return payload
@app.get('/api/runs')
def runs(limit:int=100):
 if not 1<=limit<=500:raise HTTPException(422,'Invalid limit')
 with db_connect() as c:return {'runs':[dict(r) for r in c.execute('SELECT run_id,case_id,status,created_at FROM workflow_runs ORDER BY created_at DESC LIMIT ?',(limit,))]}
def get_run(run_id):
 with db_connect() as c:r=c.execute('SELECT result_json FROM workflow_runs WHERE run_id=?',(run_id,)).fetchone()
 if not r:raise HTTPException(404,'Workflow run not found')
 return json.loads(r['result_json'])
@app.get('/api/runs/{run_id}')
def run_detail(run_id:str):return get_run(run_id)
@app.post('/api/review/{run_id}')
def review(run_id:str,body:ReviewRequest=ReviewRequest(),x_actor:str=Header(default='Analyst')):
 if body.decision not in {'review_recorded','needs_follow_up'}:raise HTTPException(422,'Invalid review outcome')
 with db_connect() as c:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute('SELECT status,result_json FROM workflow_runs WHERE run_id=?',(run_id,)).fetchone()
  if not row:raise HTTPException(404,'Workflow run not found')
  p=json.loads(row['result_json'])
  if row['status']!='awaiting_human_review' or p.get('status')!='awaiting_human_review':raise HTTPException(409,'Workflow run is not awaiting human review')
  current_case=c.execute('SELECT version FROM cases WHERE id=?',(p['case_id'],)).fetchone()
  if not current_case:raise HTTPException(409,'Case no longer exists; this review is stale')
  doc_rows=[dict(r) for r in c.execute('SELECT id,category,status,sha256,updated_at FROM case_documents WHERE case_id=? ORDER BY id',(p['case_id'],))]
  snapshot={'case_version':current_case['version'],'documents':doc_rows}
  current_hash=hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(',',':')).encode()).hexdigest()
  if p.get('input_snapshot_hash')!=current_hash:raise HTTPException(409,'Case or document records changed after this checklist run. Prepare a new review packet.')
  p['status']=body.decision
  changed=c.execute("UPDATE workflow_runs SET status=?,result_json=? WHERE run_id=? AND status='awaiting_human_review'",(p['status'],json.dumps(p),run_id)).rowcount
  if changed!=1:raise HTTPException(409,'Workflow review was already recorded')
  log_event(c,'human_review_recorded',p['case_id'],x_actor,run_id,{'decision':body.decision,'note':scrub(body.note),'external_submission':False})
 return {'run_id':run_id,'case_id':p['case_id'],'status':p['status'],'note':'Human review state recorded. No clinical decision or payer submission was made.'}
@app.get('/api/audit')
def audit(limit:int=200,q:str=''):
 if not 1<=limit<=1000:raise HTTPException(422,'Invalid limit')
 with db_connect() as c:
  rows=c.execute('SELECT * FROM audit_events WHERE case_id LIKE ? OR event LIKE ? OR actor LIKE ? ORDER BY created_at DESC,id DESC LIMIT ?',(f'%{q}%',f'%{q}%',f'%{q}%',limit)).fetchall()
 return {'events':[{'id':r['id'],'run_id':r['run_id'],'case_id':r['case_id'],'event':r['event'],'actor':r['actor'],'created_at':r['created_at'],'details':json.loads(r['details_json'])} for r in rows]}
@app.get('/api/cases/{case_id}/bundle')
def fhir_bundle(case_id:str):
 case=validate_case_id(case_id)
 with db_connect() as c:detail=case_detail(c,case_id)
 pid='patient-'+re.sub(r'[^a-zA-Z0-9.-]','-',case_id.lower());cid='coverage-'+pid;condition='condition-'+pid;service='service-'+pid
 patient={'resourceType':'Patient','id':pid,'identifier':[{'system':'urn:carepath:patient-reference','value':case['patient_ref']}],'active':True}
 coverage={'resourceType':'Coverage','id':cid,'status':'active','beneficiary':{'reference':f'urn:carepath:Patient:{pid}'},'payor':[{'display':case['payer']}]}
 condition_r={'resourceType':'Condition','id':condition,'subject':{'reference':f'urn:carepath:Patient:{pid}'},'code':{'text':case['diagnosis']}}
 request={'resourceType':'ServiceRequest','id':service,'status':'draft','intent':'order','code':{'coding':[{'system':'urn:carepath:service-code','code':case['service_code']}] if case['service_code'] else [],'text':case['service']},'subject':{'reference':f'urn:carepath:Patient:{pid}'},'reasonReference':[{'reference':f'urn:carepath:Condition:{condition}'}],'insurance':[{'reference':f'urn:carepath:Coverage:{cid}'}]}
 entries=[patient,coverage,condition_r,request]
 for d in detail['documents']:
  entries.append({'resourceType':'DocumentReference','id':'document-'+d['id'].replace('-',''),'status':'current','type':{'text':d['category']},'subject':{'reference':f'urn:carepath:Patient:{pid}'},'content':[{'attachment':{'title':d['name'],'extension':[{'url':'urn:carepath:document-status','valueCode':d['status']}]}}]})
 return {'resourceType':'Bundle','id':str(uuid.uuid4()),'type':'collection','timestamp':now(),'meta':{'tag':[{'system':'urn:carepath:export','code':'local-review-only'}]},'entry':[{'fullUrl':f"urn:carepath:{r['resourceType']}:{r['id']}",'resource':r} for r in entries]}

