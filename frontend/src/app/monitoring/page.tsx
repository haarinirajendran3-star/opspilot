import { Activity, ArrowUpRight, RadioTower, Server, ShieldCheck } from 'lucide-react';
import { Shell } from '@/components/shell';

const apiUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

export default function Monitoring() {
  return (
    <Shell>
      <div className="page-heading">
        <div>
          <div className="eyebrow">OBSERVABILITY / TELEMETRY</div>
          <h1>Monitoring</h1>
          <p>Prometheus metrics endpoint and Alertmanager incident ingestion are implemented.</p>
        </div>
        <span className="pill status-resolved">INGESTION READY</span>
      </div>
      <div className="grid two-col">
        <section className="panel">
          <div className="panel-heading"><h2><Activity size={14} style={{ display: 'inline', marginRight: 7 }} />API metrics</h2><span>PROMETHEUS FORMAT</span></div>
          <div className="detail-list">
            <div className="detail-item"><small>Scrape endpoint</small><strong><a href="http://localhost:8000/metrics" target="_blank" rel="noreferrer">http://localhost:8000/metrics <ArrowUpRight size={12} /></a></strong></div>
            <div className="detail-item"><small>Request counter</small><strong>opspilot_http_requests_total</strong></div>
            <div className="detail-item"><small>Latency histogram</small><strong>opspilot_http_request_duration_seconds</strong></div>
            <div className="detail-item"><small>Alert counters</small><strong>received + deduplicated</strong></div>
          </div>
        </section>
        <section className="panel">
          <div className="panel-heading"><h2><RadioTower size={14} style={{ display: 'inline', marginRight: 7 }} />Alert pipeline</h2><span>WEBHOOK</span></div>
          <div className="detail-list">
            <div className="detail-item"><small>Receiver</small><strong>POST {apiUrl}/integrations/alertmanager/{'{application_id}'}</strong></div>
            <div className="detail-item"><small>Authentication</small><strong>Bearer token / X-OpsPilot-Webhook-Token</strong></div>
            <div className="detail-item"><small>Firing alerts</small><strong style={{ color: '#7dd3a7' }}>Create + fingerprint dedupe</strong></div>
            <div className="detail-item"><small>Resolved alerts</small><strong style={{ color: '#7dd3a7' }}>Resolve matching incident</strong></div>
          </div>
        </section>
      </div>
      <section className="panel" style={{ marginTop: 16 }}>
        <div className="panel-heading"><h2><Server size={14} style={{ display: 'inline', marginRight: 7 }} />Self-hosted observability stack</h2><span>DOCKER COMPOSE</span></div>
        <p className="muted">Configuration is included for Prometheus, Alertmanager, Grafana, and Loki. Copy the environment template, set the same webhook token in the API and stack, then start the stack from <code>infra/observability</code>.</p>
        <pre className="code-block">{`cp .env.example .env\ndocker compose up -d`}</pre>
        <div className="detail-list" style={{ marginTop: 12 }}>
          <div className="detail-item"><small>Prometheus</small><strong>localhost:9090</strong></div>
          <div className="detail-item"><small>Alertmanager</small><strong>localhost:9093</strong></div>
          <div className="detail-item"><small>Grafana</small><strong>localhost:3001</strong></div>
          <div className="detail-item"><small>Loki</small><strong>localhost:3100</strong></div>
        </div>
      </section>
      <div className="notice" style={{ marginTop: 16 }}><ShieldCheck size={15} style={{ display: 'inline', marginRight: 7 }} /><strong>Telemetry honesty:</strong> API request metrics are instrumented, and alert ingestion is operational. Grafana dashboards still need to be created, and Loki needs a log shipper configured for your application/host. No synthetic service uptime, latency, or SLO figures are displayed.</div>
    </Shell>
  );
}
