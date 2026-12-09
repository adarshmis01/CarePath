import {useEffect,useState} from 'react';
import {ArrowLeft,ArrowRight,ClipboardList,HeartPulse,Info,ShieldCheck} from 'lucide-react';
import './style.css';

type Summary={id:string;service:string;owner:string;status:string;missing:number};
type Doc={id:string;name:string;received:boolean};
type Case=Omit<Summary,'missing'>&{documents:Doc[];reference?:{title:string;url:string}};
type Page='overview'|'worklist'|'about';
type Review={revision:number;missing:string[]};
const readPage=():Page=>location.hash==='#worklist'?'worklist':location.hash==='#about'?'about':'overview';
async function get<T>(path:string,signal:AbortSignal):Promise<T>{
  const response=await fetch(path,{signal});
  if(!response.ok)throw new Error('Sample workspace unavailable. Please retry.');
  return response.json();
}

export default function PortfolioApp(){
  const [page,setPage]=useState<Page>(readPage);
  const [items,setItems]=useState<Summary[]>([]);
  const [caseId,setCaseId]=useState('');
  const [selected,setSelected]=useState<Case|null>(null);
  const [review,setReview]=useState<Review|null>(null);
  const [revision,setRevision]=useState(0);
  const [retry,setRetry]=useState(0);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);

  function navigate(next:Page){
    setCaseId('');setError('');setPage(next);
    const hash=next==='overview'?'':next;
    if(location.hash.slice(1)!==hash)location.hash=hash;
  }
  useEffect(()=>{
    const listener=()=>{setCaseId('');setError('');setPage(readPage());};
    addEventListener('hashchange',listener);
    return()=>removeEventListener('hashchange',listener);
  },[]);
  useEffect(()=>{
    if(page!=='worklist')return;
    const ctl=new AbortController();
    setLoading(true);setError('');
    get<{cases:Summary[]}>('/api/cases',ctl.signal)
      .then(x=>setItems(x.cases))
      .catch(e=>{if(!ctl.signal.aborted)setError(e.message);})
      .finally(()=>{if(!ctl.signal.aborted)setLoading(false);});
    return()=>ctl.abort();
  },[page,retry]);
  useEffect(()=>{
    setSelected(null);setReview(null);setRevision(0);
    if(!caseId)return;
    const ctl=new AbortController();
    setError('');
    get<Case>('/api/cases/'+encodeURIComponent(caseId),ctl.signal)
      .then(setSelected)
      .catch(e=>{if(!ctl.signal.aborted)setError(e.message);});
    return()=>ctl.abort();
  },[caseId,retry]);

  const missing=selected?.documents.filter(d=>!d.received).map(d=>d.name)??[];
  const stale=review!==null&&review.revision!==revision;
  const actions=<div style={{display:'flex',gap:12,flexWrap:'wrap',position:'relative',zIndex:1}}>
    <button className="primary" onClick={()=>navigate('worklist')}>Explore the sample worklist <ArrowRight size={15}/></button>
    <a className="secondary" href="/case-study.html">Read the case study</a>
  </div>;

  return <div className="app-shell">
    <header className="topbar">
      <button className="brand" aria-label="CarePath home" onClick={()=>navigate('overview')}>
        <span className="brand-icon"><HeartPulse size={20}/></span><span className="brand-name">Care<span>Path</span><small>AUTHORIZATION OPERATIONS</small></span>
      </button>
      <nav className="header-actions" aria-label="Portfolio navigation" style={{flexWrap:'wrap'}}>
        {(['overview','worklist','about'] as const).map(v=><button key={v} className="quiet" onClick={()=>navigate(v)} aria-current={page===v?'page':undefined}>{v[0].toUpperCase()+v.slice(1)}</button>)}
      </nav>
    </header>
    <main className="main-content">
      {page==='overview'&&<>
        <div className="about-hero"><div className="about-mark"><HeartPulse size={30}/></div><small>AUTHORIZATION WORKFLOW AUTOMATION</small>
          <h1>Know what’s missing<br/><span>before a case goes to review.</span></h1>
          <p>See how CarePath organizes supporting records and keeps review steps current as a checklist changes.</p>{actions}
        </div>
        <div className="panel detail-panel"><small>WORKSPACE WALKTHROUGH</small><h2>Follow a synthetic case</h2>
          <p>Open Equipment order intake, mark the supporting summary received, and prepare a review. Change the checklist again to see the earlier snapshot become stale.</p>
          <button className="secondary" onClick={()=>navigate('about')}>About CarePath <Info size={15}/></button>
        </div>
      </>}
      {page==='worklist'&&error&&<div className="notice" role="alert"><Info/><div><p>{error}</p><button className="secondary" onClick={()=>setRetry(v=>v+1)}>Retry</button></div></div>}
      {page==='worklist'&&!caseId&&<>
        <div className="page-head"><div><small>PUBLIC PORTFOLIO</small><h1>Authorization worklist</h1><p>Choose a synthetic case to try the checklist review flow.</p></div></div>
        {loading?<p role="status">Loading sample cases...</p>:<div className="panel detail-panel">
          {items.map(c=><div className="doc-row" key={c.id}><ClipboardList aria-hidden="true"/><div><b>{c.service}</b><small>{c.id} / {c.owner} / {c.missing} missing</small></div>
            <button className="secondary" aria-label={'Open '+c.service} onClick={()=>setCaseId(c.id)}>Open case <ArrowRight size={15}/></button></div>)}
        </div>}
      </>}
      {page==='worklist'&&caseId&&<>
        <button className="quiet" onClick={()=>{setError('');setCaseId('');}}><ArrowLeft size={15}/> Back to worklist</button>
        {!selected&&!error&&<p role="status">Loading sample case...</p>}
        {selected&&<>
          <div className="page-head"><div><small>{selected.id} / SYNTHETIC RECORD</small><h1>{selected.service}</h1><p>{selected.owner}. Checklist changes stay in this walkthrough only.</p></div></div>
          <div className="panel detail-panel"><small>DOCUMENT CHECKLIST</small><h2>Supporting records</h2>
            {selected.documents.map(doc=><label key={doc.id} className="doc-row"><input type="checkbox" checked={doc.received} onChange={e=>{
              const received=e.target.checked;setSelected(prev=>prev?{...prev,documents:prev.documents.map(d=>d.id===doc.id?{...d,received}:d)}:prev);setRevision(v=>v+1);
            }}/><div><b>{doc.name}</b><small>{doc.received?'Received':'Missing'}</small></div></label>)}
            <p>{missing.length?missing.length+' record(s) missing':'Checklist complete'}</p>
            <button className="primary" onClick={()=>setReview({revision,missing})}>{review?'Prepare a new review':'Prepare review'}</button>
          </div>
          {selected.reference&&<div className="panel detail-panel"><small>PUBLIC SOURCE FOR CONTEXT</small><h2>Order documentation</h2>
            <p>CMS explains Medicare equipment order documentation. This sample checklist is illustrative and does not determine coverage or compliance.</p>
            <a className="secondary" href={selected.reference.url} target="_blank" rel="noreferrer">{selected.reference.title}</a>
          </div>}
          {review&&<div className="notice" role="status"><ShieldCheck/><div><b>{stale?'Review is stale':review.missing.length?'Needs documentation':'Checklist ready for human review'}</b>
            <p>{stale?'The checklist changed after this snapshot. Prepare a new review.':review.missing.length?'Missing at preparation: '+review.missing.join(', ')+'.':'All listed sample records were marked received. No submission or coverage decision was made.'}</p></div></div>}
        </>}
      </>}
      {page==='about'&&<div className="panel detail-panel"><small>ABOUT CAREPATH</small><h1>Authorization workflow automation</h1>
        <p>CarePath demonstrates a documentation-readiness workflow for coordinators. Review a sample checklist, prepare a snapshot, and see why it cannot stay current after changes.</p>
        {actions}
      </div>}
      <div className="notice"><Info/><div><b>Synthetic data only</b><p>Read-only sample API. Checklist edits stay in this tab and are never submitted or saved. No patient data, payer or EHR connections, or medical and coverage decisions.</p></div></div>
    </main>
  </div>;
}
