import {useEffect,useRef,useState} from 'react';
import {ArrowLeft,ArrowRight,ClipboardList,HeartPulse,Info,ShieldCheck} from 'lucide-react';
import './style.css';

type Summary={id:string;service:string;owner:string;status:string;missing:number};
type Doc={id:string;name:string;received:boolean};
type Policy={code:string;title:string;category:string;nationwide_from:string;section:string;pages:number[];summary:string;url:string};
type Case=Omit<Summary,'missing'>&{documents:Doc[];policy?:Policy|null};
type Page='overview'|'worklist'|'policies'|'about';
type ReviewResult={missing:string[];outcome:string;steps:{name:string;state:string}[]};
type Review=ReviewResult&{revision:number};
type PolicyResults={source:{guide_date:string;verified_on:string};items:Policy[]};
const readPage=():Page=>location.hash==='#worklist'?'worklist':location.hash==='#policies'?'policies':location.hash==='#about'?'about':'overview';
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
  const [policyQuery,setPolicyQuery]=useState('');
  const [reviewBusy,setReviewBusy]=useState(false);
  const reviewRequest=useRef<AbortController|null>(null);
  function openPolicy(code:string){
    setPolicyQuery(code);navigate('policies');
  }
  async function prepareReview(){
    if(!selected||reviewBusy)return;
    const ctl=new AbortController();
    reviewRequest.current=ctl;setReviewBusy(true);setError('');
    const snapshot=revision;
    try{
      const res=await fetch('/api/cases/'+encodeURIComponent(selected.id)+'/readiness',{
        method:'POST',headers:{'Content-Type':'application/json'},signal:ctl.signal,
        body:JSON.stringify({received_ids:selected.documents.filter(d=>d.received).map(d=>d.id)})
      });
      if(!res.ok)throw new Error('Could not prepare the sample review. Try again.');
      const data:ReviewResult=await res.json();
      if(!ctl.signal.aborted)setReview({...data,revision:snapshot});
    }catch(e){
      if(!ctl.signal.aborted)setError(e instanceof Error?e.message:'Could not prepare review.');
    }finally{
      if(!ctl.signal.aborted)setReviewBusy(false);
    }
  }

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
    reviewRequest.current?.abort();setReviewBusy(false);
    setSelected(null);setReview(null);setRevision(0);
    if(!caseId)return;
    const ctl=new AbortController();
    setError('');
    get<Case>('/api/cases/'+encodeURIComponent(caseId),ctl.signal)
      .then(setSelected)
      .catch(e=>{if(!ctl.signal.aborted)setError(e.message);});
    return()=>ctl.abort();
  },[caseId,retry]);
  useEffect(()=>()=>reviewRequest.current?.abort(),[]);

  const missing=selected?.documents.filter(d=>!d.received).map(d=>d.name)??[];
  const stale=review!==null&&review.revision!==revision;
  const ready=items.filter(x=>x.missing===0).length;
  const actions=<div style={{display:'flex',gap:12,flexWrap:'wrap',position:'relative',zIndex:1}}>
    <button className="primary" onClick={()=>navigate('worklist')}>Explore the sample worklist <ArrowRight size={15}/></button>
    <a className="secondary" href="/case-study.html">Read the case study</a>
  </div>;

  return <div className="app-shell carepath-public">
    <header className="topbar">
      <button className="brand" aria-label="CarePath home" onClick={()=>navigate('overview')}>
        <span className="brand-icon"><HeartPulse size={20}/></span><span className="brand-name">Care<span>Path</span><small>AUTHORIZATION OPERATIONS</small></span>
      </button>
      <nav className="header-actions" aria-label="Portfolio navigation" style={{flexWrap:'wrap'}}>
        {(['overview','worklist','policies','about'] as const).map(v=><button key={v} className="quiet" onClick={()=>navigate(v)} aria-current={page===v?'page':undefined}>{v[0].toUpperCase()+v.slice(1)}</button>)}
      </nav>
    </header>
    <main className="main-content">
      {page==='overview'&&<>
        <div className="about-hero"><div className="about-mark"><HeartPulse size={30}/></div><small>AUTHORIZATION WORKFLOW AUTOMATION</small>
          <h1>Know what’s missing<br/><span>before a case goes to review.</span></h1>
          <p>See how CarePath organizes supporting records and keeps review steps current as a checklist changes.</p>{actions}
        </div>
        <div className="panel detail-panel"><small>WORKSPACE WALKTHROUGH</small><h2>Follow a synthetic case</h2>
          <p>Open Equipment order intake, mark the encounter note received, and prepare a review. Change the checklist again to see the earlier snapshot become stale.</p>
          <button className="secondary" onClick={()=>navigate('about')}>About CarePath <Info size={15}/></button>
        </div>
      </>}
      {page==='worklist'&&error&&<div className="notice" role="alert"><Info/><div><p>{error}</p><button className="secondary" onClick={()=>setRetry(v=>v+1)}>Retry</button></div></div>}
      {page==='worklist'&&!caseId&&<>
        <div className="page-head"><div><small>PUBLIC PORTFOLIO</small><h1>Authorization worklist</h1><p>Choose a synthetic case to try the checklist review flow.</p></div></div>
        {!loading&&!error&&items.length>0&&<div className="panel detail-panel sample-readiness">
          <div><b>Worklist readiness</b><span>{ready} ready / {items.length-ready} need records</span></div>
          <meter min={0} max={items.length} value={ready} aria-label="Cases ready for human review"/>
        </div>}
        {loading?<p role="status">Loading sample cases...</p>:<div className="panel detail-panel">
          {!loading&&!error&&!items.length&&<p>No sample cases are available.</p>}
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
            <button className="primary" disabled={reviewBusy} onClick={prepareReview}>{reviewBusy?'Preparing review...':review?'Prepare a new review':'Prepare review'}</button>
          </div>
          {review&&<div className="panel detail-panel review-result" role="status"><div className="review-title"><ShieldCheck aria-hidden="true"/><h2>{stale?'Review is stale':review.outcome}</h2></div>
            <p>{stale?'The checklist changed. Prepare a new review.':review.missing.length?'Missing at preparation: '+review.missing.join(', ')+'.':'No submission or coverage decision was made.'}</p>
            {!stale&&<ol className="carepath-steps" aria-label="Backend readiness steps">{review.steps.map(step=><li key={step.name}><b>{step.name}</b><span>{step.state}</span></li>)}</ol>}
          </div>}
          {selected.policy&&<div className="panel detail-panel"><small>CMS POLICY REFERENCE</small><PolicyCard item={selected.policy}/>
            <button className="quiet" onClick={()=>openPolicy(selected.policy!.code)}>Find this code in Policies <ArrowRight size={15}/></button>
          </div>}
        </>}
      </>}
      {page==='policies'&&<PolicyLibrary key={policyQuery} initial={policyQuery}/>}
      {page==='about'&&<div className="panel detail-panel"><small>ABOUT CAREPATH</small><h1>Authorization workflow automation</h1>
        <p>CarePath demonstrates a documentation-readiness workflow for coordinators. Review a sample checklist, prepare a snapshot, and see why it cannot stay current after changes.</p>
        {actions}
      </div>}
      <div className="notice"><Info/><div><b>Synthetic cases, public CMS references</b><p>Checklist changes are not saved or sent to a payer. No patient data, payer or EHR connections, or medical and coverage decisions.</p></div></div>
    </main>
  </div>;
}

function PolicyCard({item}:{item:Policy}){
  return <article className="policy-result">
    <div className="policy-meta"><strong>{item.code}</strong><span>{item.category}</span></div>
    <h3>{item.title}</h3><p>{item.summary}</p>
    <p>Nationwide implementation: <time dateTime={item.nationwide_from}>{item.nationwide_from}</time></p>
    <a className="secondary" href={item.url} target="_blank" rel="noreferrer">Open CMS guide: section {item.section}</a>
  </article>;
}

function PolicyLibrary({initial}:{initial:string}){
  const [query,setQuery]=useState(initial);
  const [submitted,setSubmitted]=useState(initial);
  const [results,setResults]=useState<PolicyResults|null>(null);
  const [error,setError]=useState('');
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    const ctl=new AbortController();
    setResults(null);setError('');
    get<PolicyResults>('/api/policies?q='+encodeURIComponent(submitted),ctl.signal)
      .then(setResults).catch(e=>{if(!ctl.signal.aborted)setError(e.message);});
    return()=>ctl.abort();
  },[submitted,retry]);
  return <>
    <div className="page-head"><div><small>MEDICARE FEE-FOR-SERVICE</small><h1>CMS policy lookup</h1><p>Find a selected equipment code or documentation term. Review the original guide before relying on any requirement.</p></div></div>
    <div className="panel detail-panel">
      <form className="carepath-policy-search" onSubmit={e=>{e.preventDefault();setSubmitted(query.trim());setRetry(v=>v+1);}}>
        <label htmlFor="policy-query">HCPCS code or equipment</label>
        <div><input id="policy-query" type="search" value={query} maxLength={80} onChange={e=>setQuery(e.target.value)} placeholder="Try K0823 or air mattress"/>
        <button className="primary" type="submit">Search policies</button></div>
      </form>
      {error&&<p role="alert">{error}</p>}
      <div role="status">{!results&&!error?'Loading CMS references...':results?<p>{results.items.length} {results.items.length===1?'result':'results'}. CMS guide dated {results.source.guide_date}.</p>:null}</div>
      {results?.items.map(item=><PolicyCard key={item.code} item={item}/>)}
      {results&&!results.items.length&&<p>No matching references in this snapshot. Try a code or a shorter equipment term.</p>}
    </div>
  </>;
}
