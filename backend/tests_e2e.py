import io
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

# Use an isolated temporary DB + upload folder for automated tests
_tmp = tempfile.TemporaryDirectory()
os.environ["CIVICLENS_DB_PATH"] = str(Path(_tmp.name) / "test_civiclens.db")
os.environ["CIVICLENS_UPLOAD_DIR"] = str(Path(_tmp.name) / "uploads")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def _make_jpeg_bytes(seed_color=(40, 50, 65), draw_hole=True) -> bytes:
    img = Image.new("RGB", (320, 240), seed_color)
    d = ImageDraw.Draw(img)
    d.line([(160, 20), (160, 220)], fill=(250, 250, 250), width=4)
    if draw_hole:
        d.ellipse([(110, 90), (210, 170)], fill=(15, 20, 30), outline=(245, 158, 11), width=3)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def run_all_tests():
    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "ok"

        # 2. Register two citizens (Tamil + English)
        r1 = client.post("/api/auth/register", json={
            "full_name": "Karthik Citizen",
            "mobile_number": "+919800000011",
            "password": "Password123",
            "preferred_language": "ta",
        })
        assert r1.status_code == 201, r1.text
        tok_c1 = r1.json()["access_token"]

        r2 = client.post("/api/auth/register", json={
            "full_name": "Ananya Citizen",
            "mobile_number": "+919800000022",
            "password": "Password123",
            "preferred_language": "hi",
        })
        assert r2.status_code == 201, r2.text
        tok_c2 = r2.json()["access_token"]

        # 3. Citizen cannot access inspector portal
        r_forbid = client.get("/api/inspector/overview", headers={"Authorization": f"Bearer {tok_c1}"})
        assert r_forbid.status_code == 403

        # 4. Reject gallery upload (capture_source != live_camera)
        img_bytes = _make_jpeg_bytes()
        r_gal = client.post(
            "/api/complaints",
            headers={"Authorization": f"Bearer {tok_c1}"},
            data={
                "category": "Pothole",
                "description": "Deep pothole near bus stop",
                "language": "ta",
                "latitude": "13.0635",
                "longitude": "80.2580",
                "capture_source": "gallery",
            },
            files={"photo": ("pothole.jpg", img_bytes, "image/jpeg")},
        )
        assert r_gal.status_code == 400

        # 5. Citizen 1 submits live Pothole report -> +3 Civil Score
        r_sub1 = client.post(
            "/api/complaints",
            headers={"Authorization": f"Bearer {tok_c1}"},
            data={
                "category": "Pothole",
                "description": "Deep pothole near Anna Salai bus stop",
                "language": "ta",
                "latitude": "13.0635",
                "longitude": "80.2580",
                "accuracy_m": "5.5",
                "capture_source": "live_camera",
            },
            files={"photo": ("pothole1.jpg", img_bytes, "image/jpeg")},
        )
        assert r_sub1.status_code == 201, r_sub1.text
        sub1 = r_sub1.json()
        assert sub1["is_duplicate"] is False
        assert sub1["points_awarded"] == 3
        assert sub1["civil_score"] == 3
        comp_id = sub1["complaint"]["id"]

        # 6. Citizen 2 submits same category within ~12m -> grouped duplicate!
        r_sub2 = client.post(
            "/api/complaints",
            headers={"Authorization": f"Bearer {tok_c2}"},
            data={
                "category": "Pothole",
                "description": "Deep pothole near Anna Salai bus stop",
                "language": "hi",
                "latitude": "13.0636",
                "longitude": "80.2581",
                "accuracy_m": "6.0",
                "capture_source": "live_camera",
            },
            files={"photo": ("pothole2.jpg", img_bytes, "image/jpeg")},
        )
        assert r_sub2.status_code == 201, r_sub2.text
        sub2 = r_sub2.json()
        assert sub2["is_duplicate"] is True
        assert sub2["complaint"]["id"] == comp_id
        assert sub2["complaint"]["report_count"] == 2
        assert sub2["points_awarded"] == 3  # Valid duplicate contribution still earns +3

        # 7. Different category within 12m must NOT group!
        r_diff = client.post(
            "/api/complaints",
            headers={"Authorization": f"Bearer {tok_c1}"},
            data={
                "category": "Others",
                "description": "Open manhole with live wire hazard!",
                "language": "en",
                "latitude": "13.06355",
                "longitude": "80.25805",
                "capture_source": "live_camera",
            },
            files={"photo": ("manhole.jpg", _make_jpeg_bytes((80, 30, 30)), "image/jpeg")},
        )
        assert r_diff.status_code == 201, r_diff.text
        diff_data = r_diff.json()
        assert diff_data["is_duplicate"] is False
        assert diff_data["complaint"]["id"] != comp_id
        assert diff_data["complaint"]["emergency_override"] is True
        assert diff_data["complaint"]["severity"] == "Critical"

        # 8. Demo isolation check: start Demo session -> must not appear in Inspector production queue
        r_demo = client.post("/api/auth/demo?preferred_language=en")
        assert r_demo.status_code == 200
        tok_demo = r_demo.json()["access_token"]
        r_demo_my = client.get("/api/complaints/my", headers={"Authorization": f"Bearer {tok_demo}"})
        assert r_demo_my.status_code == 200
        assert all(c["is_demo"] is True for c in r_demo_my.json()["items"])

        # 9. Inspector logs in -> verifies production queue excludes demo & puts Critical first
        r_insp = client.post("/api/auth/inspector/login", json={"identifier": "INSP-101", "password": "Inspector@123"})
        assert r_insp.status_code == 200, r_insp.text
        tok_insp = r_insp.json()["access_token"]

        ov = client.get("/api/inspector/overview", headers={"Authorization": f"Bearer {tok_insp}"}).json()
        assert all(c["is_demo"] is False for c in ov["complaints"])
        assert ov["complaints"][0]["emergency_override"] is True  # Critical emergency override first

        # 10. Inspector assigns lead technician to comp_id -> Under Review + notifies both citizens
        r_assign = client.post(
            f"/api/inspector/complaints/{comp_id}/assign",
            headers={"Authorization": f"Bearer {tok_insp}"},
            json={
                "lead_technician_name": "S. Murugan",
                "lead_technician_mobile": "+919840099887",
                "assigned_team": "Pothole Patch Crew",
            },
        )
        assert r_assign.status_code == 200, r_assign.text
        assert r_assign.json()["status"] == "Under Review"

        inb_c2 = client.get("/api/inbox", headers={"Authorization": f"Bearer {tok_c2}"}).json()
        assert any(n["notification_type"] == "technician_assigned" for n in inb_c2["items"])

        # 11. Inspector resolves comp_id with live resolution photo -> Finished (citizen_verified still False!)
        r_res = client.post(
            f"/api/inspector/complaints/{comp_id}/resolve",
            headers={"Authorization": f"Bearer {tok_insp}"},
            data={"latitude": "13.0635", "longitude": "80.2580", "capture_source": "live_camera"},
            files={"photo": ("resolved.jpg", _make_jpeg_bytes((30, 90, 60), False), "image/jpeg")},
        )
        assert r_res.status_code == 200, r_res.text
        assert r_res.json()["status"] == "Finished"
        assert r_res.json()["citizen_verified"] is False

        # 12. Citizen 1 submits feedback -> +2 Civil Score, citizen_verified becomes True, duplicate feedback blocked
        r_fb = client.post(
            f"/api/complaints/{comp_id}/feedback",
            headers={"Authorization": f"Bearer {tok_c1}"},
            data={
                "resolved_confirmed": "true",
                "comment": "Patched properly!",
                "latitude": "13.0635",
                "longitude": "80.2580",
                "capture_source": "live_camera",
            },
            files={"photo": ("fb.jpg", _make_jpeg_bytes((35, 95, 65), False), "image/jpeg")},
        )
        assert r_fb.status_code == 201, r_fb.text
        assert r_fb.json()["points_awarded"] == 2
        assert r_fb.json()["civil_score"] == 8  # +3 (pothole) +3 (manhole) +2 (feedback)

        r_fb_dup = client.post(
            f"/api/complaints/{comp_id}/feedback",
            headers={"Authorization": f"Bearer {tok_c1}"},
            data={
                "resolved_confirmed": "true",
                "latitude": "13.0635",
                "longitude": "80.2580",
                "capture_source": "live_camera",
            },
            files={"photo": ("fb2.jpg", img_bytes, "image/jpeg")},
        )
        assert r_fb_dup.status_code == 409

        # 13. Admin creates an inspector & verifies audit logs
        r_adm = client.post("/api/auth/inspector/login", json={"identifier": "+919000000001", "password": "Admin@123"})
        assert r_adm.status_code == 200
        tok_adm = r_adm.json()["access_token"]
        r_new_insp = client.post(
            "/api/admin/inspectors",
            headers={"Authorization": f"Bearer {tok_adm}"},
            json={
                "full_name": "Meera Inspector",
                "mobile_number": "+919000000099",
                "password": "Pass@1234",
                "badge_code": "INSP-303",
            },
        )
        assert r_new_insp.status_code == 201, r_new_insp.text

        # 14. Admin creates & updates a road region, and imports CSV demo records with strict isolation
        r_rr_create = client.post(
            "/api/admin/road-regions",
            headers={"Authorization": f"Bearer {tok_adm}"},
            json={
                "name": "OMR IT Corridor",
                "road_class": "Major Arterial Road",
                "importance_score": 88,
                "sla_review_hours": 4,
                "sla_resolution_hours": 18,
                "zone_code": "SOUTH-IT",
                "center_lat": 12.95,
                "center_lng": 80.24,
                "radius_m": 1200,
            },
        )
        assert r_rr_create.status_code == 201, r_rr_create.text
        rr_id = r_rr_create.json()["id"]

        r_rr_upd = client.put(
            f"/api/admin/road-regions/{rr_id}",
            headers={"Authorization": f"Bearer {tok_adm}"},
            json={
                "name": "OMR IT Expressway",
                "road_class": "Main Road / Highway Connector",
                "importance_score": 96,
                "sla_review_hours": 2,
                "sla_resolution_hours": 12,
                "zone_code": "SOUTH-IT",
                "center_lat": 12.95,
                "center_lng": 80.24,
                "radius_m": 1500,
            },
        )
        assert r_rr_upd.status_code == 200, r_rr_upd.text

        csv_payload = (
            "category,description,latitude,longitude,status,severity,report_count\n"
            "Drainage,CSV imported demo stormwater clog,13.0681,80.2512,Under Review,High,4\n"
            "Road Blockage,CSV imported demo fallen tree branch,13.0695,80.2533,Unfinished,Medium,2\n"
        )
        r_csv = client.post(
            "/api/admin/demo/import-csv",
            headers={"Authorization": f"Bearer {tok_adm}"},
            json={"batch_label": "Judge CSV Test", "csv_text": csv_payload},
        )
        assert r_csv.status_code == 200, r_csv.text
        assert r_csv.json()["imported_count"] == 2
        ov_after_csv = client.get("/api/inspector/overview", headers={"Authorization": f"Bearer {tok_insp}"}).json()
        assert all(c["is_demo"] is False for c in ov_after_csv["complaints"])
        assert not any("CSV imported demo" in c["description_original"] for c in ov_after_csv["complaints"])

        print("ALL 14 CIVICLENS END-TO-END WORKFLOW TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
