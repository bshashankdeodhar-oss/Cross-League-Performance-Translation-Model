"""Isolated PostgreSQL/container integration check; refuses non-test databases."""
import json
import os
import secrets
import uuid
from sqlalchemy.engine import make_url


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    raw = os.environ.get('DATABASE_URL','')
    url = make_url(raw.replace('postgres://','postgresql://',1))
    check(url.get_backend_name() == 'postgresql' and url.database and url.database.endswith('_test'), 'Use a dedicated PostgreSQL database whose name ends in _test')
    check(os.getenv('APP_ENV') == 'test', 'Run this integration check only with APP_ENV=test')
    from scripts.production import initialize
    initialize()
    from db.session import SessionLocal
    from db.models import Club, User, TransferPrediction
    from api.auth import hash_password
    from api.deployment import create_app
    from fastapi.testclient import TestClient
    password = secrets.token_urlsafe(24)
    names = ['probe-'+uuid.uuid4().hex, 'probe-'+uuid.uuid4().hex]
    with SessionLocal() as db:
        for name in names:
            club = Club(name=name); db.add(club); db.flush()
            db.add(User(username=name, club_id=club.club_id, role='viewer', hashed_password=hash_password(password)))
        db.commit()
    with TestClient(create_app(), base_url='https://pilot.example.test') as client:
        check(client.get('/ready').status_code == 200, 'Readiness failed')
        check(client.get('/api/leagues').status_code == 401, 'Anonymous API access was accepted')
        headers = []
        for name in names:
            response = client.post('/api/auth/login', data={'username':name,'password':password})
            check(response.status_code == 200, 'Named login failed')
            headers.append({'Authorization':'Bearer '+response.json()['access_token']})
        payload = {'player':'Florian Wirtz','source_league':'Bundesliga','target_league':'Premier League',
                   'target_team':'Manchester City','source_season':'2023-2024'}
        response = client.post('/api/predict', json=payload, headers=headers[0])
        check(response.status_code == 200, 'Real model prediction failed')
        check(response.json()['model_release_id'], 'Missing model provenance')
        history = client.get('/api/predictions/history',headers=headers[0]).json()
        check(len(history) == 1, 'Audit history was not persisted')
        check(client.get('/api/predictions/history',headers=headers[1]).json() == [], 'Cross-club data leak')
        check(client.get('/').status_code == 200, 'Static UI missing')
        check(client.get('/api/not-a-route').status_code == 404, 'Unknown API path became HTML')
        with SessionLocal() as db:
            row = db.query(TransferPrediction).filter_by(prediction_id=history[0]['prediction_id']).one()
            check(json.loads(row.prediction_payload)['model_release_id'] == response.json()['model_release_id'], 'Stored payload differs')
    print('PostgreSQL migration, seeding, real prediction, audit, static UI, and club-isolation checks passed.')


if __name__ == '__main__':
    main()
