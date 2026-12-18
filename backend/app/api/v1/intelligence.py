from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.ai.retrieval import hybrid_rank, lexical_rank, tokens
from app.api.deps import CurrentUser, DbSession
from app.models.incident import Incident, IncidentEvent, IncidentStatus
from app.models.intelligence import IntelligenceEvaluation, KnowledgeDocument
from app.schemas.intelligence import KnowledgeDocumentCreate, IntelligenceEvaluationCreate

router = APIRouter(prefix="/intelligence", tags=["AI intelligence"])


def _doc_read(doc: KnowledgeDocument) -> dict:
    return {"id": doc.id, "source_incident_id": doc.source_incident_id, "title": doc.title,
            "content": doc.content, "kind": doc.kind, "tags": json.loads(doc.tags_json), "created_at": doc.created_at}


def _docs(db: DbSession, owner_id: int) -> list[dict]:
    rows = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.owner_id == owner_id)).all()
    return [_doc_read(row) for row in rows]


@router.post("/knowledge", status_code=status.HTTP_201_CREATED)
def create_knowledge_document(payload: KnowledgeDocumentCreate, db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot add knowledge documents")
    tags = list(dict.fromkeys(tag.strip().lower()[:50] for tag in payload.tags if tag.strip()))
    doc = KnowledgeDocument(owner_id=current_user.id, title=payload.title.strip(), content=payload.content.strip(),
                             kind=payload.kind, tags_json=json.dumps(tags))
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return _doc_read(doc)


@router.post("/knowledge/from-incident/{incident_id}", status_code=status.HTTP_201_CREATED)
def capture_resolved_incident(incident_id: int, db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot capture knowledge")
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == current_user.id))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if incident.status not in {IncidentStatus.RESOLVED, IncidentStatus.CLOSED}:
        raise HTTPException(status_code=409, detail="Only resolved or closed incidents can become knowledge")
    existing = db.scalar(select(KnowledgeDocument).where(
        KnowledgeDocument.owner_id == current_user.id, KnowledgeDocument.source_incident_id == incident.id
    ))
    if existing:
        raise HTTPException(status_code=409, detail="Incident already exists in the knowledge base")
    content = "\n".join(part for part in [incident.description, f"Root cause: {incident.root_cause}" if incident.root_cause else None,
                                             f"Resolution: {incident.resolution_summary}" if incident.resolution_summary else None] if part)
    if len(content.strip()) < 10:
        raise HTTPException(status_code=422, detail="Incident needs a description, root cause, or resolution summary")
    doc = KnowledgeDocument(owner_id=current_user.id, source_incident_id=incident.id,
                            title=f"Postmortem: {incident.title}", content=content,
                            kind="postmortem", tags_json=json.dumps([incident.severity.value]))
    db.add(doc)
    db.add(IncidentEvent(incident_id=incident.id, actor_id=current_user.id,
                         event_type="knowledge_captured", message="Resolved incident captured in knowledge base"))
    db.commit()
    db.refresh(doc)
    return _doc_read(doc)


@router.get("/knowledge")
def list_knowledge(db: DbSession, current_user: CurrentUser,
                   limit: int = Query(default=50, ge=1, le=100)):
    rows = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.owner_id == current_user.id)
                      .order_by(KnowledgeDocument.created_at.desc()).limit(limit)).all()
    return [_doc_read(row) for row in rows]


@router.get("/search")
def search_knowledge(db: DbSession, current_user: CurrentUser,
                     q: str = Query(min_length=3, max_length=1000), limit: int = Query(default=5, ge=1, le=10),
                     mode: str = Query(default="hybrid", pattern="^(hybrid|lexical)$")):
    if mode == "lexical":
        ranked = lexical_rank(q, _docs(db, current_user.id), limit)
        retrieval, warnings = "transparent_lexical_bm25_like", []
    else:
        ranked, retrieval, warnings = hybrid_rank(q, _docs(db, current_user.id), limit, current_user.id)
    return {"query": q, "retrieval": retrieval, "results": ranked, "warnings": warnings,
            "notice": "Similarity is a retrieval signal, not evidence that a document's cause applies to this incident."}


@router.get("/incidents/{incident_id}/similar")
def similar_incidents(incident_id: int, db: DbSession, current_user: CurrentUser,
                      limit: int = Query(default=5, ge=1, le=10)):
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == current_user.id))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    candidates = db.scalars(select(Incident).where(
        Incident.owner_id == current_user.id, Incident.id != incident_id,
        Incident.status.in_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED])
    )).all()
    query_terms = set(tokens(f"{incident.title} {incident.description or ''}"))
    ranked = []
    for candidate in candidates:
        candidate_terms = set(tokens(f"{candidate.title} {candidate.description or ''} {candidate.root_cause or ''}"))
        if query_terms and candidate_terms:
            overlap = len(query_terms & candidate_terms)
            similarity = overlap / max(len(query_terms | candidate_terms), 1)
            if similarity > 0:
                ranked.append({"incident_id": candidate.id, "title": candidate.title,
                               "similarity": round(similarity, 4), "root_cause": candidate.root_cause,
                               "resolution_summary": candidate.resolution_summary})
    return {"incident_id": incident_id, "method": "token_jaccard_similarity", "matches": sorted(
        ranked, key=lambda item: (item["similarity"], item["incident_id"]), reverse=True)[:limit],
        "notice": "Similarity is lexical and does not establish a shared root cause."}


@router.get("/incidents/{incident_id}/hypotheses")
def rank_root_cause_hypotheses(incident_id: int, db: DbSession, current_user: CurrentUser,
                               limit: int = Query(default=5, ge=1, le=10)):
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == current_user.id))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    evidence_text = " ".join([incident.title, incident.description or "", *[item.content for item in incident.evidence]])
    query_terms = set(tokens(evidence_text))
    historical = db.scalars(select(Incident).where(
        Incident.owner_id == current_user.id, Incident.id != incident_id,
        Incident.status.in_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED]), Incident.root_cause.is_not(None)
    )).all()
    groups: dict[str, dict] = {}
    for past in historical:
        cause = (past.root_cause or "").strip()
        cause_terms = set(tokens(f"{cause} {past.title} {past.description or ''}"))
        overlap = query_terms & cause_terms
        if not cause or not overlap:
            continue
        score = len(overlap) / max(len(query_terms | cause_terms), 1)
        key = cause.lower()
        group = groups.setdefault(key, {"hypothesis": cause, "score_sum": 0.0, "supporting_incidents": [], "matched_terms": set()})
        group["score_sum"] += score
        group["supporting_incidents"].append(past.id)
        group["matched_terms"].update(overlap)
    results = []
    for group in groups.values():
        support = len(group["supporting_incidents"])
        score = min(0.95, (group["score_sum"] / support) * (1 + min(support - 1, 3) * 0.12))
        results.append({"hypothesis": group["hypothesis"], "relevance_score": round(score, 4),
                        "supporting_incident_ids": group["supporting_incidents"],
                        "matched_terms": sorted(group["matched_terms"]), "confidence": "low"})
    results.sort(key=lambda item: (item["relevance_score"], len(item["supporting_incident_ids"])), reverse=True)
    return {"incident_id": incident_id, "hypotheses": results[:limit],
            "notice": "Hypotheses are ranked from historical text overlap only. Confidence is capped at low; validate with live telemetry and an operator."}


@router.post("/evaluations", status_code=status.HTTP_201_CREATED)
def record_retrieval_evaluation(payload: IntelligenceEvaluationCreate, db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot record evaluations")
    docs = _docs(db, current_user.id)
    if payload.relevant_document_id is not None and not any(doc["id"] == payload.relevant_document_id for doc in docs):
        raise HTTPException(status_code=404, detail="Relevant document not found")
    retrieved = lexical_rank(payload.query, docs, payload.top_k)
    ids = [item["id"] for item in retrieved]
    relevant = payload.relevant_document_id is not None and payload.relevant_document_id in ids
    row = IntelligenceEvaluation(owner_id=current_user.id, query=payload.query,
                                  relevant_document_id=payload.relevant_document_id,
                                  retrieved_ids_json=json.dumps(ids), relevant_retrieved=bool(relevant))
    db.add(row)
    db.commit()
    db.refresh(row)
    reciprocal_rank = 1 / (ids.index(payload.relevant_document_id) + 1) if relevant and payload.relevant_document_id in ids else 0.0
    return {"id": row.id, "retrieved_document_ids": ids, "relevant_document_retrieved": row.relevant_retrieved,
            "precision_at_k_single_label": round(1 / len(ids), 4) if relevant and ids else 0.0,
            "reciprocal_rank": round(reciprocal_rank, 4),
            "note": "Single-label retrieval check; this is not a broad model-quality benchmark."}


@router.get("/evaluations/summary")
def evaluation_summary(db: DbSession, current_user: CurrentUser):
    rows = db.scalars(select(IntelligenceEvaluation).where(IntelligenceEvaluation.owner_id == current_user.id)).all()
    total = len(rows)
    hits = sum(1 for row in rows if row.relevant_retrieved)
    reciprocal_ranks = []
    precisions = []
    for row in rows:
        ids = json.loads(row.retrieved_ids_json)
        relevant_id = row.relevant_document_id
        rank = ids.index(relevant_id) + 1 if relevant_id in ids else None
        reciprocal_ranks.append(1 / rank if rank else 0.0)
        precisions.append(1 / len(ids) if rank and ids else 0.0)
    return {"evaluations": total, "relevant_retrieved": hits,
            "hit_rate_at_k": round(hits / total, 4) if total else None,
            "mean_reciprocal_rank": round(sum(reciprocal_ranks) / total, 4) if total else None,
            "mean_precision_at_k_single_label": round(sum(precisions) / total, 4) if total else None,
            "message": "No evaluations recorded yet." if not total else "Metrics reflect only operator-labelled single-relevant-document queries."}
