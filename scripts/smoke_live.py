"""Live Uvicorn TCP E2E smoke test for Medilo Test Kit."""

import argparse
import os
import socket
import sys
import tempfile
import threading
import time
import uuid

import httpx
import uvicorn

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config import Config
import utils.auth_helper as auth_helper
import utils.session_store as session_store


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(client: httpx.Client, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            res = client.get("/health")
            if res.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.15)
    raise RuntimeError("Live Uvicorn smoke server did not become healthy in time.")


def run_smoke(live_cloud: bool = False) -> int:
    with tempfile.TemporaryDirectory(prefix="medilo_smoke_", ignore_cleanup_errors=True) as tmp_dir:
        db_path = os.path.join(tmp_dir, "smoke.db")
        upload_dir = os.path.join(tmp_dir, "uploads")
        os.makedirs(upload_dir, exist_ok=True)

        session_store.DB_PATH = db_path
        auth_helper.DB_PATH = db_path
        Config.DB_PATH = db_path
        Config.UPLOAD_FOLDER = upload_dir
        session_store.init_db()

        import app as medilo_app

        port = _pick_free_port()
        config = uvicorn.Config(medilo_app.app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        base_url = f"http://127.0.0.1:{port}"
        try:
            with httpx.Client(base_url=base_url, timeout=20.0) as client:
                _wait_ready(client)

                # 1. Core & PWA routes
                assert client.get("/health").json()["status"] == "ok"
                assert client.get("/api/health").json()["status"] == "ok"
                assert client.get("/manifest.webmanifest").status_code == 200
                assert client.get("/sw.js").status_code == 200
                html = client.get("/", headers={"Accept": "text/html"})
                assert html.status_code == 200 and "<html" in html.text.lower()

                # 2. Auth lifecycle
                uname = f"smoke_{uuid.uuid4().hex[:6]}"
                reg = client.post("/auth/register", json={"username": uname, "password": "Password123", "displayName": "Smoke User"})
                assert reg.status_code == 200
                headers = {"Authorization": f"Bearer {reg.json()['token']}"}
                assert client.get("/auth/me", headers=headers).status_code == 200

                # 3. Demo report, translation, sources
                demo = client.post("/demo-report", json={"language": "en"}, headers=headers)
                assert demo.status_code == 200
                demo_id = demo.json()["reportId"]
                assert client.get(f"/report/{demo_id}/sources", headers=headers).status_code == 200
                assert client.post("/translate-report", json={"reportId": demo_id, "language": "hi"}, headers=headers).status_code == 200

                # 4. Real digital PDF upload (localOnly + redactPii unless --live-cloud)
                pdf_path = os.path.join(ROOT_DIR, "sample_test_reports", "01_Arvind_Verma_Lab_Report_Digital.pdf")
                with open(pdf_path, "rb") as f:
                    up = client.post(
                        "/upload",
                        headers=headers,
                        files={"file": ("01_Arvind_Verma_Lab_Report_Digital.pdf", f.read(), "application/pdf")},
                        data={
                            "language": "en",
                            "redactPii": "false" if live_cloud else "true",
                            "localOnly": "false" if live_cloud else "true",
                        },
                    )
                assert up.status_code == 200
                up_id = up.json()["reportId"]
                for _ in range(40):
                    st = client.get(f"/status/{up_id}", headers=headers).json()
                    if st.get("ready"):
                        break
                    time.sleep(0.25)
                rep = client.get(f"/report/{up_id}", headers=headers)
                assert rep.status_code == 200 and rep.json()["ready"] is True

                # 5. Real DICOM upload
                dcm_path = os.path.join(ROOT_DIR, "sample_test_reports", "05_Chest_XRay_Sample.dcm")
                with open(dcm_path, "rb") as f:
                    dcm_up = client.post(
                        "/upload",
                        headers=headers,
                        files={"file": ("05_Chest_XRay_Sample.dcm", f.read(), "application/dicom")},
                        data={"language": "en", "localOnly": "false" if live_cloud else "true"},
                    )
                assert dcm_up.status_code == 200
                dcm_id = dcm_up.json()["reportId"]
                for _ in range(40):
                    st = client.get(f"/status/{dcm_id}", headers=headers).json()
                    if st.get("ready"):
                        break
                    time.sleep(0.25)
                assert client.get(f"/report/{dcm_id}", headers=headers).json()["data"]["report_type"] == "imaging"

                # 6. Trends & Comparison across demo + uploaded lab report
                trends = client.get("/trends", headers=headers)
                assert trends.status_code == 200 and trends.json()["reportCount"] >= 2
                cmp_res = client.get(f"/compare-reports?currentId={up_id}&previousId={demo_id}&language=en", headers=headers)
                assert cmp_res.status_code == 200

                # 7. Cleanup
                assert client.delete(f"/report/{demo_id}", headers=headers).status_code == 200
                assert client.delete(f"/report/{up_id}", headers=headers).status_code == 200
                assert client.delete(f"/report/{dcm_id}", headers=headers).status_code == 200

                print(f"[PASS] Live Uvicorn smoke suite succeeded on {base_url} (live_cloud={live_cloud}).")
                return 0
        finally:
            server.should_exit = True
            thread.join(timeout=5.0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-cloud", action="store_true", help="Allow live cloud AI calls during smoke test.")
    args = parser.parse_args()
    raise SystemExit(run_smoke(live_cloud=args.live_cloud))
