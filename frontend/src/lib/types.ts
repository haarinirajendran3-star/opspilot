export type Incident = { id: number; title: string; description?: string | null; severity: 'sev1'|'sev2'|'sev3'|'sev4'; status: string; source?: string; application_id: number; service_id?: number | null; owner_id: number; assignee_id?: number | null; created_at: string; updated_at?: string; detected_at?: string; root_cause?: string | null; resolution_summary?: string | null };
export type Application = { id: number; name: string; description?: string | null; environment: string; status: string; created_at?: string };
export type Service = { id: number; name: string; application_id: number; service_type: string; endpoint?: string | null; status: string; created_at?: string };
export type IncidentEvent = { id:number; incident_id:number; actor_id:number|null; event_type:string; message:string; created_at:string };
export type IncidentComment = { id:number; incident_id:number; author_id:number; body:string; created_at:string };

export type CopilotAnalysis = { incident_id:number; summary:string; hypotheses:Array<{hypothesis:string;reasoning:string;confidence:string}>; recommended_checks:string[]; remediation_steps:string[]; confidence:string; evidence_used:string[]; provider:string; model:string; limitations:string[]; source_citations:Array<{document_id:number;title:string;kind:string;relevance_score:number}>; created_at:string };
