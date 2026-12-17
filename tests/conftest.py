import pytest

from pipeline.run_pipeline import step_prepare, step_train


@pytest.fixture(scope="session", autouse=True)
def prepared_environment():
    """После чистого клонирования готовит БД и обучает модель."""
    step_prepare()
    step_train()
