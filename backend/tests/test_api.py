"""Tests for API endpoints."""
import json
import io
import pytest


class TestSourcesAPI:
    def test_create_source(self, client):
        response = client.post("/api/sources", json={
            "name": "Test DB",
            "description": "Test database source",
            "source_type": "sql_database",
            "config": {"connection_string": "sqlite:///test.db", "query": "SELECT 1"},
        })
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test DB"
        assert data["source_type"] == "sql_database"

    def test_list_sources(self, client):
        # Create a source first
        client.post("/api/sources", json={
            "name": "Source 1",
            "source_type": "rest_api",
            "config": {"url": "https://api.example.com/data"},
        })
        response = client.get("/api/sources")
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1

    def test_upload_file_source(self, client):
        csv_content = "name,value\nAlice,100\nBob,200"
        response = client.post(
            "/api/sources/upload",
            data={"name": "Test CSV", "description": "A test CSV file"},
            files={"file": ("test.csv", io.BytesIO(csv_content.encode()), "text/csv")},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["source_type"] == "file_upload"
        assert data["file_path"] is not None

    def test_delete_source(self, client):
        resp = client.post("/api/sources", json={
            "name": "To Delete",
            "source_type": "rest_api",
            "config": {},
        })
        source_id = resp.json()["id"]
        del_resp = client.delete(f"/api/sources/{source_id}")
        assert del_resp.status_code == 204

    def test_update_source(self, client):
        resp = client.post("/api/sources", json={
            "name": "Original",
            "source_type": "rest_api",
            "config": {"url": "https://old.example.com"},
        })
        source_id = resp.json()["id"]
        update_resp = client.put(f"/api/sources/{source_id}", json={
            "name": "Updated Name",
        })
        assert update_resp.status_code == 200
        assert update_resp.json()["name"] == "Updated Name"


class TestTemplatesAPI:
    def test_upload_template(self, client, tmp_path):
        from docx import Document
        doc = Document()
        doc.add_paragraph("{{ title }}")
        docx_path = tmp_path / "test_template.docx"
        doc.save(str(docx_path))

        with open(docx_path, "rb") as f:
            response = client.post(
                "/api/templates",
                data={"name": "Test Template", "description": "A test"},
                files={"file": ("template.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
        assert response.status_code == 201
        data = response.json()
        assert data["format"] == "docx"
        assert data["name"] == "Test Template"

    def test_list_templates(self, client, tmp_path):
        from docx import Document
        doc = Document()
        doc.add_paragraph("test")
        docx_path = tmp_path / "t.docx"
        doc.save(str(docx_path))

        with open(docx_path, "rb") as f:
            client.post(
                "/api/templates",
                data={"name": "Template 1"},
                files={"file": ("t.docx", f, "application/octet-stream")},
            )

        resp = client.get("/api/templates")
        assert resp.status_code == 200
        assert len(resp.json()) >= 1


class TestReportsAPI:
    def _setup_template(self, client, tmp_path):
        from docx import Document
        doc = Document()
        doc.add_paragraph("{{ report_title }}")
        docx_path = tmp_path / "report_template.docx"
        doc.save(str(docx_path))

        with open(docx_path, "rb") as f:
            resp = client.post(
                "/api/templates",
                data={"name": "Report Template"},
                files={"file": ("template.docx", f, "application/octet-stream")},
            )
        return resp.json()["id"]

    def test_create_report(self, client, tmp_path):
        template_id = self._setup_template(client, tmp_path)
        response = client.post("/api/reports", json={
            "name": "Test Report",
            "template_id": template_id,
            "source_ids": [],
            "data_mapping": {
                "static": {"report_title": "테스트 보고서"}
            },
        })
        assert response.status_code == 201
        data = response.json()
        assert data["status"] in ("completed", "pending")

    def test_list_reports(self, client, tmp_path):
        template_id = self._setup_template(client, tmp_path)
        client.post("/api/reports", json={
            "name": "Report 1",
            "template_id": template_id,
            "data_mapping": {"static": {"report_title": "Test"}},
        })
        resp = client.get("/api/reports")
        assert resp.status_code == 200
        assert resp.json()["total"] >= 1

    def test_download_completed_report(self, client, tmp_path):
        template_id = self._setup_template(client, tmp_path)
        create_resp = client.post("/api/reports", json={
            "name": "Download Test",
            "template_id": template_id,
            "data_mapping": {"static": {"report_title": "다운로드 테스트"}},
        })
        report_id = create_resp.json()["id"]

        # Check status
        status_resp = client.get(f"/api/reports/{report_id}")
        if status_resp.json()["status"] == "completed":
            dl_resp = client.get(f"/api/reports/{report_id}/download")
            assert dl_resp.status_code == 200
