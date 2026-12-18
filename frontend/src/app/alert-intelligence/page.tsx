'use client';
import { useEffect, useState } from 'react';
import { Activity, AlertTriangle, BrainCircuit, RefreshCw, ShieldCheck } from 'lucide-react';
import { Shell } from '@/components/shell';
import { request } from '@/lib/api';

type Health = { service_id:number; service_name:string; score:number|null; status:string; error_rate:number|null; active_incidents:number; explanation:string };
type Correlation = { application_id:number; service_id:number|null; incident_ids:number[]; titles:string[]; count:number; highest_severity:string };
type Signal = { incident_id:number; title:string; error_log_ratio:number; related_active_incidents:number; current_severity:string; recommended_severity:string; change_recommended:boolean; reason:string };
type Anomaly = { service_id:number; service_name:string; status:string; score:number|null; baseline:number|null; current_count:number; increase_ratio?:number; reason:string };

export default function AlertIntelligencePage() {
  const [health,setHealth]=useState<Health[]>([]); const [groups,setGroups]=useState<Correlation[]>([]);
  const [signals,setSignals]=useState<Signal[]>([]); const [anomalies,setAnomalies]=useState<Anomaly[]>([]);
  const [loading,setLoading]=useState(true); const [error,setError]=useState('');
  async function refresh(){ setLoading(true);setError(''); try { const [h,c,s,a]=await Promise.all([
    request<{services:Health[]}>('/alert-intelligence/service-health'),
    request<{groups:Correlation[]}>('/alert-intelligence/correlations'),
    request<{signals:Signal[]}>('/alert-intelligence/risk-signals'),
    request<{anomalies:Anomaly[]}>('/alert-intelligence/anomalies'),
  ]);setHealth(h.services);setGroups(c.groups);setSignals(s.signals);setAnomalies(a.anomalies); } catch(e) {setError(e instanceof Error?e.message:'Unable to load alert intelligence');} finally {setLoading(false);} }
  useEffect(()=>{void refresh()},[]);
  return <Shell><div className="page-heading"><div><div className="eyebrow">OBSERVABILITY / INTELLIGENCE</div><h1>Alert Intelligence</h1><p>Correlate related incidents, inspect telemetry anomalies and prioritize operator review.</p></div><button className="button secondary" onClick={()=>void refresh()} disabled={loading}><RefreshCw size={14}/> Refresh</button></div>
    {error&&<div className="notice" role="alert">{error}</div>}{loading&&<div className="panel muted">Loading workspace intelligence…</div>}
    {!loading&&<><div className="grid two-col">
      <section className="panel"><div className="panel-heading"><h2><Activity size={15}/> Service health</h2><span>RECENT TELEMETRY</span></div>{health.length===0?<p className="muted">No registered services yet.</p>:health.map(x=><div className="detail-item" key={x.service_id}><div><strong>{x.service_name}</strong><small>{x.explanation}</small></div><span className={`pill ${x.status==='healthy'?'status-resolved':x.status==='no_data'?'':'status-open'}`}>{x.score===null?'NO DATA':`${x.score}/100`} · {x.status}</span></div>)}</section>
      <section className="panel"><div className="panel-heading"><h2><AlertTriangle size={15}/> Volume anomalies</h2><span>15-MINUTE WINDOW</span></div>{anomalies.length===0?<p className="muted">No anomalies detected. Services with insufficient history are omitted from this view.</p>:anomalies.map(x=><div className="detail-item" key={x.service_id}><div><strong>{x.service_name}</strong><small>{x.reason}</small></div><span className="pill status-open">{x.status} · {x.current_count} logs</span></div>)}</section>
      <section className="panel"><div className="panel-heading"><h2><BrainCircuit size={15}/> Correlated incidents</h2><span>SIMILARITY GROUPS</span></div>{groups.length===0?<p className="muted">No related active incident groups found.</p>:groups.map((g,i)=><div className="detail-item" key={g.incident_ids.join('-')}><div><strong>Group {i+1} · {g.count} incidents</strong><small>{g.titles.join(' · ')}</small><small>Incident IDs: {g.incident_ids.join(', ')}</small></div><span className="pill status-open">{g.highest_severity.toUpperCase()}</span></div>)}</section>
      <section className="panel"><div className="panel-heading"><h2><ShieldCheck size={15}/> Severity recommendations</h2><span>OPERATOR REVIEW</span></div>{signals.length===0?<p className="muted">No active incidents require triage.</p>:signals.map(s=><div className="detail-item" key={s.incident_id}><div><strong>#{s.incident_id} · {s.title}</strong><small>{s.reason}</small></div><span className="pill">{s.current_severity.toUpperCase()} → {s.recommended_severity.toUpperCase()}</span></div>)}</section>
    </div><div className="notice" style={{marginTop:16}}>These are explainable heuristics, not trained forecasts or causal diagnoses. Severity recommendations never change incidents automatically. Empty or sparse telemetry is not interpreted as healthy.</div></>}
  </Shell>;
}
