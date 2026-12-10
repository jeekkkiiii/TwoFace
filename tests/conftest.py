import pytest

from twoface import config

SAMPLE = '''# my settings
[streamer]
name = "Sam"

[claude]
api_key = "sk-x"

[obs]
password = "pw"

[chat]
speed = "normal"
'''


@pytest.fixture
def cfg_file(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(SAMPLE, "utf-8")
    cfg, _ = config.load(str(path))
    return cfg, path


@pytest.fixture
def cfg(cfg_file):
    return cfg_file[0]
