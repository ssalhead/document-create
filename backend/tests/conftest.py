import os
import pytest
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

# Set test database before importing app
os.environ["DATABASE_URL"] = "sqlite:///./test_report_generator.db"

from app.main import app
from app.db import Base, get_db
from app.models import User

TEST_DB_URL = "sqlite:///./test_report_generator.db"
engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="function")
def db():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    # Create default user
    if not session.query(User).filter(User.id == 1).first():
        session.add(User(id=1, email="test@example.com", name="Test User"))
        session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def sample_data():
    return {
        "report_title": "2024년 3분기 영업 보고서",
        "date": "2024-09-30",
        "author": "홍길동",
        "department": "영업부",
        "summary": "3분기 매출 목표 달성률 105%를 기록하였습니다.",
        "conclusion": "전년 대비 15% 성장을 달성하여 연간 목표 달성이 가능할 것으로 전망됩니다.",
        "sections": [
            {"title": "매출 현황", "content": "총 매출 150억원을 달성하였습니다."},
            {"title": "주요 성과", "content": "신규 고객 50건을 확보하였습니다."},
        ],
        "tables": {
            "부서별 실적": [
                {"부서": "영업1팀", "목표": "50억", "실적": "53억", "달성률": "106%"},
                {"부서": "영업2팀", "목표": "45억", "실적": "47억", "달성률": "104%"},
                {"부서": "영업3팀", "목표": "55억", "실적": "50억", "달성률": "91%"},
            ]
        },
    }


@pytest.fixture
def template_dir(tmp_path):
    return tmp_path / "templates"
