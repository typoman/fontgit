import git
from conftest import *


def test_repo_singelton():
    repo_1 = RepoCache("test_repo")
    repo_2 = RepoCache("test_repo/fonts/font_1.ufo")
    assert repo_1 is repo_2


def test_commit_list_order(sample_repo):
    git_repo = git.Repo("test_repo")
    git_commits = [commit.hexsha for commit in git_repo.iter_commits(all=True)]
    cache_commits = sample_repo.commits
    assert cache_commits == git_commits, "Commits list is not in chronological order"


def test_get_changed_files_paths_by_commit_hash_caching(sample_repo):
    # Tests that get_changed_files_paths_by_commit_hash returns consistent results
    # on subsequent calls for the same commit, demonstrating correct caching.
    commit_with_changes = sample_repo.commits[3]
    first_call_diff = sample_repo.get_changed_files_paths_by_commit_hash(
        commit_with_changes
    )
    second_call_diff = sample_repo.get_changed_files_paths_by_commit_hash(
        commit_with_changes
    )
    assert (
        first_call_diff == second_call_diff
    ), "Cached changes should match initial calculation"
    assert "added" in first_call_diff
    assert len(first_call_diff["added"]) > 0, "Expected added files in this commit"


def test_get_changed_files_paths_by_commit_hash_untracked(sample_repo):
    # Files never added to git must show up as "added" when commit_hash is None.
    # Paths must be relative to the repo root, like every other entry.
    untracked_file_path = os.path.join(sample_repo.root, "new_untracked_file.txt")

    try:
        with open(untracked_file_path, "w") as f:
            f.write("This is an untracked file.")

        changes = sample_repo.get_changed_files_paths_by_commit_hash(None)

        assert "new_untracked_file.txt" in changes["added"]
        assert changes["removed"] == []
        assert changes["modified"] == []
    finally:
        # The test repo is a git submodule and must stay clean.
        if os.path.exists(untracked_file_path):
            os.remove(untracked_file_path)

    assert sample_repo.get_changed_files_paths_by_commit_hash(None)["added"] == []
