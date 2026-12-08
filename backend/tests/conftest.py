import os, shutil, tempfile, sys
from pathlib import Path
TMP = tempfile.mkdtemp(prefix="aias_test_")
os.environ.update(AIAS_STORAGE=TMP, AIAS_LLM="off", AIAS_GPU_BACKEND="local", AIAS_POLL_SECONDS="0.2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient

@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c: yield c
    shutil.rmtree(TMP, ignore_errors=True)

@pytest.fixture(scope="session")
def auth(client):
    r = client.post("/api/auth/register", json={"email": "t@example.com", "password": "secret1", "name": "Test"}); assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}
