import io
import os
import re
import csv
import glob
import subprocess
import tempfile
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import cv2
import numpy as np
import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, request
from insightface.app import FaceAnalysis
from PIL import Image

app = Flask(__name__)

# Initialize InsightFace with the lightweight, fast buffalo_s CPU model
print("Loading InsightFace buffalo_s model...")
face_app = FaceAnalysis(name="buffalo_s", providers=["CPUExecutionProvider"])
face_app.prepare(ctx_id=-1, det_size=(320, 320))
print("InsightFace model loaded successfully.")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")

SOCIAL_DOMAINS = {
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "x.com": "twitter",
    "twitter.com": "twitter",
    "tiktok.com": "tiktok",
    "linkedin.com": "linkedin",
    "pinterest.com": "pinterest",
    "github.com": "github",
    "youtube.com": "youtube",
}


def download_image_as_cv2(url, timeout=6):
    """Downloads an image from a URL and converts it to OpenCV BGR format."""
    try:
        resp = SESSION.get(url, timeout=timeout)
        if resp.status_code != 200:
            return None
        pil_image = Image.open(io.BytesIO(resp.content)).convert("RGB")
        img_np = np.array(pil_image)
        # Convert RGB to BGR for OpenCV / InsightFace
        return cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def get_largest_face_embedding(img_bgr):
    """Detects faces in an image and extracts the normalized 512-d vector for the largest face."""
    if img_bgr is None:
        return None
    faces = face_app.get(img_bgr)
    if not faces:
        return None
    # If multiple faces, pick the one with the largest bounding box area
    largest_face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
    embedding = largest_face.embedding
    norm = np.linalg.norm(embedding)
    if norm == 0:
        return None
    return embedding / norm


def compare_candidate(candidate_url, source_embedding):
    """Downloads candidate thumbnail, extracts face embedding, and returns similarity score."""
    cand_img = download_image_as_cv2(candidate_url, timeout=5)
    cand_embedding = get_largest_face_embedding(cand_img)

    if cand_embedding is None:
        return {
            "thumbnail_url": candidate_url,
            "face_detected": False,
            "similarity_score": 0.0,
            "tier": "none",
        }

    # Cosine similarity between normalized vectors
    cos_sim = float(np.dot(source_embedding, cand_embedding))
    percentage = round(max(0.0, min(100.0, cos_sim * 100)), 1)

    if percentage >= 82.0:
        tier = "high"
    elif percentage >= 68.0:
        tier = "medium"
    else:
        tier = "low"

    return {
        "thumbnail_url": candidate_url,
        "face_detected": True,
        "similarity_score": percentage,
        "tier": tier,
    }


@app.route("/", methods=["GET"])
def health_check():
    return jsonify({"status": "healthy", "service": "mirrorly-worker", "biometrics": True})


# ==========================================
# 1. BIOMETRIC FACIAL RECOGNITION ENDPOINT
# ==========================================
@app.route("/verify-face", methods=["POST"])
def verify_face():
    """
    Accepts:
    {
      "source_image_url": "https://...",
      "candidate_urls": ["https://thumb1.jpg", "https://thumb2.jpg", ...]
    }
    """
    data = request.get_json(silent=True) or {}
    source_url = data.get("source_image_url")
    candidate_urls = data.get("candidate_urls", [])

    if not source_url:
        return jsonify({"error": "source_image_url is required"}), 400

    # 1. Download and extract embedding from the source uploaded photo
    source_img = download_image_as_cv2(source_url, timeout=10)
    source_embedding = get_largest_face_embedding(source_img)

    if source_embedding is None:
        return jsonify({
            "face_detected": False,
            "error": "No face could be identified in the uploaded image.",
            "matches": []
        }), 200

    # 2. Process candidate thumbnails concurrently (up to 5 threads)
    results = []
    # Cap candidate processing to 30 thumbnails per request to preserve CPU
    candidates_to_process = candidate_urls[:30]

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(compare_candidate, url, source_embedding): url
            for url in candidates_to_process
        }
        for future in as_completed(futures):
            try:
                res = future.result()
                results.append(res)
            except Exception:
                pass

    # Sort descending by biometric similarity percentage
    results.sort(key=lambda m: m["similarity_score"], reverse=True)

    return jsonify({
        "face_detected": True,
        "total_processed": len(results),
        "matches": results,
    })


# =========================================
# 2. SHERLOCK DOSSIER ENRICHMENT ENDPOINT
# ==========================================
@app.route("/enrich", methods=["POST"])
def enrich():
    """
    Accepts:
    { "urls": ["https://site1.com", "https://site2.com"] }
    Returns scraped emails, usernames, and claimed social profiles.
    """
    data = request.get_json(silent=True) or {}
    urls = data.get("urls", [])

    emails = set()
    usernames = set()

    for url in urls[:10]:
        try:
            resp = SESSION.get(url, timeout=6)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for match in EMAIL_REGEX.findall(resp.text):
                    if not match.endswith((".png", ".jpg", ".jpeg", ".svg")):
                        emails.add(match.lower())

                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    for domain in SOCIAL_DOMAINS:
                        if domain in href:
                            parsed = urllib.parse.urlparse(href)
                            parts = [p for p in parsed.path.strip("/").split("/") if p]
                            if parts:
                                cand = parts[0].replace("@", "")
                                if 3 <= len(cand) <= 30 and re.match(r"^[a-zA-Z0-9_.+]+$", cand):
                                    usernames.add(cand)
        except Exception:
            continue

    social_profiles = []
    # Query Sherlock for up to 2 unique usernames to stay within timeout
    for uname in list(usernames)[:2]:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, f"{uname}.csv")
            try:
                subprocess.run(
                    ["sherlock", uname, "--folderoutput", tmpdir, "--csv", "--timeout", "5"],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                )
                if os.path.exists(csv_path):
                    with open(csv_path, "r", encoding="utf-8", errors="ignore") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            if row.get("response_status") == "Claimed":
                                social_profiles.append({
                                    "platform": row.get("site_name", "Unknown"),
                                    "username": uname,
                                    "url": row.get("site_url_user", ""),
                                    "status": "claimed",
                                })
            except Exception:
                pass

    return jsonify({
        "emails": sorted(list(emails)),
        "usernames": sorted(list(usernames)),
        "social_profiles": social_profiles,
        "warnings": [],
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)