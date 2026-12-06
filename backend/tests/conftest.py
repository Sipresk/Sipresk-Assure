import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.seed import seed


@pytest.fixture()
def client(tmp_path):
    dbmod.init_engine(f"sqlite:///{tmp_path / 'test.db'}")
    seed(reset=True)
    from app.main import app
    with TestClient(app) as c:
        yield c


def H(user: str) -> dict:
    return {"X-User": user}
