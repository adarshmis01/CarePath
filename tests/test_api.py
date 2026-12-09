import json
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend.main as backend

client = TestClient(backend.app)

@pytest.fixture(autouse=True)
def isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setattr(backend, 'OPS_DB', tmp_path / 'carepath-test.sqlite3')
    backend.initialize_ops_db()
    checkpoint_path = tmp_path / 'checkpoints.sqlite3'
    connection = sqlite3.connect(str(checkpoint_path), check_same_thread=False)
    saver = backend.SqliteSaver(connection)
    saver.setup()
    monkeypatch.setattr(backend, 'graph', backend.build_graph(saver))
    yield checkpoint_path
    connection.close()

def create_case(**overrides):
    payload = {
        'patient_ref': 'TestPatient-001',
        'service': 'MRI lumbar spine',
        'service_code': 'MRI',
        'diagnosis': 'Test condition',
        'payer': 'Example Health',
        'documents': ['clinic note'],
        'missing': ['prior imaging'],
    }
    payload.update(overrides)
    response = client.post('/api/cases', json=payload)
    assert response.status_code == 201, response.text
    return response.json()

def test_health_and_persisted_metrics():
    health = client.get('/api/health').json()
    assert health['status'] == 'ok'
    assert health['vector_db'] == 'ChromaDB'
    assert health['case_count'] == 3
    metrics = client.get('/api/metrics').json()
    assert metrics['queue'] == 3
    assert metrics['urgent'] == 1
    assert metrics['median_hours'] is None
    assert metrics['measurement_basis'].startswith('persisted workspace')

def test_search_filter_and_pagination():
    create_case(payer='Blue Plan')
    response = client.get('/api/cases', params={'q': 'Blue', 'limit': 1})
    assert response.status_code == 200
    assert response.json()['total'] == 1
    assert response.json()['cases'][0]['payer'] == 'Blue Plan'
    assert client.get('/api/cases', params={'limit': 0}).status_code == 422

def test_case_documents_notes_tasks_and_response_lifecycle():
    case = create_case()
    case_id = case['id']
    assert case['missing']
    updated = client.patch(f'/api/cases/{case_id}', json={'assignee': 'Coordinator A', 'status': 'Ready for review'})
    assert updated.status_code == 200 and updated.json()['version'] == 2
    doc_id = case['documents'][1]['id']
    assert client.patch(f'/api/documents/{doc_id}', json={'status': 'received'}).json()['status'] == 'received'
    note = client.post(f'/api/cases/{case_id}/notes', json={'body': 'Call the clinic tomorrow'})
    assert note.status_code == 201 and note.json()['author'] == 'Analyst'
    task = client.post(f'/api/cases/{case_id}/tasks', json={'title': 'Confirm records', 'owner': 'Coordinator A', 'due_at': '2027-01-03T12:00:00+00:00'})
    assert task.status_code == 201
    task_id = task.json()['id']
    assert client.patch(f'/api/tasks/{task_id}', json={'status': 'done'}).json()['status'] == 'done'
    assert client.patch(f'/api/tasks/{task_id}', json={'status': 'in_progress', 'due_at': None}).json()['due_at'] is None
    response = client.post(f'/api/cases/{case_id}/responses', json={'decision': 'denied', 'reason': 'Payer requested additional details'})
    assert response.status_code == 201
    assert client.get(f'/api/cases/{case_id}').json()['status'] == 'Denied'
    assert client.get('/api/metrics').json()['queue'] == 3

def test_admin_status_cannot_claim_payer_decision_without_response_evidence():
    case = create_case()
    direct_approval = client.patch(f"/api/cases/{case['id']}", json={'status':'Approved'})
    assert direct_approval.status_code == 409
    assert 'source evidence' in direct_approval.json()['detail']
    response = client.post(f"/api/cases/{case['id']}/responses", json={'decision':'approved','reference':'synthetic-payer-message-1'})
    assert response.status_code == 201
    assert client.get(f"/api/cases/{case['id']}").json()['status'] == 'Approved'

def test_empty_document_list_stays_requirements_unknown():
    case = create_case(documents=[], missing=[])
    run = client.post('/api/workflow', json={'case_id':case['id']})
    assert run.status_code == 200
    assert run.json()['packet']['document_readiness'] == 'unknown'
    assert run.json()['packet']['missing_categories'] == []
    assert 'not configured' in run.json()['packet']['requirements_note']

def test_workflow_review_is_rejected_after_document_change():
    case = create_case()
    run = client.post('/api/workflow', json={'case_id':case['id']}).json()
    document_id = case['documents'][0]['id']
    changed = client.patch(f'/api/documents/{document_id}', json={'status':'verified'})
    assert changed.status_code == 200
    review = client.post(f"/api/review/{run['run_id']}", json={'decision':'review_recorded'})
    assert review.status_code == 409
    assert 'Prepare a new review packet' in review.json()['detail']

def test_legacy_human_review_stage_remains_selectable():
    case = create_case()
    updated = client.patch(f"/api/cases/{case['id']}", json={'status':'Human review'})
    assert updated.status_code == 200
    assert updated.json()['status'] == 'Human review'

def test_submission_evidence_and_late_response_do_not_regress_case_or_metrics():
    case = create_case(documents=[], missing=[])
    case_id = case['id']
    direct = client.patch(f'/api/cases/{case_id}', json={'status':'Submitted'})
    assert direct.status_code == 409
    submitted = client.post(f'/api/cases/{case_id}/submissions', json={
        'channel':'Approved test portal','reference':'SYNTH-100',
        'submitted_at':'2026-12-01T10:00:00+00:00'
    })
    assert submitted.status_code == 201
    assert client.get(f'/api/cases/{case_id}').json()['status'] == 'Submitted'
    approved = client.post(f'/api/cases/{case_id}/responses', json={
        'decision':'approved','reference':'SYNTH-APPROVED',
        'received_at':'2026-12-03T10:00:00+00:00'
    })
    assert approved.status_code == 201
    late = client.post(f'/api/cases/{case_id}/responses', json={
        'decision':'pending','reference':'SYNTH-LATE',
        'received_at':'2026-12-02T10:00:00+00:00'
    })
    assert late.status_code == 201
    assert client.get(f'/api/cases/{case_id}').json()['status'] == 'Approved'
    assert len(client.get(f'/api/cases/{case_id}').json()['submissions']) == 1
    metrics = client.get('/api/metrics').json()
    assert metrics['median_first_response_hours'] == 24
    assert metrics['median_hours'] == 48
    assert metrics['decision_observations'] == 1

def test_event_timestamps_require_timezone():
    case = create_case()
    assert client.post(f"/api/cases/{case['id']}/submissions", json={
        'channel':'Portal','submitted_at':'2026-12-01T10:00:00'
    }).status_code == 422
    assert client.post(f"/api/cases/{case['id']}/responses", json={
        'decision':'pending','received_at':'2026-12-01T10:00:00'
    }).status_code == 422

def test_policy_index_and_sources():
    results = client.get('/api/policies', params={'q': 'FHIR prior authorization', 'limit': 5}).json()['results']
    assert results
    assert all(x.get('url') and x.get('publisher') and x.get('version') for x in results)
    refreshed = client.post('/api/policies/refresh')
    assert refreshed.status_code == 200
    assert refreshed.json()['indexed'] >= refreshed.json()['curated_references']

def test_workflow_review_audit_and_checkpoint_privacy(isolated_stores):
    case = create_case(patient_ref='PrivatePatientToken-9921', diagnosis='PrivateDiagnosisToken-7712')
    run = client.post('/api/workflow', json={'case_id': case['id']})
    assert run.status_code == 200
    payload = run.json()
    assert payload['status'] == 'awaiting_human_review'
    assert payload['packet']['document_readiness'] == 'incomplete'
    assert 'imaging' in payload['packet']['missing_categories']
    detail = client.get('/api/runs/' + payload['run_id']).json()
    assert detail['case_id'] == case['id']
    assert any(x['run_id'] == payload['run_id'] for x in client.get('/api/runs').json()['runs'])
    review = client.post('/api/review/' + payload['run_id'], json={'decision': 'needs_follow_up', 'note': 'Need records'})
    assert review.status_code == 200 and review.json()['status'] == 'needs_follow_up'
    assert client.get('/api/review/' + payload['run_id']).status_code == 405
    assert client.get('/api/cases/' + case['id'] + '/bundle').json()['resourceType'] == 'Bundle'
    audit = client.get('/api/audit', params={'q': case['id']}).json()['events']
    assert any(x['event'] == 'workflow_completed' for x in audit)
    checkpoint_bytes = isolated_stores.read_bytes()
    assert b'PrivatePatientToken-9921' not in checkpoint_bytes
    assert b'PrivateDiagnosisToken-7712' not in checkpoint_bytes
    assert b'prior imaging' not in checkpoint_bytes

def test_fhir_bundle_references_and_missing_resources():
    case = create_case()
    bundle = client.get(f"/api/cases/{case['id']}/bundle").json()
    assert bundle['resourceType'] == 'Bundle' and bundle['type'] == 'collection'
    entries = bundle['entry']
    assert all(e['fullUrl'].endswith(e['resource']['id']) for e in entries)
    refs = {e['fullUrl'] for e in entries}
    for entry in entries:
        resource = entry['resource']
        for key in ('subject', 'beneficiary'):
            if isinstance(resource.get(key), dict) and 'reference' in resource[key]:
                assert resource[key]['reference'] in refs
    assert any(e['resource']['resourceType'] == 'DocumentReference' for e in entries)
    assert client.get('/api/cases/unknown/bundle').status_code == 404

def test_audit_is_append_only_and_access_gate():
    before = client.get('/api/audit').json()['events'][0]['id']
    with backend.db_connect() as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('UPDATE audit_events SET actor=? WHERE id=?', ('Changed', before))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('DELETE FROM audit_events WHERE id=?', (before,))
    backend.ADMIN_TOKEN = 'unit-test-token'
    try:
        assert client.get('/api/cases').status_code == 401
        assert client.get('/api/cases', headers={'Authorization': 'Bearer unit-test-token'}).status_code == 200
        assert client.get('/api/health').status_code == 200
    finally:
        backend.ADMIN_TOKEN = ''

def test_unknown_case_invalid_inputs_and_redaction():
    assert client.get('/api/cases/unknown').status_code == 404
    assert client.post('/api/workflow', json={'case_id': 'unknown'}).status_code == 404
    assert client.post('/api/cases', json={'patient_ref':'bad','service':'x','payer':'x'}).status_code == 422
    case = create_case(patient_ref='person@example.com', diagnosis='Call 212-555-0100')
    assert '[EMAIL]' in case['patient_ref']
    assert '[PHONE]' in case['diagnosis']

def test_legacy_history_migration_preserves_run_and_audit(tmp_path, monkeypatch):
    legacy_path = tmp_path / 'legacy.sqlite3'
    with sqlite3.connect(legacy_path) as db:
        db.execute('CREATE TABLE workflow_runs(run_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, result_json TEXT NOT NULL)')
        prior = {'run_id':'legacy-run','case_id':'PA-731','status':'awaiting_human_review','created_at':'2025-01-01T00:00:00+00:00','packet':{'document_readiness':'incomplete'}}
        db.execute('INSERT INTO workflow_runs VALUES(?,?,?,?,?)', ('legacy-run','PA-731','awaiting_human_review',prior['created_at'],json.dumps(prior)))
        db.execute('CREATE TABLE audit_events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, event TEXT NOT NULL, created_at TEXT NOT NULL, details_json TEXT NOT NULL)')
        db.execute('INSERT INTO audit_events VALUES(1,?,?,?,?)', ('legacy-run','workflow_completed',prior['created_at'],json.dumps({'case_id':'PA-731'})))
    monkeypatch.setattr(backend, 'OPS_DB', legacy_path)
    backend.initialize_ops_db()
    migrated = client.get('/api/runs/legacy-run')
    assert migrated.status_code == 200
    assert migrated.json()['packet']['document_readiness'] == 'incomplete'
    events = client.get('/api/audit', params={'q':'PA-731'}).json()['events']
    assert any(x['event'] == 'workflow_completed' and x['actor'] == 'System' for x in events)


