from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "static"
PRODUCT_UPLOAD_DIR = STATIC_DIR / "products"
PROFILE_UPLOAD_DIR = STATIC_DIR / "profiles"
VENDOR_QR_UPLOAD_DIR = STATIC_DIR / "vendor-qr"

PRODUCT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
VENDOR_QR_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
