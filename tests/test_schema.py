from pathlib import Path

import yaml
from sqlalchemy import create_engine, inspect

from backend.models import Base


def test_schema():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables)
    Base.metadata.drop_all(engine)


def test_compose():
    config = yaml.safe_load(Path("docker-compose.yml").read_text())
    assert config["networks"]["internal"]["internal"]
    assert config["services"]["worker"]["read_only"]
