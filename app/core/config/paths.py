from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "static"
PRODUCT_UPLOAD_DIR = STATIC_DIR / "products"
PROFILE_UPLOAD_DIR = STATIC_DIR / "profiles"

PRODUCT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

print("BASE_DIR =", BASE_DIR)
print("PRODUCT_UPLOAD_DIR =", PRODUCT_UPLOAD_DIR)