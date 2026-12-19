'use client';

import { useQuery } from '@tanstack/react-query';
import { Workflow } from 'lucide-react';
import { api } from '@/lib/api';
import { Shell } from '@/components/shell';

export default function Services() {
  const q = useQuery({
    queryKey: ['services'],
    queryFn: api.services,
  });

  return (
    <Shell>
      <div className="page-heading">
        <div>
          <div className="eyebrow">INVENTORY / SERVICE CATALOG</div>
          <h1>Services</h1>
          <p>Registered services and their application associations.</p>
        </div>

        <span className="pill status-pill">
          {q.data?.length ?? 0} REGISTERED
        </span>
      </div>

      <section className="panel">
        <div className="panel-heading">
          <h2>Service inventory</h2>
          <span>LIVE API DATA</span>
        </div>

        {q.isLoading ? (
          <div className="loading">Loading services…</div>
        ) : q.error ? (
          <div className="error">{(q.error as Error).message}</div>
        ) : !q.data?.length ? (
          <div className="empty">
            <Workflow
              size={24}
              style={{ margin: '0 auto 10px', opacity: 0.5 }}
            />
            <strong>No services registered</strong>
            Register a service through the OpsPilot API to see it here.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SERVICE</th>
                  <th>APPLICATION ID</th>
                  <th>SERVICE TYPE</th>
                </tr>
              </thead>

              <tbody>
                {q.data.map((s) => (
                  <tr key={s.id}>
                    <td className="incident-title">{s.name}</td>
                    <td className="mono">{s.application_id}</td>
                    <td>{s.service_type || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </Shell>
  );
}