import pytest
from fontGit.utils import RepoCache
from fontGit import FontGit
import os

# Work inside this folder, so the tests behave the same no matter where pytest
# was started from. Relative test paths like 'test_repo' resolve inside tests/.
os.chdir(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def sample_repo():
    r = RepoCache("test_repo")
    yield r


@pytest.fixture
def test_repo_font_1():
    f = FontGit.open_at_commit("test_repo/fonts/font_1.ufo")
    yield f
