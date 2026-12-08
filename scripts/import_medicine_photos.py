import base64
import re
import sys
from pathlib import Path

# Add the project root to Python's import path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from database.mongo_connection import get_database


# =========================================================
# Settings
# =========================================================

PHOTO_FOLDER = (
    PROJECT_ROOT
    / "assets"
    / "medicine_photos"
)

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".gif",
    ".avif",
}


# =========================================================
# Name normalization
# =========================================================

def normalize_name(value: str) -> str:
    """
    Make medicine names and photo filenames comparable.

    Handles differences such as:
        "Paracetamol Syrup 120 mg/5 ml"
        "Paracetamol Syrup 120 mg5 ml"

    and:
        "Vitamin B1 100 mg"
        "Vitamin B1 100 mg.avif"
    """

    value = str(value or "").lower().strip()

    # Remove file extension if present
    value = re.sub(
        r"\.(jpg|jpeg|png|webp|bmp|gif|avif)$",
        "",
        value,
        flags=re.IGNORECASE,
    )

    # Treat slash as a separator
    value = value.replace("/", " ")

    # Treat plus as a separator
    value = value.replace("+", " ")

    # Add spaces between letters and numbers.
    # This allows "mg5" to match "mg 5".
    value = re.sub(r"(?<=[a-z])(?=\d)", " ", value)
    value = re.sub(r"(?<=\d)(?=[a-z])", " ", value)

    # Keep letters and numbers only
    value = re.sub(r"[^a-z0-9]+", " ", value)

    # Remove repeated spaces
    value = re.sub(r"\s+", " ", value).strip()

    return value


# =========================================================
# Find medicine photos
# =========================================================

def get_photo_files() -> list[Path]:
    if not PHOTO_FOLDER.exists():
        print("ERROR: Photo folder does not exist:")
        print(PHOTO_FOLDER)
        return []

    return sorted(
        [
            path
            for path in PHOTO_FOLDER.iterdir()
            if path.is_file()
            and path.suffix.lower() in IMAGE_EXTENSIONS
        ],
        key=lambda path: path.name.lower(),
    )


# =========================================================
# Import photos
# =========================================================

def import_medicine_photos() -> None:
    db = get_database()
    medicines = db["medicines"]

    photo_files = get_photo_files()

    if not photo_files:
        print("No medicine photos found.")
        return

    print("=" * 70)
    print("MEDICINE PHOTO IMPORT")
    print("=" * 70)
    print(f"Photo folder: {PHOTO_FOLDER}")
    print(f"Photos found: {len(photo_files)}")
    print()

    # -----------------------------------------------------
    # Create lookup table from normalized filename
    # -----------------------------------------------------

    photo_lookup = {}

    for photo_path in photo_files:
        key = normalize_name(photo_path.stem)

        if key in photo_lookup:
            print(
                f"WARNING: Duplicate photo name after normalization: "
                f"{photo_path.name}"
            )
        else:
            photo_lookup[key] = photo_path

    # -----------------------------------------------------
    # Get medicines
    # -----------------------------------------------------

    medicine_documents = list(
        medicines.find(
            {},
            {
                "_id": 0,
                "medicine_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "strength": 1,
            },
        ).sort("medicine_id", 1)
    )

    print(f"Medicines found in MongoDB: {len(medicine_documents)}")
    print()

    matched = []
    unmatched = []
    errors = []

    # -----------------------------------------------------
    # Match each medicine with a photo
    # -----------------------------------------------------

    for medicine in medicine_documents:
        medicine_id = medicine.get("medicine_id")
        medicine_code = medicine.get("medicine_code", "")
        medicine_name = medicine.get("medicine_name", "")

        medicine_key = normalize_name(medicine_name)

        photo_path = photo_lookup.get(medicine_key)

        if photo_path is None:
            unmatched.append(
                {
                    "medicine_id": medicine_id,
                    "medicine_code": medicine_code,
                    "medicine_name": medicine_name,
                }
            )

            print(
                f"[NOT FOUND] {medicine_code} - "
                f"{medicine_name}"
            )

            continue

        try:
            # Read image bytes
            image_bytes = photo_path.read_bytes()

            # Convert image to Base64 for MongoDB
            photo_data = base64.b64encode(
                image_bytes
            ).decode("utf-8")

            # Store a project-relative path.
            # This works across different computers/project locations.
            relative_path = (
                Path("assets")
                / "medicine_photos"
                / photo_path.name
            )

            # Update existing medicine document.
            # This does NOT create a new medicine.
            result = medicines.update_one(
                {"medicine_id": medicine_id},
                {
                    "$set": {
                        "photo_path": relative_path.as_posix(),
                        "photo_data": photo_data,
                        "photo_name": photo_path.name,
                    }
                },
            )

            if result.matched_count > 0:
                matched.append(
                    {
                        "medicine_id": medicine_id,
                        "medicine_code": medicine_code,
                        "medicine_name": medicine_name,
                        "photo_name": photo_path.name,
                    }
                )

                print(
                    f"[MATCHED] {medicine_code} - "
                    f"{medicine_name}"
                )
                print(
                    f"          -> {photo_path.name}"
                )
            else:
                errors.append(
                    {
                        "medicine_code": medicine_code,
                        "medicine_name": medicine_name,
                        "error": "Medicine document was not found during update.",
                    }
                )

        except Exception as error:
            errors.append(
                {
                    "medicine_code": medicine_code,
                    "medicine_name": medicine_name,
                    "error": str(error),
                }
            )

            print(
                f"[ERROR] {medicine_code} - "
                f"{medicine_name}: {error}"
            )

    # -----------------------------------------------------
    # Summary
    # -----------------------------------------------------

    print()
    print("=" * 70)
    print("IMPORT COMPLETE")
    print("=" * 70)

    print(f"Photos found:          {len(photo_files)}")
    print(f"Medicines in DB:       {len(medicine_documents)}")
    print(f"Successfully matched:  {len(matched)}")
    print(f"Not matched:           {len(unmatched)}")
    print(f"Errors:                {len(errors)}")

    if unmatched:
        print()
        print("=" * 70)
        print("MEDICINES WITHOUT PHOTOS")
        print("=" * 70)

        for item in unmatched:
            print(
                f"{item['medicine_code']} - "
                f"{item['medicine_name']}"
            )

    if errors:
        print()
        print("=" * 70)
        print("IMPORT ERRORS")
        print("=" * 70)

        for item in errors:
            print(
                f"{item['medicine_code']} - "
                f"{item['medicine_name']}: "
                f"{item['error']}"
            )

    print()
    print("Done.")


# =========================================================
# Run
# =========================================================

if __name__ == "__main__":
    import_medicine_photos()
