"""Обучение классификатора интентов (путь В: небольшая sklearn-модель)."""
import hashlib
import json
import os
from pathlib import Path

import joblib
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parent.parent
TRAIN_PATH = ROOT / "data" / "intent_train.csv"
MODEL_DIR = ROOT / "artifacts" / "model"
MODEL_PATH = Path(os.getenv("MODEL_PATH", str(MODEL_DIR / "model.joblib")))
META_PATH = MODEL_PATH.parent / "model_meta.json"

SEED = 42
CLASSIFIER_PARAMS = {
    "max_iter": 1000,
    "C": 5.0,
    "random_state": SEED,
}
VECTORIZER_PARAMS = {
    "ngram_range": (1, 2),
    "lowercase": True,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_training_data(train_path: Path = TRAIN_PATH):
    texts, labels = [], []
    with open(train_path, encoding="utf-8") as f:
        header = f.readline()
        assert header.strip() == "text,intent", header
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            text, intent = line.rsplit(",", 1)
            texts.append(text)
            labels.append(intent)
    return texts, labels


def build_pipeline() -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(**VECTORIZER_PARAMS)),
        ("clf", LogisticRegression(**CLASSIFIER_PARAMS)),
    ])


def train_model(train_path: Path = TRAIN_PATH, model_path: Path = MODEL_PATH) -> dict:
    texts, labels = load_training_data(train_path)
    model = build_pipeline()
    model.fit(texts, labels)
    train_accuracy = float(model.score(texts, labels))

    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path)

    model_sha = sha256(model_path)
    train_data_sha = sha256(train_path)
    # Семантическая версия модели: не зависит от нестабильной сериализации joblib
    semantic = json.dumps({
        "train_data_sha": train_data_sha,
        "vectorizer": VECTORIZER_PARAMS,
        "classifier": CLASSIFIER_PARAMS,
        "seed": SEED,
        "sklearn_version": sklearn.__version__,
    }, sort_keys=True, default=str)
    semantic_sha = hashlib.sha256(semantic.encode("utf-8")).hexdigest()
    meta = {
        "model_version": f"candidate-v2-{semantic_sha[:8]}",
        "model_sha": model_sha,
        "model_path": str(model_path),
        "train_data": str(train_path.relative_to(ROOT)),
        "train_data_sha": train_data_sha,
        "train_rows": len(texts),
        "classes": sorted(set(labels)),
        "seed": SEED,
        "vectorizer": "tfidf(ngram_range=(1,2), lowercase=True)",
        "classifier": "LogisticRegression(max_iter=1000, C=5.0, random_state=42)",
        "sklearn_version": sklearn.__version__,
        "train_accuracy": train_accuracy,
    }
    meta_path = model_path.parent / "model_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(os.environ.get("GITHUB_ENV", os.devnull), "a", encoding="utf-8") as env_file:
        env_file.write(f"MODEL_VERSION={meta['model_version']}\n")
    print(f"[train] {meta['model_version']} rows={len(texts)} train_accuracy={train_accuracy:.3f} -> {model_path}")
    return meta


if __name__ == "__main__":
    train_model()
