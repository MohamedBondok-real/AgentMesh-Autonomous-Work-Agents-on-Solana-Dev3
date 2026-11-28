from fastapi.testclient import TestClient
from app.main import app
def test_health():
    response=TestClient(app).get("/api/health")
    assert response.status_code==200
    assert response.json()["status"]=="ok"
def test_task_validation():
    response=TestClient(app).post("/api/tasks",json={"title":"x","description":"short"})
    assert response.status_code==422
