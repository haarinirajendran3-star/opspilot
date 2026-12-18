import type { Application, Incident, Service, CopilotAnalysis } from './types';
const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';
export function getToken() { if (typeof window === 'undefined') return null; return localStorage.getItem('opspilot_token'); }
export function setToken(token: string) { localStorage.setItem('opspilot_token', token); }
export function clearToken() { localStorage.removeItem('opspilot_token'); }
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(`${API}${path}`, { ...init, headers, cache: 'no-store' });
  if (response.status === 401 && typeof window !== 'undefined') { clearToken(); window.location.href = '/login'; }
  if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.detail || `Request failed (${response.status})`); }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export const api = {
  login: (email: string, password: string) => request<{access_token:string;token_type:string}>('/auth/login', {method:'POST', body:JSON.stringify({email,password})}),
  register: (full_name:string,email:string,password:string) => request('/auth/register',{method:'POST',body:JSON.stringify({full_name,email,password})}),
  incidents: () => request<Incident[]>('/incidents'),
  incident: (id:string) => request<Incident>(`/incidents/${id}`),
  applications: () => request<Application[]>('/applications'),
  services: async () => { const apps = await request<Application[]>('/applications'); const groups = await Promise.all(apps.map(a => request<Service[]>(`/applications/${a.id}/services`))); return groups.flat(); },
  timeline: (id:number) => request<import('./types').IncidentEvent[]>(`/incidents/${id}/timeline`),
  comments: (id:number) => request<import('./types').IncidentComment[]>(`/incidents/${id}/comments`),
  addComment: (id:number, body:string) => request<import('./types').IncidentComment>(`/incidents/${id}/comments`,{method:'POST',body:JSON.stringify({body})}),
  transition: (id:number, action:'acknowledge'|'investigate'|'identify'|'mitigate'|'close') => request<Incident>(`/incidents/${id}/${action}`,{method:'POST'}),
  resolve: (id:number, resolution_summary:string, root_cause?:string) => request<Incident>(`/incidents/${id}/resolve`,{method:'POST',body:JSON.stringify({resolution_summary,root_cause})}),
  copilotAnalyze: (id:number, log_excerpt:string) => request<CopilotAnalysis>(`/incidents/${id}/copilot/analyze`,{method:'POST',body:JSON.stringify({log_excerpt})}),
};
