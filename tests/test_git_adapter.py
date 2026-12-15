"""Tests for Git adapter (git:// URI scheme).

Tests cover:
- Repository overview
- Branch/commit exploration
- File inspection at refs
- File history
- File blame
- Error handling
"""

import os
import sys
import tempfile
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch, PropertyMock
import pytest

# Check if pygit2 is available
try:
    import pygit2
    PYGIT2_AVAILABLE = True
except ImportError:
    PYGIT2_AVAILABLE = False

from reveal.adapters.git import GitAdapter

# BACK-1149: component-layer test -- single adapter in isolation (network/db calls mocked), no subprocess/CLI/MCP
pytestmark = pytest.mark.component


@pytest.fixture
def git_repo(tmp_path):
    """Create a test git repository with history."""
    if not PYGIT2_AVAILABLE:
        pytest.skip("pygit2 not available")

    repo_path = tmp_path / "test_repo"
    repo_path.mkdir()

    # Initialize repository
    repo = pygit2.init_repository(str(repo_path))

    # Configure signature for commits
    signature = pygit2.Signature("Test User", "test@example.com")

    # Create initial commit
    file1 = repo_path / "README.md"
    file1.write_text("# Test Repository\n\nInitial content\n")

    index = repo.index
    index.add("README.md")
    index.write()
    tree = index.write_tree()

    # Create initial commit on refs/heads/master (HEAD doesn't exist yet)
    repo.create_commit(
        "refs/heads/master",
        signature,
        signature,
        "Initial commit",
        tree,
        []
    )

    # Set HEAD to point to master
    repo.set_head("refs/heads/master")

    # Create second commit
    file2 = repo_path / "src" / "main.py"
    file2.parent.mkdir()
    file2.write_text("def main():\n    print('Hello, World!')\n")

    index.add("src/main.py")
    index.write()
    tree = index.write_tree()

    repo.create_commit(
        "HEAD",
        signature,
        signature,
        "Add main.py",
        tree,
        [repo.head.target]
    )

    # Create third commit (modify README)
    file1.write_text("# Test Repository\n\nUpdated content\n")

    index.add("README.md")
    index.write()
    tree = index.write_tree()

    repo.create_commit(
        "HEAD",
        signature,
        signature,
        "Update README",
        tree,
        [repo.head.target]
    )

    # Create a branch
    branch_ref = repo.branches.create("feature", repo.head.peel())

    # Create a tag
    tag_target = repo.head.peel()
    repo.create_tag("v1.0.0", tag_target.id, pygit2.GIT_OBJECT_COMMIT,
                    signature, "Version 1.0.0")

    yield repo_path

    # Cleanup
    shutil.rmtree(repo_path, ignore_errors=True)


@pytest.fixture
def git_repo_py_history(tmp_path):
    """Git repo with a Python file whose elements have distinct commit histories.

    Commit 1 – "Add calc.py with add()": creates add() only.
    Commit 2 – "Add subtract() to calc.py": appends subtract(); add() body unchanged.
    Commit 3 – "Improve add() with comment": inserts a comment inside add();
                subtract() body unchanged.

    This lets integration tests verify that ?element=add returns 2 commits (1, 3)
    and ?element=subtract returns 1 commit (2).
    """
    if not PYGIT2_AVAILABLE:
        pytest.skip("pygit2 not available")

    repo_path = tmp_path / "py_hist_repo"
    repo_path.mkdir()
    repo = pygit2.init_repository(str(repo_path))
    sig = pygit2.Signature("Test User", "test@example.com")
    calc = repo_path / "calc.py"
    idx = repo.index

    # Commit 1: add() only (2 lines)
    calc.write_text("def add(a, b):\n    return a + b\n")
    idx.add("calc.py")
    idx.write()
    tree = idx.write_tree()
    repo.create_commit("refs/heads/master", sig, sig, "Add calc.py with add()", tree, [])
    repo.set_head("refs/heads/master")

    # Commit 2: append subtract() — add() body is identical
    calc.write_text(
        "def add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return a - b\n"
    )
    idx.add("calc.py")
    idx.write()
    tree = idx.write_tree()
    repo.create_commit("HEAD", sig, sig, "Add subtract() to calc.py", tree, [repo.head.target])

    # Commit 3: insert a comment inside add() — subtract() body unchanged
    calc.write_text(
        "def add(a, b):\n    # improved\n    return a + b\n\n\ndef subtract(a, b):\n    return a - b\n"
    )
    idx.add("calc.py")
    idx.write()
    tree = idx.write_tree()
    repo.create_commit("HEAD", sig, sig, "Improve add() with comment", tree, [repo.head.target])

    yield repo_path
    shutil.rmtree(repo_path, ignore_errors=True)


class TestGitAdapterBasics:
    """Test basic git adapter functionality."""

    def test_adapter_without_pygit2(self):
        """Test error message when pygit2 is not available."""
        # Mock PYGIT2_AVAILABLE to False to test the error case
        with patch('reveal.adapters.git.adapter.PYGIT2_AVAILABLE', False):
            adapter = GitAdapter(path='.')
            with pytest.raises(ImportError) as exc_info:
                adapter.get_structure()

            assert 'pip install "reveal-cli[git]"' in str(exc_info.value)

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_adapter_with_invalid_path(self, tmp_path):
        """Test error handling for invalid repository path.

        BACK-1210: 'not a git repository' is a NotApplicableError (a fact
        about the target, not a failure) -- distinct from ValueError,
        which 'Failed to open' (a genuine corrupt-repo error) still is.
        BACK-2533: a path that does not exist at all, outside every repository,
        is a MissingResourceError (an invalid resource, exit 2), not that decline.
        """
        from reveal.errors import MissingResourceError, NotApplicableError
        with pytest.raises(NotApplicableError, match='Not a git repository'):
            GitAdapter(path=str(tmp_path)).get_structure()
        with pytest.raises(MissingResourceError, match='Path not found'):
            GitAdapter(path='/nonexistent/path').get_structure()

    def test_not_a_git_repo_raises_not_applicable_error(self, tmp_path):
        """BACK-1210: a plain (non-git) directory is a not-applicable
        target -- a DD finding, not a crash -- so it must raise
        NotApplicableError specifically, not a bare ValueError."""
        from reveal.errors import NotApplicableError
        adapter = GitAdapter(path=str(tmp_path))
        with pytest.raises(NotApplicableError, match="Not a git repository"):
            adapter.get_structure()

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_adapter_registration(self):
        """Test that git adapter is properly registered."""
        from reveal.adapters.base import get_adapter_class

        adapter_class = get_adapter_class('git')
        assert adapter_class is not None
        assert adapter_class == GitAdapter

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_help(self):
        """Test help documentation."""
        help_info = GitAdapter.get_help()

        assert help_info is not None
        assert help_info['name'] == 'git'
        assert 'description' in help_info
        assert 'examples' in help_info
        assert len(help_info['examples']) > 0
        assert 'query_parameters' in help_info


class TestRepositoryOverview:
    """Test repository overview functionality."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_repository_overview(self, git_repo):
        """Test basic repository overview."""
        adapter = GitAdapter(path=str(git_repo))
        structure = adapter.get_structure()

        assert structure['type'] == 'git_repository'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'directory'
        assert 'source' in structure
        assert 'head' in structure
        assert 'branches' in structure
        assert 'tags' in structure
        assert 'commits' in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_head_info(self, git_repo):
        """Test HEAD information."""
        adapter = GitAdapter(path=str(git_repo))
        structure = adapter.get_structure()

        head = structure['head']
        assert head['branch'] == 'master' or head['branch'] == 'main'
        assert head['commit'] is not None
        assert not head['detached']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_branches_list(self, git_repo):
        """Test branches listing."""
        adapter = GitAdapter(path=str(git_repo))
        structure = adapter.get_structure()

        branches = structure['branches']
        assert branches['count'] >= 1  # At least master/main
        assert len(branches['recent']) >= 1

        # Check branch structure
        branch = branches['recent'][0]
        assert 'name' in branch
        assert 'commit' in branch
        assert 'author' in branch
        assert 'date' in branch

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_tags_list(self, git_repo):
        """Test tags listing."""
        adapter = GitAdapter(path=str(git_repo))
        structure = adapter.get_structure()

        tags = structure['tags']
        assert tags['count'] >= 1  # We created v1.0.0
        assert len(tags['recent']) >= 1

        # Check if v1.0.0 is present
        tag_names = [t['name'] for t in tags['recent']]
        assert 'v1.0.0' in tag_names

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_recent_commits(self, git_repo):
        """Test recent commits listing."""
        adapter = GitAdapter(path=str(git_repo))
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        assert len(commits) >= 3  # We made 3 commits

        # Check commit structure
        commit = commits[0]
        assert 'hash' in commit
        assert 'author' in commit
        assert 'date' in commit
        assert 'message' in commit


class TestRefExploration:
    """Test ref (branch/commit/tag) exploration."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_explore_commit(self, git_repo):
        """Test exploring a specific commit."""
        # First get the HEAD commit hash
        adapter = GitAdapter(path=str(git_repo))
        overview = adapter.get_structure()
        commit_hash = overview['head']['commit']

        # Now explore that commit
        adapter = GitAdapter(path=str(git_repo), ref=commit_hash)
        structure = adapter.get_structure()

        assert structure['type'] == 'git_ref'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'directory'
        assert structure['ref'] == commit_hash
        assert 'commit' in structure
        assert 'history' in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_explore_branch(self, git_repo):
        """Test exploring a branch."""
        adapter = GitAdapter(path=str(git_repo), ref='feature')
        structure = adapter.get_structure()

        assert structure['type'] == 'git_ref'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'directory'
        assert structure['ref'] == 'feature'
        assert 'commit' in structure
        assert 'history' in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_explore_tag(self, git_repo):
        """Test exploring a tag."""
        adapter = GitAdapter(path=str(git_repo), ref='v1.0.0')
        structure = adapter.get_structure()

        assert structure['type'] == 'git_ref'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'directory'
        assert structure['ref'] == 'v1.0.0'
        assert 'commit' in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_invalid_ref(self, git_repo):
        """Test error handling for invalid ref."""
        from reveal.errors import MissingResourceError
        adapter = GitAdapter(path=str(git_repo), ref='nonexistent')
        with pytest.raises(MissingResourceError) as exc_info:  # exit 2 (BACK-2545)
            adapter.get_structure()

        assert "Cannot resolve ref: nonexistent" in str(exc_info.value)


class TestFileInspection:
    """Test file inspection at specific refs."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_file_at_ref(self, git_repo):
        """Test getting file structure at a ref (default behaviour)."""
        adapter = GitAdapter(path=str(git_repo), ref='HEAD', subpath='README.md')
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_structure'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'file'
        assert structure['path'] == 'README.md'
        assert 'structure' in structure
        assert 'commit_info' in structure
        assert 'content' not in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_file_at_ref_raw(self, git_repo):
        """Test ?raw=1 returns file contents instead of structure."""
        adapter = GitAdapter(path=str(git_repo), ref='HEAD', subpath='README.md',
                             query={'raw': '1'})
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file'
        assert structure['contract_version'] == '1.1'
        assert 'content' in structure
        assert 'Updated content' in structure['content']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_file_at_tag(self, git_repo):
        """Test getting file structure at a tag."""
        adapter = GitAdapter(path=str(git_repo), ref='v1.0.0', subpath='README.md')
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_structure'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'file'
        assert structure['path'] == 'README.md'
        assert 'structure' in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_file_at_ref_has_commit_info(self, git_repo):
        """File structure result includes commit metadata."""
        adapter = GitAdapter(path=str(git_repo), ref='HEAD', subpath='README.md')
        structure = adapter.get_structure()

        ci = structure['commit_info']
        assert 'hash' in ci
        assert 'author' in ci
        assert 'date' in ci
        assert 'message' in ci

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_file_diff(self, git_repo):
        """?type=diff returns a commit diff for the file."""
        # Get a non-HEAD commit that touched README.md
        import pygit2
        repo = pygit2.Repository(str(git_repo))
        head = repo.head.peel(pygit2.Commit)
        ref = str(head.id)

        adapter = GitAdapter(path=str(git_repo), ref=ref, subpath='README.md',
                             query={'type': 'diff'})
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_diff'
        assert structure['contract_version'] == '1.1'
        assert structure['path'] == 'README.md'
        assert 'diff_text' in structure
        assert 'commit_info' in structure
        ci = structure['commit_info']
        assert 'hash' in ci and 'author' in ci and 'message' in ci

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_not_found(self, git_repo):
        """Test error handling for nonexistent file."""
        adapter = GitAdapter(path=str(git_repo), ref='HEAD', subpath='nonexistent.txt')
        with pytest.raises(ValueError) as exc_info:
            adapter.get_structure()

        assert "File not found" in str(exc_info.value) or "not found" in str(exc_info.value).lower()

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_not_found_distinct_from_file_not_found(self, git_repo):
        """Ref-resolution failures must not be misreported as file-not-found

        (BACK-619 follow-up): get_file_at_ref previously caught ref-resolution
        and path-lookup errors in one except block, so a bad ref surfaced as
        the same generic "File not found" message as a bad path — masking the
        real failure during the original no-repro investigation.
        """
        adapter = GitAdapter(path=str(git_repo), ref='nonexistent-ref', subpath='README.md')
        with pytest.raises(ValueError) as exc_info:
            adapter.get_structure()

        message = str(exc_info.value)
        assert "Cannot resolve ref" in message
        assert "File not found" not in message


class TestFileHistory:
    """Test file history functionality."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_history(self, git_repo):
        """Test getting file commit history."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_history'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'file'
        assert structure['path'] == 'README.md'
        assert 'commits' in structure
        assert len(structure['commits']) >= 2  # README was in 2 commits

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_history_with_limit(self, git_repo):
        """Test file history with limit."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'limit': '1'}
        )
        structure = adapter.get_structure()

        assert len(structure['commits']) == 1


class TestDirectoryHistory:
    """BACK-1225: a directory subpath used to fall through to the file-content
    branch and fail with 'git:// expects a file path, not a directory' -- the
    subpath dispatch only recognized 'history' by exact string match, so
    overview://'s 'log' query type (and any directory target) never reached
    the file/directory history logic at all. git_repo's 'src/' directory was
    touched by exactly one of its three commits ('Add main.py')."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_directory_history_returns_only_commits_touching_it(self, git_repo):
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='src',
            query={'type': 'history'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_directory_history'
        assert structure['source_type'] == 'directory'
        assert structure['path'] == 'src'
        messages = [c['message'] for c in structure['commits']]
        assert messages == ['Add main.py']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_type_log_is_an_alias_for_history_on_a_directory(self, git_repo):
        """The exact query overview.py's _run_git_log sends for a subdirectory
        overview:// target."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='src',
            query={'type': 'log'}
        )
        structure = adapter.get_structure()  # must not raise

        assert structure['type'] == 'git_directory_history'
        messages = [c['message'] for c in structure['commits']]
        assert messages == ['Add main.py']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_subpath_unaffected_by_directory_dispatch(self, git_repo):
        """A file target must still be labeled/handled as a file, not swept
        into the new directory branch by the is_dir check."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'log'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_history'
        assert structure['source_type'] == 'file'


class TestShallowCloneWarning:
    """BACK-1177: shallow-clone detection was only wired into get_ownership()
    and get_file_blame() (BACK-1128) — every other history-derived query
    (ref structure, ref timeline, file history, file timeline) silently
    reported a truncated view as if it were the repo's complete history.
    """

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_structure_flags_shallow_clone(self, git_repo):
        adapter = GitAdapter(path=str(git_repo), ref='feature')
        with patch.object(pygit2.Repository, 'is_shallow', new_callable=PropertyMock, return_value=True):
            structure = adapter.get_structure()
        assert structure['type'] == 'git_ref'
        assert structure['shallow_clone'] is True

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_structure_not_flagged_on_normal_clone(self, git_repo):
        adapter = GitAdapter(path=str(git_repo), ref='feature')
        structure = adapter.get_structure()
        assert 'shallow_clone' not in structure

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_timeline_flags_shallow_clone(self, git_repo):
        adapter = GitAdapter(path=str(git_repo), query={'type': 'history', 'bucket': 'month'})
        with patch.object(pygit2.Repository, 'is_shallow', new_callable=PropertyMock, return_value=True):
            structure = adapter.get_structure()
        assert structure['type'] == 'git_timeline'
        assert structure['shallow_clone'] is True

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_history_flags_shallow_clone(self, git_repo):
        adapter = GitAdapter(path=str(git_repo), subpath='README.md', query={'type': 'history'})
        with patch.object(pygit2.Repository, 'is_shallow', new_callable=PropertyMock, return_value=True):
            structure = adapter.get_structure()
        assert structure['type'] == 'git_file_history'
        assert structure['shallow_clone'] is True

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_timeline_flags_shallow_clone(self, git_repo):
        adapter = GitAdapter(
            path=str(git_repo), subpath='README.md',
            query={'type': 'history', 'bucket': 'month'},
        )
        with patch.object(pygit2.Repository, 'is_shallow', new_callable=PropertyMock, return_value=True):
            structure = adapter.get_structure()
        assert structure['type'] == 'git_timeline'
        assert structure['shallow_clone'] is True

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_structure_renders_shallow_warning_in_text(self, git_repo, capsys):
        from reveal.adapters.git.renderer import GitRenderer
        adapter = GitAdapter(path=str(git_repo), ref='feature')
        with patch.object(pygit2.Repository, 'is_shallow', new_callable=PropertyMock, return_value=True):
            structure = adapter.get_structure()
        GitRenderer.render_structure(structure, format='text')
        out = capsys.readouterr().out
        assert 'Shallow clone detected' in out


class TestFileBlame:
    """Test file blame functionality."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_blame(self, git_repo):
        """Test getting file blame."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_blame'
        assert structure['contract_version'] == '1.1'
        assert structure['source_type'] == 'file'
        assert structure['path'] == 'README.md'
        assert 'hunks' in structure
        assert len(structure['hunks']) > 0

        # Check hunk structure
        hunk = structure['hunks'][0]
        assert 'lines' in hunk
        assert 'commit' in hunk
        assert 'author' in hunk['commit']
        assert 'date' in hunk['commit']


class TestGetElement:
    """Test get_element functionality."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_element_commit(self, git_repo):
        """Test getting a commit element."""
        # Get commit hash from overview
        adapter = GitAdapter(path=str(git_repo))
        overview = adapter.get_structure()
        commit_hash = overview['commits']['recent'][0]['hash']

        # Get element
        element = adapter.get_element(commit_hash)

        assert element is not None
        assert element['hash'] == commit_hash
        assert 'author' in element
        assert 'message' in element

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_element_file(self, git_repo):
        """Test getting a file element returns structural view."""
        adapter = GitAdapter(path=str(git_repo), ref='HEAD')
        element = adapter.get_element('README.md')

        assert element is not None
        assert element['type'] == 'git_file_structure'
        assert element['path'] == 'README.md'


class TestMetadata:
    """Test metadata functionality."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_get_metadata(self, git_repo):
        """Test getting adapter metadata."""
        adapter = GitAdapter(path=str(git_repo))
        metadata = adapter.get_metadata()

        assert metadata['type'] == 'git_repository'
        assert metadata['adapter'] == 'git'
        assert 'path' in metadata


class TestEdgeCases:
    """Test edge cases and error conditions."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_empty_repository(self, tmp_path):
        """Test handling of empty repository."""
        repo_path = tmp_path / "empty_repo"
        repo_path.mkdir()
        pygit2.init_repository(str(repo_path))

        adapter = GitAdapter(path=str(repo_path))
        structure = adapter.get_structure()

        assert structure['type'] == 'git_repository'
        assert structure['contract_version'] == '1.1'
        assert structure['stats']['is_empty']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_bare_repository(self, tmp_path):
        """Test handling of bare repository."""
        repo_path = tmp_path / "bare_repo"
        repo_path.mkdir()
        pygit2.init_repository(str(repo_path), bare=True)

        adapter = GitAdapter(path=str(repo_path))
        structure = adapter.get_structure()

        assert structure['type'] == 'git_repository'
        assert structure['contract_version'] == '1.1'
        assert structure['stats']['is_bare']


class TestCommitFiltering:
    """Test commit filtering functionality."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_by_author(self, git_repo):
        """Test filtering commits by author name."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'author': 'Test User'}
        )
        structure = adapter.get_structure()

        # All commits should be by "Test User"
        assert structure['type'] == 'git_repository'
        commits = structure['commits']['recent']
        assert len(commits) >= 3  # We made 3 commits with Test User
        for commit in commits:
            assert commit['author'] == 'Test User'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_by_author_case_insensitive(self, git_repo):
        """Test filtering commits by author name (case-insensitive)."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'author': 'test user'}  # lowercase
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        assert len(commits) >= 3  # Should still match "Test User"
        for commit in commits:
            assert commit['author'] == 'Test User'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_by_author_partial_match(self, git_repo):
        """Test filtering commits by partial author name (regex)."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'author~': 'Test'}  # Regex match
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        assert len(commits) >= 3
        for commit in commits:
            assert 'Test' in commit['author'] or 'test' in commit['author'].lower()

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_by_email(self, git_repo):
        """Test filtering commits by email."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'email': 'test@example.com'}
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        assert len(commits) >= 3
        for commit in commits:
            assert commit['email'] == 'test@example.com'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_by_message(self, git_repo):
        """Test filtering commits by message."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'message~': 'README'}  # Regex match for commits with README
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        # Should find "Update README" (only commit with README in message)
        assert len(commits) == 1
        assert 'README' in commits[0]['message']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_by_message_exact(self, git_repo):
        """Test filtering commits by exact message."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'message': 'Add main.py'}
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        assert len(commits) == 1
        assert commits[0]['message'] == 'Add main.py'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_no_matches(self, git_repo):
        """Test filtering with no matching commits."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'author': 'Nonexistent User'}
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        assert len(commits) == 0

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_multiple_criteria(self, git_repo):
        """Test filtering with multiple criteria (AND logic)."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={
                'author': 'Test User',
                'message~': 'README'
            }
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        # Should match commits by "Test User" with "README" in message
        assert len(commits) == 1
        for commit in commits:
            assert commit['author'] == 'Test User'
            assert 'README' in commit['message']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_file_history(self, git_repo):
        """Test filtering in file history."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={
                'type': 'history',
                'message~': 'Update'
            }
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_history'
        commits = structure['commits']
        # Should only include commits with "Update" in message
        assert len(commits) == 1
        assert 'Update' in commits[0]['message']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_query_param_overrides_starting_ref(self, git_repo):
        """?ref= query param should set the starting ref (alias for @ref in URI)."""
        # Get the second commit (one step before HEAD)
        repo = pygit2.Repository(str(git_repo))
        all_commits = list(repo.walk(repo.head.target, pygit2.GIT_SORT_TIME))
        second_commit_hash = str(all_commits[1].id)  # one step before HEAD

        adapter = GitAdapter(
            path=str(git_repo),
            query={'type': 'history', 'ref': second_commit_hash}
        )
        structure = adapter.get_structure()

        # Should start from the second commit, not HEAD
        assert structure['type'] == 'git_ref'
        assert structure['commit']['full_hash'] == second_commit_hash
        # History from second commit should be shorter than from HEAD
        full_adapter = GitAdapter(path=str(git_repo), query={'type': 'history'})
        full_structure = full_adapter.get_structure()
        assert len(structure['history']) < len(full_structure['history'])

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ref_query_param_tag(self, git_repo):
        """?ref= query param should accept tag names."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'type': 'history', 'ref': 'v1.0.0'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_ref'
        assert structure['ref'] == 'v1.0.0'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_applied_flag_set_when_filters_present(self, git_repo):
        """filter_applied should be True when query filters are used."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'type': 'history', 'author': 'Nonexistent'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_ref'
        assert structure['filter_applied'] is True
        assert structure['history'] == []

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_applied_flag_not_set_without_filters(self, git_repo):
        """filter_applied should be False when no query filters are used."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'type': 'history'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_ref'
        assert structure['filter_applied'] is False

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_filter_preserves_default_limit(self, git_repo):
        """Test that filtering works with default limit."""
        # Create more commits (more than the default limit of 10)
        repo = pygit2.Repository(str(git_repo))
        signature = pygit2.Signature("Test User", "test@example.com")

        # Add 12 more commits (we already have 3, so total will be 15)
        for i in range(12):
            file1 = Path(git_repo) / "README.md"
            file1.write_text(f"# Test Repository\n\nUpdate {i}\n")
            index = repo.index
            index.add("README.md")
            index.write()
            tree = index.write_tree()
            repo.create_commit(
                "HEAD",
                signature,
                signature,
                f"Update {i}",
                tree,
                [repo.head.target]
            )

        # Filter - should get default limit of 10
        adapter = GitAdapter(
            path=str(git_repo),
            query={'author': 'Test User'}
        )
        structure = adapter.get_structure()

        commits = structure['commits']['recent']
        # Should respect default limit of 10
        assert len(commits) == 10
        for commit in commits:
            assert commit['author'] == 'Test User'


class TestGitAdapterBugFixes:
    """Regression tests for git adapter bugs fixed in session digital-vault-0321."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_blame_cwd_nested_inside_repo(self, git_repo, tmp_path, monkeypatch):
        """Blame should work when CWD is a subdirectory of the git repo root.

        Bug: pygit2 requires repo-root-relative paths but subpath was CWD-relative.
        When CWD == src/ (inside the repo), 'main.py' was passed to pygit2 instead
        of 'src/main.py', causing a KeyError in the tree lookup.
        """
        # The fixture already created src/main.py inside git_repo.
        # Change CWD to the src/ subdirectory — this simulates the bug scenario.
        src_dir = git_repo / "src"
        monkeypatch.chdir(src_dir)

        # Adapter sees path='.' (CWD = src/) and subpath='main.py'.
        # Without the fix: git_subpath = 'main.py' → pygit2 can't find it in repo tree.
        # With the fix: git_subpath = 'src/main.py' (repo-root-relative).
        adapter = GitAdapter(
            path='.',
            subpath='main.py',
            query={'type': 'blame'}
        )
        structure = adapter.get_structure()

        assert structure['type'] == 'git_file_blame'
        assert structure['path'] == 'src/main.py'
        assert len(structure['hunks']) > 0

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_blame_element_percentage_uses_element_span(self, git_repo):
        """Element blame % should use element line span, not total file lines.

        Bug: _render_file_blame_summary used result['lines'] (total file lines) as
        denominator for element blame. A sole author of a 3-line function in a 10-line
        file showed 30% instead of 100%.
        """
        from io import StringIO
        from reveal.adapters.git.renderer import GitRenderer

        # Craft a blame result that would expose the bug:
        # - file has 10 total lines
        # - element spans lines 1-3 (3 lines)
        # - one author owns all 3 lines in the element
        # Bug: 3/10 = 30.0%; correct: 3/3 = 100.0%
        result = {
            'type': 'git_file_blame',
            'path': 'src/main.py',
            'lines': 10,
            'hunks': [
                {
                    'lines': {'start': 1, 'count': 3},
                    'commit': {
                        'hash': 'abc1234',
                        'author': 'Test User',
                        'email': 'test@example.com',
                        'date': '2026-01-01 00:00:00',
                        'message': 'Add main function',
                    },
                }
            ],
            'element': {
                'name': 'main',
                'line_start': 1,
                'line_end': 3,
            },
            'file_content': ['def main():', "    print('Hello')", '', '', '', '', '', '', '', ''],
            'detail': False,
            'ref': 'HEAD',
            'commit': 'abc1234',
            'contract_version': '1.0',
            'source_type': 'file',
            'source': 'src/main.py@HEAD',
        }

        old_stdout = sys.stdout
        sys.stdout = captured = StringIO()
        GitRenderer.render_structure(result, format='text')
        sys.stdout = old_stdout
        output = captured.getvalue()

        # With the fix, sole author of all 3 element lines = 100.0%
        assert '100.0%' in output
        # Bug value (3/10) would show 30.0% — must not appear
        assert '30.0%' not in output

    def test_blame_element_percentage_clips_oversized_hunk(self, git_repo):
        """Element blame % should clip oversized hunks to the element span.

        Bug: when a blame hunk spans more lines than the element (e.g. a mass
        line-ending normalization commit owns 344 lines but the element is 27),
        the numerator was the full hunk size → 344/27 = 1274.1%. The fix clips
        the hunk count to its intersection with the element range.
        """
        from io import StringIO
        from reveal.adapters.git.renderer import GitRenderer

        # Element spans lines 10-12 (3 lines).
        # Hunk spans lines 1-100 (100 lines) — a mass-formatting commit.
        # _apply_element_blame_filter clips the intersection to 3 lines.
        # Correct: 3/3 = 100.0%. Bug (no clipping): 100/3 = 3333.3%.
        result = {
            'type': 'git_file_blame',
            'path': 'src/utils.py',
            'lines': 100,
            'hunks': [
                {
                    'lines': {'start': 1, 'count': 100},
                    'clipped_lines': 3,  # set by _apply_element_blame_filter
                    'commit': {
                        'hash': 'def5678',
                        'author': 'Format Bot',
                        'email': 'bot@example.com',
                        'date': '2025-05-01 00:00:00',
                        'message': 'Normalize line endings',
                    },
                }
            ],
            'element': {
                'name': 'helper',
                'line_start': 10,
                'line_end': 12,
            },
            'file_content': ['line'] * 100,
            'detail': False,
            'ref': 'HEAD',
            'commit': 'def5678',
            'contract_version': '1.0',
            'source_type': 'file',
            'source': 'src/utils.py@HEAD',
        }

        old_stdout = sys.stdout
        sys.stdout = captured = StringIO()
        GitRenderer.render_structure(result, format='text')
        sys.stdout = old_stdout
        output = captured.getvalue()

        assert '100.0%' in output
        assert '3333' not in output

    def test_dotslash_uri_form_parses_to_subpath(self):
        """'./path/file.py' URI form should set subpath, not be treated as repo root.

        Bug: './src/main.py' was not handled, falling through to the bare-path branch
        which set path='./src/main.py' and subpath=None — routing to repo overview
        instead of file blame.
        """
        from reveal.adapters.git.adapter import GitAdapter
        parsed = GitAdapter._parse_resource_string('./src/main.py?type=blame')

        assert parsed['path'] == '.'
        assert parsed['subpath'] == 'src/main.py'
        assert parsed['query'] == {'type': 'blame'}

    def test_dotslash_root_still_means_repo_overview(self):
        """'.' and './' should still route to repo overview (path='.', subpath=None)."""
        from reveal.adapters.git.adapter import GitAdapter

        for resource in ('.', './'):
            parsed = GitAdapter._parse_resource_string(resource)
            assert parsed['path'] == resource
            assert parsed['subpath'] is None

    def test_absolute_file_path_splits_into_repo_dir_and_subpath(self):
        """BACK-417: an absolute path to a *file* must become repo-dir + subpath,
        not path=<file>/subpath=None which silently routes to a repo overview
        (and cascades into a bogus diff:// showing every function removed)."""
        from reveal.adapters.git.adapter import GitAdapter
        # This test file itself is a real absolute file path.
        abs_file = os.path.abspath(__file__)
        parsed = GitAdapter._parse_resource_string(f'{abs_file}@HEAD')
        assert parsed['subpath'] == abs_file
        assert parsed['path'] == os.path.dirname(abs_file)
        assert parsed['ref'] == 'HEAD'

    def test_absolute_work_tree_root_still_means_repo_overview(self, git_repo):
        """The absolute work-tree root must still route to a repo overview."""
        from reveal.adapters.git.adapter import GitAdapter
        parsed = GitAdapter._parse_resource_string(str(git_repo))
        assert parsed['path'] == str(git_repo)
        assert parsed['subpath'] is None

    def test_absolute_subdirectory_is_a_root_relative_subpath(self, git_repo):
        """BACK-1690: an absolute directory below the root is that directory, not the repo."""
        from reveal.adapters.git.adapter import GitAdapter
        parsed = GitAdapter._parse_resource_string(str(git_repo / 'src'))
        assert os.path.realpath(parsed['path']) == os.path.realpath(git_repo)
        assert parsed['subpath'] == 'src'


class TestApplyElementBlameFilter(unittest.TestCase):
    """Unit tests for _apply_element_blame_filter clipped_lines computation."""

    def _get_range_func(self, el_start, el_end):
        return lambda name, path, subpath: {'line': el_start, 'line_end': el_end}

    def _make_hunk(self, start, count):
        return {
            'lines': {'start': start, 'count': count},
            'commit': {'hash': 'abc', 'author': 'A', 'date': '2026-01-01', 'message': 'msg'},
        }

    def test_hunk_exactly_matches_element(self):
        from reveal.adapters.git.files import _apply_element_blame_filter
        hunk = self._make_hunk(5, 3)  # lines 5-7
        _, filtered = _apply_element_blame_filter(
            'func', [hunk], 'repo', 'f.py', self._get_range_func(5, 7)
        )
        assert filtered[0]['clipped_lines'] == 3

    def test_hunk_larger_than_element(self):
        from reveal.adapters.git.files import _apply_element_blame_filter
        hunk = self._make_hunk(1, 100)  # lines 1-100
        _, filtered = _apply_element_blame_filter(
            'func', [hunk], 'repo', 'f.py', self._get_range_func(10, 12)
        )
        assert filtered[0]['clipped_lines'] == 3  # only lines 10-12 are in the element

    def test_hunk_partially_overlaps_start(self):
        from reveal.adapters.git.files import _apply_element_blame_filter
        hunk = self._make_hunk(8, 5)  # lines 8-12; element is 10-15
        _, filtered = _apply_element_blame_filter(
            'func', [hunk], 'repo', 'f.py', self._get_range_func(10, 15)
        )
        assert filtered[0]['clipped_lines'] == 3  # overlap: lines 10-12

    def test_hunk_partially_overlaps_end(self):
        from reveal.adapters.git.files import _apply_element_blame_filter
        hunk = self._make_hunk(13, 5)  # lines 13-17; element is 10-15
        _, filtered = _apply_element_blame_filter(
            'func', [hunk], 'repo', 'f.py', self._get_range_func(10, 15)
        )
        assert filtered[0]['clipped_lines'] == 3  # overlap: lines 13-15

    def test_hunk_outside_element_excluded(self):
        from reveal.adapters.git.files import _apply_element_blame_filter
        hunk = self._make_hunk(20, 5)  # lines 20-24; element is 10-12
        _, filtered = _apply_element_blame_filter(
            'func', [hunk], 'repo', 'f.py', self._get_range_func(10, 12)
        )
        assert filtered == []


class TestFilterIgnoredHunks(unittest.TestCase):
    """Tests for GIT-6: ?ignore= noise-commit blame suppression."""

    def _make_hunk(self, h_hash, lines_count, message='msg'):
        return {
            'lines': {'start': 1, 'count': lines_count},
            'commit': {'hash': h_hash, 'author': 'A', 'email': 'a@b', 'date': '2026-01-01', 'message': message},
        }

    def test_no_ignore_returns_all_hunks(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunks = [self._make_hunk('abc1234', 10), self._make_hunk('def5678', 5)]
        kept, ignored = _filter_ignored_hunks(hunks, [])
        assert kept == hunks
        assert ignored == []

    def test_exact_hash_match_removes_hunk(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunks = [self._make_hunk('abc1234', 10), self._make_hunk('def5678', 5)]
        kept, ignored = _filter_ignored_hunks(hunks, ['abc1234'])
        assert len(kept) == 1
        assert kept[0]['commit']['hash'] == 'def5678'
        assert len(ignored) == 1
        assert ignored[0]['hash'] == 'abc1234'
        assert ignored[0]['lines'] == 10

    def test_prefix_match_removes_hunk(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunks = [self._make_hunk('abc1234', 7)]
        kept, ignored = _filter_ignored_hunks(hunks, ['abc'])
        assert kept == []
        assert ignored[0]['hash'] == 'abc1234'

    def test_multiple_hunks_same_commit_collapsed_in_summary(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunks = [self._make_hunk('abc1234', 10), self._make_hunk('abc1234', 15)]
        kept, ignored = _filter_ignored_hunks(hunks, ['abc1234'])
        assert kept == []
        assert len(ignored) == 1
        assert ignored[0]['lines'] == 25

    def test_clipped_lines_used_when_present(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunk = {**self._make_hunk('abc1234', 100), 'clipped_lines': 12}
        _, ignored = _filter_ignored_hunks([hunk], ['abc1234'])
        assert ignored[0]['lines'] == 12

    def test_unmatched_sha_not_removed(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunks = [self._make_hunk('abc1234', 10), self._make_hunk('xyz9999', 5)]
        kept, ignored = _filter_ignored_hunks(hunks, ['zzz0000'])
        assert len(kept) == 2
        assert ignored == []

    def test_ignore_summary_includes_message(self):
        from reveal.adapters.git.files import _filter_ignored_hunks
        hunks = [self._make_hunk('abc1234', 10, 'Normalize line endings')]
        _, ignored = _filter_ignored_hunks(hunks, ['abc1234'])
        assert ignored[0]['message'] == 'Normalize line endings'


class TestCommitTouchesElement(unittest.TestCase):
    """Unit tests for GIT-5: commit_touches_element using a real git_repo fixture."""

    def test_touches_element_returns_false_when_file_unchanged(self, git_repo=None):
        """If commit_touches_file is False, commit_touches_element must also be False."""
        from unittest.mock import MagicMock, patch
        from reveal.adapters.git.files import commit_touches_element

        repo = MagicMock()
        commit = MagicMock()
        commit.parents = [MagicMock()]

        with patch('reveal.adapters.git.files.commit_touches_file', return_value=False):
            result = commit_touches_element(repo, commit, 'foo.py', 'my_func')

        assert result is False

    def test_touches_element_true_when_content_differs(self):
        from unittest.mock import MagicMock, patch
        from reveal.adapters.git.files import commit_touches_element

        repo = MagicMock()
        commit = MagicMock()
        parent = MagicMock()
        commit.parents = [parent]

        with patch('reveal.adapters.git.files.commit_touches_file', return_value=True), \
             patch('reveal.adapters.git.files._get_element_content_at_commit',
                   side_effect=lambda repo, c, path, name: 'v1' if c is commit else 'v0'):
            result = commit_touches_element(repo, commit, 'foo.py', 'my_func')

        assert result is True

    def test_touches_element_false_when_content_same(self):
        from unittest.mock import MagicMock, patch
        from reveal.adapters.git.files import commit_touches_element

        repo = MagicMock()
        commit = MagicMock()
        parent = MagicMock()
        commit.parents = [parent]

        with patch('reveal.adapters.git.files.commit_touches_file', return_value=True), \
             patch('reveal.adapters.git.files._get_element_content_at_commit',
                   return_value='same content'):
            result = commit_touches_element(repo, commit, 'foo.py', 'my_func')

        assert result is False

    def test_touches_element_true_for_initial_commit(self):
        from unittest.mock import MagicMock, patch
        from reveal.adapters.git.files import commit_touches_element

        repo = MagicMock()
        commit = MagicMock()
        commit.parents = []

        with patch('reveal.adapters.git.files.commit_touches_file', return_value=True), \
             patch('reveal.adapters.git.files._get_element_content_at_commit',
                   return_value='def my_func(): pass'):
            result = commit_touches_element(repo, commit, 'foo.py', 'my_func')

        assert result is True

    def test_touches_element_false_when_element_missing_at_commit(self):
        from unittest.mock import MagicMock, patch
        from reveal.adapters.git.files import commit_touches_element

        repo = MagicMock()
        commit = MagicMock()
        commit.parents = [MagicMock()]

        with patch('reveal.adapters.git.files.commit_touches_file', return_value=True), \
             patch('reveal.adapters.git.files._get_element_content_at_commit',
                   return_value=None):
            result = commit_touches_element(repo, commit, 'foo.py', 'my_func')

        assert result is False


class TestGitAdapterSchema(unittest.TestCase):
    """Test schema generation for AI agent integration."""

    def test_get_schema(self):
        """Should return machine-readable schema."""
        schema = GitAdapter.get_schema()

        self.assertIsNotNone(schema)
        self.assertEqual(schema['adapter'], 'git')
        self.assertIn('description', schema)
        self.assertIn('uri_syntax', schema)
        self.assertIn('git://', schema['uri_syntax'])

    def test_schema_query_params(self):
        """Schema should document query parameters."""
        schema = GitAdapter.get_schema()

        self.assertIn('query_params', schema)
        query_params = schema['query_params']

        # The commit filter fields, declared once with the where control that reads them (BACK-2616)
        fields = schema['filter_fields']
        for field in ('author', 'email', 'message', 'hash', 'date', 'timestamp', 'content'):
            self.assertIn(field, fields)
        self.assertEqual(set(fields), set(next(spec for spec in GitAdapter.PARAM_SPECS if spec.name == 'where').fields))

        # view selects history/blame; type is its legacy word (D20, BACK-2616), not a parameter of its own
        self.assertNotIn('type', query_params)
        view_param = query_params['view']
        self.assertIn('type', view_param['aliases'])
        self.assertIn('history', view_param['choices'])
        self.assertIn('blame', view_param['choices'])

    def test_schema_cli_flags(self):
        """Schema should document CLI flags."""
        schema = GitAdapter.get_schema()

        self.assertIn('cli_flags', schema)
        self.assertIsInstance(schema['cli_flags'], list)

    def test_schema_output_types(self):
        """Schema should define output types."""
        schema = GitAdapter.get_schema()

        self.assertIn('output_types', schema)
        self.assertTrue(len(schema['output_types']) >= 1)

        # Should have repository output type
        output_types = [ot['type'] for ot in schema['output_types']]
        self.assertIn('git_repository', output_types)

    def test_schema_examples(self):
        """Schema should include usage examples."""
        schema = GitAdapter.get_schema()

        self.assertIn('example_queries', schema)
        self.assertTrue(len(schema['example_queries']) >= 5)

        # Examples should have required fields
        for example in schema['example_queries']:
            self.assertIn('uri', example)
            self.assertIn('description', example)

    def test_schema_batch_support(self):
        """Schema should indicate batch support status."""
        schema = GitAdapter.get_schema()

        self.assertIn('supports_batch', schema)
        self.assertIn('supports_advanced', schema)


class TestGitRenderer(unittest.TestCase):
    """Test renderer output formatting."""

    @pytest.fixture(autouse=True)
    def setup(self, git_repo):
        """Set up test fixtures."""
        self.git_repo = git_repo

    def test_renderer_repository_overview(self):
        """Renderer should format repository overview correctly."""
        from reveal.adapters.git.adapter import GitRenderer
        from io import StringIO

        adapter = GitAdapter(path=str(self.git_repo))
        result = adapter.get_structure()

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        GitRenderer.render_structure(result, format='text')

        sys.stdout = old_stdout
        output = captured_output.getvalue()

        # Should contain key sections
        self.assertIn('Repository:', output)
        self.assertIn('HEAD:', output)
        self.assertIn('Branches:', output)
        self.assertIn('Recent Commits:', output)

    def test_renderer_json_format(self):
        """Renderer should support JSON output."""
        import json
        from reveal.adapters.git.adapter import GitRenderer
        from io import StringIO

        adapter = GitAdapter(path=str(self.git_repo))
        result = adapter.get_structure()

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        GitRenderer.render_structure(result, format='json')

        sys.stdout = old_stdout
        output = captured_output.getvalue()

        # Should be valid JSON
        parsed = json.loads(output)
        self.assertIn('type', parsed)
        self.assertEqual(parsed['type'], 'git_repository')

    def test_renderer_file_history(self):
        """Renderer should format file history correctly."""
        from reveal.adapters.git.adapter import GitRenderer
        from io import StringIO

        adapter = GitAdapter(
            path=str(self.git_repo),
            subpath='README.md',  # a path history touched: one it never did exits 2 (BACK-2616 Q8)
            query={'type': 'history'}
        )
        result = adapter.get_structure()

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        GitRenderer.render_structure(result, format='text')

        sys.stdout = old_stdout
        output = captured_output.getvalue()

        # Should contain file history info
        self.assertIn('File History:', output)
        self.assertIn('README.md', output)

    def test_renderer_empty_history_with_filter_shows_hint(self):
        """When history is empty and a filter was applied, renderer shows a helpful hint."""
        from reveal.adapters.git.renderer import GitRenderer
        from io import StringIO

        result = {
            'type': 'git_ref',
            'ref': 'HEAD',
            'commit': {
                'full_hash': 'abc1234',
                'author': 'Test User',
                'email': 'test@example.com',
                'date': '2026-01-01 00:00:00',
                'full_message': 'test commit\n',
            },
            'history': [],
            'filter_applied': True,
        }

        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()
        GitRenderer.render_structure(result, format='text')
        sys.stdout = old_stdout
        output = captured_output.getvalue()

        self.assertIn('no commits matched filter', output)
        self.assertIn('~=', output)

    def test_renderer_empty_history_without_filter_shows_no_hint(self):
        """When history is empty and no filter was applied, renderer shows (no commits)."""
        from reveal.adapters.git.renderer import GitRenderer
        from io import StringIO

        result = {
            'type': 'git_ref',
            'ref': 'HEAD',
            'commit': {
                'full_hash': 'abc1234',
                'author': 'Test User',
                'email': 'test@example.com',
                'date': '2026-01-01 00:00:00',
                'full_message': 'test commit\n',
            },
            'history': [],
            'filter_applied': False,
        }

        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()
        GitRenderer.render_structure(result, format='text')
        sys.stdout = old_stdout
        output = captured_output.getvalue()

        self.assertIn('(no commits)', output)
        self.assertNotIn('~=', output)


# ---------------------------------------------------------------------------
# GIT-5: _get_element_content_at_commit — blob I/O + analyzer extraction
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestGetElementContentAtCommit:
    """Tests for _get_element_content_at_commit: the blob→tempfile→analyzer pipeline."""

    def test_returns_function_text_from_head_commit(self, git_repo_py_history):
        from reveal.adapters.git.files import _get_element_content_at_commit
        repo = pygit2.Repository(str(git_repo_py_history))
        head = repo.head.peel(pygit2.Commit)
        content = _get_element_content_at_commit(repo, head, 'calc.py', 'add')
        assert content is not None
        assert 'def add' in content
        assert 'return a + b' in content

    def test_returns_none_for_element_not_in_file(self, git_repo_py_history):
        from reveal.adapters.git.files import _get_element_content_at_commit
        repo = pygit2.Repository(str(git_repo_py_history))
        head = repo.head.peel(pygit2.Commit)
        assert _get_element_content_at_commit(repo, head, 'calc.py', 'nonexistent_func') is None

    def test_returns_none_for_file_not_in_tree(self, git_repo_py_history):
        from reveal.adapters.git.files import _get_element_content_at_commit
        repo = pygit2.Repository(str(git_repo_py_history))
        head = repo.head.peel(pygit2.Commit)
        assert _get_element_content_at_commit(repo, head, 'no_such.py', 'add') is None

    def test_element_content_differs_between_commits_that_changed_it(self, git_repo_py_history):
        """add() at commit3 has extra comment line; commit1 does not — must differ."""
        from reveal.adapters.git.files import _get_element_content_at_commit
        repo = pygit2.Repository(str(git_repo_py_history))
        # Walk newest-first: [commit3, commit2, commit1]
        commits = list(repo.walk(repo.head.target, pygit2.GIT_SORT_TIME))
        commit3 = commits[0]   # "Improve add() with comment"
        commit1 = commits[2]   # "Add calc.py with add()"
        at_head = _get_element_content_at_commit(repo, commit3, 'calc.py', 'add')
        at_first = _get_element_content_at_commit(repo, commit1, 'calc.py', 'add')
        assert at_head is not None and at_first is not None
        assert at_head != at_first

    def test_element_content_identical_when_commit_did_not_touch_it(self, git_repo_py_history):
        """add() at commit2 and commit1 should have identical content."""
        from reveal.adapters.git.files import _get_element_content_at_commit
        repo = pygit2.Repository(str(git_repo_py_history))
        commits = list(repo.walk(repo.head.target, pygit2.GIT_SORT_TIME))
        commit2 = commits[1]   # "Add subtract()"
        commit1 = commits[2]   # "Add calc.py with add()"
        at_commit2 = _get_element_content_at_commit(repo, commit2, 'calc.py', 'add')
        at_commit1 = _get_element_content_at_commit(repo, commit1, 'calc.py', 'add')
        assert at_commit2 is not None and at_commit1 is not None
        assert at_commit2 == at_commit1


# ---------------------------------------------------------------------------
# GIT-5 integration: ?type=history&element= through full GitAdapter stack
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestElementHistoryIntegration:
    """Integration tests for GIT-5: element-scoped history via GitAdapter."""

    def test_add_history_returns_only_commits_that_changed_add(self, git_repo_py_history):
        """add() was touched in commits 1 and 3 (not 2). Expect count=2."""
        adapter = GitAdapter(
            path=str(git_repo_py_history),
            subpath='calc.py',
            query={'type': 'history', 'element': 'add', 'limit': '10'},
        )
        result = adapter.get_structure()
        assert result['type'] == 'git_file_history'
        assert result['count'] == 2
        messages = [c['message'] for c in result['commits']]
        assert any('Improve add()' in m for m in messages)
        assert any('Add calc.py' in m for m in messages)
        assert not any('subtract' in m for m in messages)

    def test_subtract_history_returns_only_commit_that_added_it(self, git_repo_py_history):
        """subtract() was introduced in commit 2 and untouched in commit 3. Expect count=1."""
        adapter = GitAdapter(
            path=str(git_repo_py_history),
            subpath='calc.py',
            query={'type': 'history', 'element': 'subtract', 'limit': '10'},
        )
        result = adapter.get_structure()
        assert result['count'] == 1
        assert 'subtract' in result['commits'][0]['message']

    def test_element_key_present_in_result(self, git_repo_py_history):
        adapter = GitAdapter(
            path=str(git_repo_py_history),
            subpath='calc.py',
            query={'type': 'history', 'element': 'add'},
        )
        result = adapter.get_structure()
        assert result.get('element') == 'add'

    def test_no_element_key_returns_all_file_commits(self, git_repo_py_history):
        """Without ?element=, all 3 commits touching calc.py should be returned."""
        adapter = GitAdapter(
            path=str(git_repo_py_history),
            subpath='calc.py',
            query={'type': 'history', 'limit': '10'},
        )
        result = adapter.get_structure()
        assert result['count'] == 3
        assert 'element' not in result


# ---------------------------------------------------------------------------
# GIT-6 integration: ?type=blame&ignore= through full GitAdapter stack
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestIgnoreBlameIntegration:
    """Integration tests for GIT-6: blame ?ignore= through full GitAdapter stack."""

    def _blame_hashes(self, git_repo, subpath='README.md'):
        """Return the set of commit hashes that appear in the blame for a file."""
        adapter = GitAdapter(path=str(git_repo), subpath=subpath, query={'type': 'blame'})
        result = adapter.get_structure()
        return {h['commit']['hash'] for h in result['hunks']}

    def test_ignore_suppresses_matching_hunks_and_populates_ignored_key(self, git_repo):
        """Ignoring a commit that owns some lines removes those hunks and adds 'ignored'."""
        # README.md has at least two hunks (initial content + updated line).
        # Pick the first hunk's hash as our target — it's a real commit in this blame.
        adapter_base = GitAdapter(path=str(git_repo), subpath='README.md', query={'type': 'blame'})
        base = adapter_base.get_structure()
        target_hash = base['hunks'][0]['commit']['hash']

        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'ignore': target_hash},
        )
        result = adapter.get_structure()

        assert result['type'] == 'git_file_blame'
        assert 'ignored' in result
        assert any(e['hash'] == target_hash for e in result['ignored'])
        # Target commit must not appear in remaining hunks
        hunk_hashes = {h['commit']['hash'] for h in result['hunks']}
        assert target_hash not in hunk_hashes

    def test_ignore_with_no_match_leaves_hunks_intact(self, git_repo):
        all_hashes = self._blame_hashes(git_repo)
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'ignore': 'fffffff'},
        )
        result = adapter.get_structure()
        assert 'ignored' not in result
        assert {h['commit']['hash'] for h in result['hunks']} == all_hashes

    def test_ignore_prefix_shorter_than_7_chars_still_matches(self, git_repo):
        """A 4-char prefix is enough to match a 7-char hunk hash."""
        adapter_base = GitAdapter(path=str(git_repo), subpath='README.md', query={'type': 'blame'})
        target_hash = adapter_base.get_structure()['hunks'][0]['commit']['hash']
        short_prefix = target_hash[:4]

        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'ignore': short_prefix},
        )
        result = adapter.get_structure()
        assert 'ignored' in result
        assert any(e['hash'].startswith(short_prefix) for e in result['ignored'])

    def test_ignore_does_not_affect_history_queries(self, git_repo):
        """?ignore= is an operational param — must not filter commits in ?type=history."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'ignore': 'abc1234', 'limit': '10'},
        )
        result = adapter.get_structure()
        # ignore= has no effect on history; both README commits returned
        assert result['count'] >= 2


# ---------------------------------------------------------------------------
# Renderer tests for GIT-5 (Element History header) and GIT-6 (Suppressed block)
# ---------------------------------------------------------------------------

class TestRendererNewFeatures(unittest.TestCase):
    """Renderer output tests for GIT-5 and GIT-6 display logic."""

    def _render(self, result):
        from io import StringIO
        from reveal.adapters.git.renderer import GitRenderer
        old = sys.stdout
        sys.stdout = buf = StringIO()
        GitRenderer.render_structure(result, format='text')
        sys.stdout = old
        return buf.getvalue()

    def _history_result(self, element=None, count=1):
        r = {
            'type': 'git_file_history',
            'path': 'src/app.py',
            'ref': 'HEAD',
            'count': count,
            'commits': [
                {'hash': 'abc1234', 'date': '2026-01-01 00:00:00',
                 'author': 'Alice', 'message': 'Initial work'},
            ],
        }
        if element is not None:
            r['element'] = element
        return r

    def _blame_result(self, hunks, ignored=None):
        r = {
            'type': 'git_file_blame',
            'path': 'src/app.py',
            'ref': 'HEAD',
            'commit': 'abc1234',
            'lines': 10,
            'hunks': hunks,
            'file_content': ['line'] * 10,
            'detail': False,
            'contract_version': '1.0',
            'source_type': 'file',
            'source': 'src/app.py@HEAD',
        }
        if ignored is not None:
            r['ignored'] = ignored
        return r

    # -- GIT-5 renderer --

    def test_element_history_shows_element_header(self):
        output = self._render(self._history_result(element='load_config'))
        self.assertIn('Element History', output)
        self.assertIn('load_config', output)
        self.assertNotIn('File History', output)

    def test_file_history_shows_file_header_without_element(self):
        output = self._render(self._history_result())
        self.assertIn('File History', output)
        self.assertNotIn('Element History', output)

    # -- GIT-6 renderer --

    def test_blame_suppressed_block_appears_when_ignored_present(self):
        hunks = [{
            'lines': {'start': 5, 'count': 3},
            'commit': {'hash': 'def5678', 'author': 'Alice', 'email': 'a@b',
                       'date': '2026-01-01 00:00:00', 'message': 'Real work'},
        }]
        ignored = [{'hash': 'abc1234', 'message': 'Normalize line endings', 'lines': 7}]
        output = self._render(self._blame_result(hunks, ignored=ignored))
        self.assertIn('Suppressed', output)
        self.assertIn('abc1234', output)
        self.assertIn('Normalize line endings', output)
        self.assertIn('7', output)          # line count

    def test_blame_no_suppressed_block_when_no_ignored_key(self):
        hunks = [{
            'lines': {'start': 1, 'count': 5},
            'commit': {'hash': 'abc1234', 'author': 'Alice', 'email': 'a@b',
                       'date': '2026-01-01 00:00:00', 'message': 'Init'},
        }]
        output = self._render(self._blame_result(hunks))
        self.assertNotIn('Suppressed', output)

    def test_blame_suppressed_shows_commit_count(self):
        hunks = []
        ignored = [
            {'hash': 'aaa1111', 'message': 'Format run A', 'lines': 30},
            {'hash': 'bbb2222', 'message': 'Format run B', 'lines': 20},
        ]
        output = self._render(self._blame_result(hunks, ignored=ignored))
        self.assertIn('2', output)          # 2 noise commits
        self.assertIn('50', output)         # 30+20 total lines suppressed


@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestContentPatternFilter:
    """Tests for ?content~= pickaxe search in file and repo-wide history."""

    def test_file_history_content_matches_commit_that_added_string(self, git_repo):
        """content~= finds the commit that added the target string to README."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'content~': 'Updated content'},
        )
        result = adapter.get_structure()
        assert result['type'] == 'git_file_history'
        assert result['count'] == 1
        assert 'Update README' in result['commits'][0]['message']

    def test_file_history_content_no_match_returns_empty(self, git_repo):
        """content~= with a string not in any diff returns zero commits."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'content~': 'this_string_never_appears_xyz'},
        )
        result = adapter.get_structure()
        assert result['count'] == 0

    def test_file_history_content_excludes_context_lines(self, git_repo_py_history):
        """content~= does not fire on unchanged context lines — only added/removed."""
        # "return a + b" appears in all 3 commits as context but was only
        # introduced in commit 1.  The filter must match only commit 1.
        adapter = GitAdapter(
            path=str(git_repo_py_history),
            subpath='calc.py',
            query={'type': 'history', 'content~': 'return a + b'},
        )
        result = adapter.get_structure()
        messages = [c['message'] for c in result['commits']]
        assert any('Add calc.py' in m for m in messages)
        assert not any('subtract' in m for m in messages)
        assert not any('Improve' in m for m in messages)

    def test_repo_wide_content_search(self, git_repo):
        """content~= on repo overview (no subpath) searches across all files."""
        adapter = GitAdapter(
            path=str(git_repo),
            query={'content~': 'Hello, World!'},
        )
        result = adapter.get_structure()
        found_messages = [c['message'] for c in result['commits']['recent']]
        assert any('main.py' in m or 'Add' in m for m in found_messages)

    def test_content_param_not_leaked_into_commit_filters(self, git_repo):
        """content~ must not be treated as a commit-dict field filter (would match nothing)."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'content~': 'Initial content'},
        )
        result = adapter.get_structure()
        # If content~ were treated as a commit-dict filter, count would be 0.
        assert result['count'] >= 1

    def test_clean_content_search_has_no_warnings(self, git_repo):
        """BACK-1166: a content~= search that completes normally (git present,
        no subprocess errors) must not carry a content_search_unavailable warning."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'content~': 'Updated content'},
        )
        result = adapter.get_structure()
        assert not any(w.get('type') == 'content_search_unavailable' for w in result.get('warnings', []))

    def test_missing_git_binary_discloses_content_search_unavailable(self, git_repo, monkeypatch):
        """BACK-1166: when the git binary is absent, _commit_diff_contains used
        to silently fail every commit's match check — a zero-result content~=
        search was indistinguishable from 'pattern genuinely not found'. Now
        it must carry a content_search_unavailable warning instead."""
        import subprocess as subprocess_module
        real_run = subprocess_module.run

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == 'git':
                raise FileNotFoundError("simulated: git binary not found")
            return real_run(cmd, *args, **kwargs)

        monkeypatch.setattr(subprocess_module, 'run', fake_run)

        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'history', 'content~': 'Updated content'},
        )
        result = adapter.get_structure()
        assert result['count'] == 0
        assert any(w.get('type') == 'content_search_unavailable' for w in result.get('warnings', []))

    def test_missing_git_binary_discloses_on_repo_wide_search(self, git_repo, monkeypatch):
        """Same disclosure, but through the repo-overview (no-subpath) path,
        which threads through get_recent_commits/get_repository_overview
        instead of get_file_history."""
        import subprocess as subprocess_module
        real_run = subprocess_module.run

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == 'git':
                raise FileNotFoundError("simulated: git binary not found")
            return real_run(cmd, *args, **kwargs)

        monkeypatch.setattr(subprocess_module, 'run', fake_run)

        adapter = GitAdapter(path=str(git_repo), query={'content~': 'Hello, World!'})
        result = adapter.get_structure()
        assert any(w.get('type') == 'content_search_unavailable' for w in result.get('warnings', []))


class TestGetFileDiffMissingGitBinary:
    """BACK-1166: get_file_diff must raise a clear, actionable error when the
    git binary is absent — previously an uncaught FileNotFoundError."""

    def test_raises_clear_valueerror(self, git_repo, monkeypatch):
        import subprocess as subprocess_module
        from reveal.adapters.git.files import get_file_diff
        import pygit2

        def fake_run(cmd, *args, **kwargs):
            raise FileNotFoundError("simulated: git binary not found")

        monkeypatch.setattr(subprocess_module, 'run', fake_run)

        repo = pygit2.Repository(pygit2.discover_repository(str(git_repo)))
        with pytest.raises(ValueError, match="git.*binary"):
            get_file_diff(repo, 'HEAD', 'README.md', {})


@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestNoMergesFilter:
    """Tests for ?no_merges=1 in file and repo-wide history."""

    @pytest.fixture
    def git_repo_with_merge(self, tmp_path):
        """Repo with a merge commit: main branch has a merge from a feature branch."""
        repo_path = tmp_path / "merge_repo"
        repo_path.mkdir()
        repo = pygit2.init_repository(str(repo_path))
        sig = pygit2.Signature("Test User", "test@example.com")
        f = repo_path / "file.txt"
        idx = repo.index

        # Commit 1 on master
        f.write_text("line1\n")
        idx.add("file.txt"); idx.write()
        c1 = repo.create_commit("refs/heads/master", sig, sig,
                                "Initial commit", idx.write_tree(), [])
        repo.set_head("refs/heads/master")

        # Commit 2 on feature branch
        repo.branches.create("feature", repo.get(c1))
        repo.checkout(repo.lookup_branch("feature").name)
        f.write_text("line1\nfeature line\n")
        idx.add("file.txt"); idx.write()
        c2 = repo.create_commit("refs/heads/feature", sig, sig,
                                "Feature commit", idx.write_tree(), [c1])

        # Commit 3 on master (parallel)
        repo.checkout(repo.lookup_branch("master").name)
        f.write_text("line1\nmaster line\n")
        idx.add("file.txt"); idx.write()
        c3 = repo.create_commit("refs/heads/master", sig, sig,
                                "Master commit", idx.write_tree(), [c1])

        # Merge commit
        repo.merge_commits(repo.get(c3), repo.get(c2))
        f.write_text("line1\nfeature line\nmaster line\n")
        idx.add("file.txt"); idx.write()
        repo.create_commit("refs/heads/master", sig, sig,
                           "Merge feature into master", idx.write_tree(), [c3, c2])

        yield repo_path
        import shutil
        shutil.rmtree(repo_path, ignore_errors=True)

    def test_no_merges_excludes_merge_commits_from_file_history(self, git_repo_with_merge):
        """no_merges=1 removes multi-parent commits from file history."""
        adapter = GitAdapter(
            path=str(git_repo_with_merge),
            subpath='file.txt',
            query={'type': 'history', 'no_merges': '1'},
        )
        result = adapter.get_structure()
        messages = [c['message'] for c in result['commits']]
        assert not any('Merge' in m for m in messages)

    def test_without_no_merges_includes_merge_commits(self, git_repo_with_merge):
        """Without no_merges, merge commits appear in history."""
        adapter = GitAdapter(
            path=str(git_repo_with_merge),
            subpath='file.txt',
            query={'type': 'history'},
        )
        result = adapter.get_structure()
        messages = [c['message'] for c in result['commits']]
        assert any('Merge' in m for m in messages)

    def test_no_merges_not_leaked_to_commit_filters(self, git_repo_with_merge):
        """no_merges must not be treated as a commit-dict field filter."""
        adapter = GitAdapter(
            path=str(git_repo_with_merge),
            subpath='file.txt',
            query={'type': 'history', 'no_merges': '1'},
        )
        result = adapter.get_structure()
        # Would be 0 if treated as a commit-dict field filter (no 'no_merges' field)
        assert result['count'] >= 1


# ---------------------------------------------------------------------------
# BACK-281: auto-ignore noise commits + .git-blame-ignore-revs
# ---------------------------------------------------------------------------

class TestAutoIgnoreBlame:
    """Auto-ignore noise commits and .git-blame-ignore-revs in blame output."""

    @pytest.fixture
    def noise_repo(self, tmp_path):
        """Repo where a 'normalize whitespace' commit owns all lines."""
        import pygit2
        repo = pygit2.init_repository(str(tmp_path))
        sig = pygit2.Signature('A', 'a@a.com')

        # Commit 1: initial content
        idx = repo.index
        (tmp_path / 'f.txt').write_text('line1\nline2\n')
        idx.add('f.txt'); idx.write()
        c1 = repo.create_commit('refs/heads/master', sig, sig, 'initial', idx.write_tree(), [])

        # Commit 2: noise commit rewrites all lines (trailing spaces = whitespace change)
        (tmp_path / 'f.txt').write_text('line1 \nline2 \n')
        idx.read()
        idx.add('f.txt'); idx.write()
        repo.create_commit('refs/heads/master', sig, sig, 'normalize whitespace', idx.write_tree(), [c1])

        yield tmp_path
        import shutil; shutil.rmtree(str(tmp_path), ignore_errors=True)

    @pytest.fixture
    def two_author_noise_repo(self, tmp_path):
        """Repo with a real commit (many lines) plus a minor noise commit (<50% hunks)."""
        import pygit2
        repo = pygit2.init_repository(str(tmp_path))
        sig = pygit2.Signature('A', 'a@a.com')

        # Commit 1: many lines of real content
        (tmp_path / 'f.txt').write_text('\n'.join(f'line{i}' for i in range(20)) + '\n')
        idx = repo.index
        idx.add('f.txt'); idx.write()
        c1 = repo.create_commit('refs/heads/master', sig, sig, 'initial big file', idx.write_tree(), [])

        # Commit 2: add a single trailing line (noise message, but only 1/21 hunks)
        (tmp_path / 'f.txt').write_text('\n'.join(f'line{i}' for i in range(20)) + '\nnew\n')
        idx.read()
        idx.add('f.txt'); idx.write()
        repo.create_commit('refs/heads/master', sig, sig, 'normalize whitespace', idx.write_tree(), [c1])

        yield tmp_path
        import shutil; shutil.rmtree(str(tmp_path), ignore_errors=True)

    @pytest.fixture
    def ignore_revs_repo(self, tmp_path):
        """Repo with .git-blame-ignore-revs listing a real commit SHA."""
        import pygit2
        repo = pygit2.init_repository(str(tmp_path))
        sig = pygit2.Signature('A', 'a@a.com')

        (tmp_path / 'f.txt').write_text('line1\nline2\n')
        idx = repo.index
        idx.add('f.txt'); idx.write()
        c1 = repo.create_commit('refs/heads/master', sig, sig, 'initial', idx.write_tree(), [])

        (tmp_path / 'f.txt').write_text('line1\nline2\nupdated\n')
        idx.read()
        idx.add('f.txt'); idx.write()
        c2 = repo.create_commit('refs/heads/master', sig, sig, 'update line', idx.write_tree(), [c1])

        # Write .git-blame-ignore-revs listing c2
        (tmp_path / '.git-blame-ignore-revs').write_text(f'{str(c2)}\n')

        yield tmp_path, str(c2)[:7]
        import shutil; shutil.rmtree(str(tmp_path), ignore_errors=True)

    def test_noise_commit_auto_ignored_when_dominant(self, noise_repo):
        """A noise commit owning all hunks is auto-ignored without ?ignore= flag."""
        adapter = GitAdapter(path=str(noise_repo), subpath='f.txt', query={'type': 'blame'})
        result = adapter.get_structure()
        assert 'ignored' in result
        assert any(e.get('source') == 'auto-detect' for e in result['ignored'])
        noise_msgs = [e['message'] for e in result['ignored']]
        assert any('normalize' in m.lower() for m in noise_msgs)

    def test_noise_commit_not_auto_ignored_when_minority(self, two_author_noise_repo):
        """A noise commit owning <50% of hunks is NOT auto-ignored."""
        adapter = GitAdapter(path=str(two_author_noise_repo), subpath='f.txt', query={'type': 'blame'})
        result = adapter.get_structure()
        auto = [e for e in result.get('ignored', []) if e.get('source') == 'auto-detect']
        assert len(auto) == 0

    def test_ignore_off_disables_auto_ignore(self, noise_repo):
        """?ignore=off suppresses all auto-ignore and returns raw blame."""
        adapter = GitAdapter(path=str(noise_repo), subpath='f.txt', query={'type': 'blame', 'ignore': 'off'})
        result = adapter.get_structure()
        auto = [e for e in result.get('ignored', []) if e.get('source') == 'auto-detect']
        assert len(auto) == 0

    def test_ignore_revs_file_honored(self, ignore_revs_repo):
        """Commits listed in .git-blame-ignore-revs are auto-suppressed with source=ignore-revs."""
        repo_path, sha7 = ignore_revs_repo
        adapter = GitAdapter(path=str(repo_path), subpath='f.txt', query={'type': 'blame'})
        result = adapter.get_structure()
        assert 'ignored' in result
        revs_entries = [e for e in result['ignored'] if e.get('source') == 'ignore-revs']
        assert len(revs_entries) >= 1
        assert any(e['hash'] == sha7 for e in revs_entries)

    def test_ignore_revs_off_disables_revs_file(self, ignore_revs_repo):
        """?ignore=off disables .git-blame-ignore-revs too."""
        repo_path, sha7 = ignore_revs_repo
        adapter = GitAdapter(path=str(repo_path), subpath='f.txt', query={'type': 'blame', 'ignore': 'off'})
        result = adapter.get_structure()
        revs_entries = [e for e in result.get('ignored', []) if e.get('source') == 'ignore-revs']
        assert len(revs_entries) == 0

    def test_explicit_ignore_gets_explicit_source_tag(self, ignore_revs_repo):
        """An explicit ?ignore=sha gets source='explicit'."""
        repo_path, sha7 = ignore_revs_repo
        # Use the c2 sha as explicit ignore too (it's already in ignore-revs, but let's use c1)
        adapter_base = GitAdapter(path=str(repo_path), subpath='f.txt', query={'type': 'blame', 'ignore': 'off'})
        base = adapter_base.get_structure()
        first_hash = base['hunks'][0]['commit']['hash']
        adapter = GitAdapter(path=str(repo_path), subpath='f.txt', query={'type': 'blame', 'ignore': first_hash})
        result = adapter.get_structure()
        explicit_entries = [e for e in result.get('ignored', []) if e.get('source') == 'explicit']
        assert any(e['hash'] == first_hash for e in explicit_entries)


class TestAutoIgnoreRenderer(unittest.TestCase):
    """Renderer shows 'Auto-ignored' vs 'Suppressed' based on source field."""

    def _capture(self, result):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            from reveal.adapters.git.renderer import GitRenderer
            GitRenderer._render_file_blame_summary(result)
        return buf.getvalue()

    def _base_result(self):
        return {
            'path': 'f.py',
            'lines': 10,
            'hunks': [{'lines': {'start': 1, 'count': 10}, 'commit': {
                'hash': 'abc1234', 'author': 'A', 'date': '2026-01-01', 'message': 'real work'
            }}],
        }

    def test_auto_detect_shows_auto_ignored_header(self):
        result = self._base_result()
        result['ignored'] = [{'hash': 'def5678', 'lines': 5, 'message': 'normalize whitespace', 'source': 'auto-detect'}]
        out = self._capture(result)
        assert 'Auto-ignored' in out
        assert 'noise heuristic' in out
        assert '--auto-ignore off' in out  # the switch that includes them (BACK-2733; the flag form, BACK-2616)

    def test_ignore_revs_shows_auto_ignored_with_revs_label(self):
        result = self._base_result()
        result['ignored'] = [{'hash': 'aaa1111', 'lines': 3, 'message': 'reformat', 'source': 'ignore-revs'}]
        out = self._capture(result)
        assert 'Auto-ignored' in out
        assert '.git-blame-ignore-revs' in out

    def test_explicit_shows_suppressed_header(self):
        result = self._base_result()
        result['ignored'] = [{'hash': 'bbb2222', 'lines': 2, 'message': 'big refactor', 'source': 'explicit'}]
        out = self._capture(result)
        assert 'Suppressed' in out
        assert 'user-specified' in out
        assert 'Auto-ignored' not in out

    def test_mixed_shows_both_sections(self):
        result = self._base_result()
        result['ignored'] = [
            {'hash': 'ccc3333', 'lines': 4, 'message': 'normalize', 'source': 'auto-detect'},
            {'hash': 'ddd4444', 'lines': 2, 'message': 'old refactor', 'source': 'explicit'},
        ]
        out = self._capture(result)
        assert 'Auto-ignored' in out
        assert 'Suppressed' in out


# ---------------------------------------------------------------------------
# BACK-282: L<start>-L<end> line-range element syntax + procedural fallback
# ---------------------------------------------------------------------------

class TestLineRangeElementSyntax:
    """?element=L<start>-L<end> targets a line range without a named element lookup."""

    def test_line_range_returns_element_info(self, git_repo):
        """?element=L1-L3 sets element_info with line_start/line_end."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'element': 'L1-L3'},
        )
        result = adapter.get_structure()
        assert result['type'] == 'git_file_blame'
        assert 'element' in result
        assert result['element']['line_start'] == 1
        assert result['element']['line_end'] == 3
        assert result['element']['name'] == 'L1-L3'

    def test_line_range_filters_hunks_to_range(self, git_repo):
        """Hunks outside the requested range are excluded."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'element': 'L1-L1'},
        )
        result = adapter.get_structure()
        for h in result['hunks']:
            h_start = h['lines']['start']
            h_end = h_start + h['lines']['count'] - 1
            assert h_start <= 1 and h_end >= 1, f"Hunk {h_start}-{h_end} is outside L1-L1"

    def test_line_range_lowercase_l_accepted(self, git_repo):
        """l1-l3 (lowercase l) is accepted as well as L1-L3."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'element': 'l1-l3'},
        )
        result = adapter.get_structure()
        assert 'element' in result
        assert result['element']['line_start'] == 1
        assert result['element']['line_end'] == 3

    def test_line_range_swapped_order_normalized(self, git_repo):
        """L5-L1 is treated as L1-L5 (start > end is corrected)."""
        adapter = GitAdapter(
            path=str(git_repo),
            subpath='README.md',
            query={'type': 'blame', 'element': 'L5-L1'},
        )
        result = adapter.get_structure()
        assert result['element']['line_start'] == 1
        assert result['element']['line_end'] == 5

    def test_line_range_no_named_element_lookup(self, git_repo):
        """L<s>-L<e> never calls get_element_line_range (analyzer bypass)."""
        from unittest.mock import patch, MagicMock
        mock_func = MagicMock(return_value=None)
        from reveal.adapters.git import files as git_files
        with patch.object(git_files, 'get_element_line_range_at_ref', mock_func):
            adapter = GitAdapter(
                path=str(git_repo),
                subpath='README.md',
                query={'type': 'blame', 'element': 'L1-L2'},
            )
            result = adapter.get_structure()
        mock_func.assert_not_called()
        assert 'element' in result


class TestNamedElementRejection(unittest.TestCase):
    """A proven absent named element rejects instead of returning unfiltered blame."""

    def _make_hunks(self):
        return [{'lines': {'start': 1, 'count': 5}, 'commit': {
            'hash': 'abc1234', 'author': 'A', 'date': '2026-01-01', 'message': 'init'
        }}]

    def test_missing_named_element_rejects_with_line_range_hint(self):
        from reveal.errors import MissingResourceError
        from reveal.adapters.git.files import _apply_element_blame_filter
        with pytest.raises(MissingResourceError, match='Element not found') as raised:
            _apply_element_blame_filter('absent', self._make_hunks(), '/some/path', 'script.c',
                                        lambda name, path, sub: None)
        assert 'L<start>-L<end>' in str(raised.value)


# ---------------------------------------------------------------------------
# BACK-361: Unit tests for extracted get_file_blame helpers
# ---------------------------------------------------------------------------

class TestReadBlameIgnoreRevs(unittest.TestCase):
    """_read_blame_ignore_revs reads SHAs from .git-blame-ignore-revs."""

    def test_no_workdir_returns_empty(self):
        from reveal.adapters.git.files import _read_blame_ignore_revs
        assert _read_blame_ignore_revs(None) == []

    def test_missing_file_returns_empty(self, tmp_path=None):
        import tempfile, os
        from reveal.adapters.git.files import _read_blame_ignore_revs
        with tempfile.TemporaryDirectory() as d:
            assert _read_blame_ignore_revs(d) == []

    def test_reads_shas_skips_comments_and_blanks(self):
        import tempfile, os
        from reveal.adapters.git.files import _read_blame_ignore_revs
        with tempfile.TemporaryDirectory() as d:
            revs = os.path.join(d, '.git-blame-ignore-revs')
            with open(revs, 'w') as f:
                f.write('# comment\n')
                f.write('abc1234def5 # inline comment\n')
                f.write('\n')
                f.write('deadbeef1234567890abcdef\n')
            result = _read_blame_ignore_revs(d)
        assert result == ['abc1234', 'deadbee']

    def test_skips_shas_shorter_than_7(self):
        import tempfile, os
        from reveal.adapters.git.files import _read_blame_ignore_revs
        with tempfile.TemporaryDirectory() as d:
            revs = os.path.join(d, '.git-blame-ignore-revs')
            with open(revs, 'w') as f:
                f.write('abc123\n')     # 6 chars — too short
                f.write('abc1234\n')    # exactly 7 — included
            result = _read_blame_ignore_revs(d)
        assert result == ['abc1234']


class TestDetectNoiseCommits(unittest.TestCase):
    """_detect_noise_commits returns SHAs matching noise pattern and >50% hunk ownership."""

    def _make_hunk(self, sha: str, msg: str) -> dict:
        return {'commit': {'hash': sha, 'message': msg}, 'lines': {'start': 1, 'count': 1}}

    def test_empty_hunks_returns_empty(self):
        from reveal.adapters.git.files import _detect_noise_commits
        assert _detect_noise_commits([]) == []

    def test_dominant_noise_commit_detected(self):
        from reveal.adapters.git.files import _detect_noise_commits
        hunks = [self._make_hunk('aaa1111', 'normalize whitespace')] * 9
        hunks.append(self._make_hunk('bbb2222', 'real work'))
        result = _detect_noise_commits(hunks)
        assert 'aaa1111' in result
        assert 'bbb2222' not in result

    def test_minority_noise_commit_not_detected(self):
        from reveal.adapters.git.files import _detect_noise_commits
        real = [self._make_hunk('bbb2222', 'real work')] * 19
        noise = [self._make_hunk('aaa1111', 'run black')]
        result = _detect_noise_commits(real + noise)
        assert result == []

    def test_noise_pattern_variants(self):
        from reveal.adapters.git.files import _detect_noise_commits
        patterns = ['run prettier', 'apply eslint', 'run black', 'run isort',
                    'clang-format pass', 'normalize line endings', 'format code']
        for msg in patterns:
            hunks = [self._make_hunk('aaa1111', msg)] * 3
            result = _detect_noise_commits(hunks)
            assert 'aaa1111' in result, f"pattern not detected: {msg!r}"

    def test_benign_dominant_commit_not_flagged(self):
        from reveal.adapters.git.files import _detect_noise_commits
        hunks = [self._make_hunk('aaa1111', 'add feature X')] * 10
        assert _detect_noise_commits(hunks) == []

    def test_exactly_50_percent_not_detected(self):
        from reveal.adapters.git.files import _detect_noise_commits
        noise = [self._make_hunk('aaa1111', 'normalize whitespace')] * 5
        real = [self._make_hunk('bbb2222', 'real')] * 5
        result = _detect_noise_commits(noise + real)
        assert 'aaa1111' not in result  # must be strictly > 50%


@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestResolveCommit:
    """resolve_commit peels any ref type to a Commit; a ref naming nothing is MissingResourceError."""

    def test_branch_ref_resolves_to_commit(self, git_repo):
        import pygit2
        from reveal.adapters.git.commits import resolve_commit
        repo = pygit2.Repository(str(git_repo))
        commit = resolve_commit(repo, 'master')
        assert isinstance(commit, pygit2.Commit)

    def test_head_ref_resolves_to_commit(self, git_repo):
        import pygit2
        from reveal.adapters.git.commits import resolve_commit
        repo = pygit2.Repository(str(git_repo))
        commit = resolve_commit(repo, 'HEAD')
        assert isinstance(commit, pygit2.Commit)

    def test_sha_resolves_to_commit(self, git_repo):
        import pygit2
        from reveal.adapters.git.commits import resolve_commit
        repo = pygit2.Repository(str(git_repo))
        head_sha = str(repo.head.target)
        commit = resolve_commit(repo, head_sha)
        assert isinstance(commit, pygit2.Commit)
        assert str(commit.id) == head_sha


@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestReadBlobLines:
    """_read_blob_lines returns file lines from a commit's tree."""

    def test_reads_file_lines(self, git_repo):
        import pygit2
        from reveal.adapters.git.files import resolve_commit, _read_blob_lines
        repo = pygit2.Repository(str(git_repo))
        commit = resolve_commit(repo, 'HEAD')
        lines = _read_blob_lines(repo, commit, 'README.md')
        assert isinstance(lines, list)
        assert len(lines) > 0
        assert any('Test Repository' in line for line in lines)

    def test_missing_path_raises(self, git_repo):
        import pygit2
        from reveal.adapters.git.files import resolve_commit, _read_blob_lines
        repo = pygit2.Repository(str(git_repo))
        commit = resolve_commit(repo, 'HEAD')
        with pytest.raises(ValueError, match='File not found'):
            _read_blob_lines(repo, commit, 'nonexistent.txt')


@pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
class TestFormatBlameHunks:
    """_format_blame_hunks returns well-formed hunk dicts."""

    def test_returns_list_of_hunk_dicts(self, git_repo):
        import pygit2
        from reveal.adapters.git.files import resolve_commit, _format_blame_hunks
        repo = pygit2.Repository(str(git_repo))
        commit = resolve_commit(repo, 'HEAD')
        blame = repo.blame('README.md', newest_commit=commit.id)
        hunks = _format_blame_hunks(repo, blame)
        assert isinstance(hunks, list)
        assert len(hunks) > 0

    def test_hunk_has_required_fields(self, git_repo):
        import pygit2
        from reveal.adapters.git.files import resolve_commit, _format_blame_hunks
        repo = pygit2.Repository(str(git_repo))
        commit = resolve_commit(repo, 'HEAD')
        blame = repo.blame('README.md', newest_commit=commit.id)
        hunks = _format_blame_hunks(repo, blame)
        for h in hunks:
            assert 'lines' in h
            assert 'start' in h['lines']
            assert 'count' in h['lines']
            assert 'commit' in h
            assert 'hash' in h['commit']
            assert 'author' in h['commit']
            assert 'date' in h['commit']
            assert 'message' in h['commit']
            assert len(h['commit']['hash']) == 7


# ─────────────────────────── blame renderer helpers ──────────────────────────

class TestBuildContributors(unittest.TestCase):

    def _hunk(self, author, lines, date='2026-01-01', clipped=None):
        h = {'commit': {'author': author, 'date': date}, 'lines': {'count': lines}}
        if clipped is not None:
            h['clipped_lines'] = clipped
        return h

    def test_single_author(self):
        from reveal.adapters.git.renderer import GitRenderer
        hunks = [self._hunk('alice', 10), self._hunk('alice', 5)]
        c = GitRenderer._build_contributors(hunks)
        self.assertEqual(c['alice']['lines'], 15)
        self.assertEqual(c['alice']['hunks'], 2)

    def test_multiple_authors(self):
        from reveal.adapters.git.renderer import GitRenderer
        hunks = [self._hunk('alice', 10), self._hunk('bob', 3)]
        c = GitRenderer._build_contributors(hunks)
        self.assertIn('alice', c)
        self.assertIn('bob', c)

    def test_latest_date_tracked(self):
        from reveal.adapters.git.renderer import GitRenderer
        hunks = [self._hunk('alice', 5, '2026-01-01'), self._hunk('alice', 5, '2026-06-01')]
        c = GitRenderer._build_contributors(hunks)
        self.assertEqual(c['alice']['latest_date'], '2026-06-01')

    def test_clipped_lines_used_over_count(self):
        from reveal.adapters.git.renderer import GitRenderer
        hunks = [self._hunk('alice', 100, clipped=10)]
        c = GitRenderer._build_contributors(hunks)
        self.assertEqual(c['alice']['lines'], 10)

    def test_empty_hunks(self):
        from reveal.adapters.git.renderer import GitRenderer
        self.assertEqual(GitRenderer._build_contributors([]), {})


class TestRenderContributors(unittest.TestCase):

    def _capture(self, sorted_contributors, total_lines):
        from reveal.adapters.git.renderer import GitRenderer
        from io import StringIO
        from unittest.mock import patch
        buf = StringIO()
        with patch('sys.stdout', buf):
            GitRenderer._render_contributors(sorted_contributors, total_lines)
        return buf.getvalue()

    def test_shows_author_and_lines(self):
        out = self._capture([('alice', {'lines': 80, 'hunks': 2, 'latest_date': '2026-01-01'})], 100)
        self.assertIn('alice', out)
        self.assertIn('80', out)

    def test_percentage_calculated(self):
        out = self._capture([('alice', {'lines': 50, 'hunks': 1, 'latest_date': '2026-01-01'})], 100)
        self.assertIn('50.0', out)

    def test_overflow_contributors_noted(self):
        contributors = [(f'author{i}', {'lines': 10, 'hunks': 1, 'latest_date': '2026-01-01'}) for i in range(7)]
        out = self._capture(contributors, 70)
        self.assertIn('2 more', out)

    def test_zero_total_lines_no_crash(self):
        out = self._capture([('alice', {'lines': 5, 'hunks': 1, 'latest_date': '2026-01-01'})], 0)
        self.assertIn('alice', out)


class TestRenderIgnoredCommits(unittest.TestCase):

    def _capture(self, ignored):
        from reveal.adapters.git.renderer import GitRenderer
        from io import StringIO
        from unittest.mock import patch
        buf = StringIO()
        with patch('sys.stdout', buf):
            GitRenderer._render_ignored_commits(ignored)
        return buf.getvalue()

    def test_auto_ignored_shown(self):
        ignored = [{'source': 'auto-detect', 'hash': 'abc1234', 'lines': 10, 'message': 'chore: fmt'}]
        out = self._capture(ignored)
        self.assertIn('Auto-ignored', out)
        self.assertIn('abc1234', out)

    def test_ignore_revs_source_label(self):
        ignored = [{'source': 'ignore-revs', 'hash': 'def5678', 'lines': 5, 'message': 'style'}]
        out = self._capture(ignored)
        self.assertIn('.git-blame-ignore-revs', out)

    def test_explicit_ignored_shown(self):
        ignored = [{'source': 'user', 'hash': 'ghi9012', 'lines': 20, 'message': 'reformat'}]
        out = self._capture(ignored)
        self.assertIn('Suppressed', out)
        self.assertIn('ghi9012', out)

    def test_empty_ignored_no_output(self):
        self.assertEqual(self._capture([]), '')


class TestRenderKeyHunks(unittest.TestCase):

    def _capture(self, hunks):
        from reveal.adapters.git.renderer import GitRenderer
        from io import StringIO
        from unittest.mock import patch
        buf = StringIO()
        with patch('sys.stdout', buf):
            GitRenderer._render_key_hunks(hunks)
        return buf.getvalue()

    def _hunk(self, start, count, author='alice', message='fix: something'):
        return {
            'lines': {'start': start, 'count': count},
            'commit': {'hash': 'abc1234', 'date': '2026-01-01', 'author': author, 'message': message},
        }

    def test_shows_line_range(self):
        out = self._capture([self._hunk(10, 5)])
        self.assertIn('10', out)
        self.assertIn('14', out)

    def test_shows_commit_hash(self):
        out = self._capture([self._hunk(1, 1)])
        self.assertIn('abc1234', out)

    def test_top_5_only(self):
        hunks = [self._hunk(i * 10, i + 1) for i in range(8)]
        out = self._capture(hunks)
        self.assertEqual(out.count('abc1234'), 5)

    def test_empty_hunks(self):
        out = self._capture([])
        self.assertIn('Key hunks', out)


@pytest.fixture
def git_repo_ownership(tmp_path):
    """Git repo with two authors and a subdirectory for ownership tests.

    Commits (chronological, with explicit increasing times):
      1. Alice  — README.md                  (repo only)
      2. Alice  — src/app.py  (v1)
      3. Bob    — src/app.py  (v2)
      4. Alice  — src/app.py  (v3)
      5. Bob    — src/util.py (v1)

    Expectations:
      src/app.py : Alice 2 / Bob 1  (3 commits, primary=Alice)
      src/       : Alice 2 / Bob 2  (4 commits)
      repo       : Alice 3 / Bob 2  (5 commits)
    """
    if not PYGIT2_AVAILABLE:
        pytest.skip("pygit2 not available")

    repo_path = tmp_path / "own_repo"
    repo_path.mkdir()
    repo = pygit2.init_repository(str(repo_path))

    def sig(name, email, t):
        return pygit2.Signature(name, email, time=t, offset=0)

    alice = lambda t: sig("Alice", "alice@example.com", t)
    bob = lambda t: sig("Bob", "bob@example.com", t)
    idx = repo.index
    base = 1_700_000_000

    def commit(author_sig, msg, parent_refs):
        idx.write()
        tree = idx.write_tree()
        ref = "refs/heads/master" if not parent_refs else "HEAD"
        repo.create_commit(ref, author_sig, author_sig, msg, tree, parent_refs)
        if not parent_refs:
            repo.set_head("refs/heads/master")

    # 1. Alice — README
    (repo_path / "README.md").write_text("# Project\n")
    idx.add("README.md")
    commit(alice(base + 1), "init", [])

    # 2. Alice — src/app.py v1
    (repo_path / "src").mkdir()
    (repo_path / "src" / "app.py").write_text("def app():\n    return 1\n")
    idx.add("src/app.py")
    commit(alice(base + 2), "add app", [repo.head.target])

    # 3. Bob — src/app.py v2
    (repo_path / "src" / "app.py").write_text("def app():\n    return 2\n")
    idx.add("src/app.py")
    commit(bob(base + 3), "tweak app", [repo.head.target])

    # 4. Alice — src/app.py v3
    (repo_path / "src" / "app.py").write_text("def app():\n    return 3\n")
    idx.add("src/app.py")
    commit(alice(base + 4), "more app", [repo.head.target])

    # 5. Bob — src/util.py v1
    (repo_path / "src" / "util.py").write_text("def util():\n    return 0\n")
    idx.add("src/util.py")
    commit(bob(base + 5), "add util", [repo.head.target])

    yield repo_path
    shutil.rmtree(repo_path, ignore_errors=True)


class TestOwnership:
    """Test git://<path>?type=ownership commit-share aggregation (BACK-383)."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_ownership(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='src/app.py',
                             query={'type': 'ownership'})
        r = adapter.get_structure()
        assert r['type'] == 'git_ownership'
        assert r['contract_version'] == '1.1'
        assert r['source_type'] == 'file'
        assert r['path'] == 'src/app.py'
        assert r['total_commits'] == 3
        assert r['contributor_count'] == 2
        assert r['primary_author']['name'] == 'Alice'
        assert r['primary_author']['commits'] == 2

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_ownership_shares(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='src/app.py',
                             query={'type': 'ownership'})
        r = adapter.get_structure()
        shares = {a['name']: a['share'] for a in r['authors']}
        assert round(shares['Alice'], 2) == 0.67
        assert round(shares['Bob'], 2) == 0.33

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_directory_ownership(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='src/',
                             query={'type': 'ownership'})
        r = adapter.get_structure()
        assert r['source_type'] == 'directory'
        assert r['total_commits'] == 4  # 3 app + 1 util; README excluded
        assert r['contributor_count'] == 2
        shares = {a['name']: a['commits'] for a in r['authors']}
        assert shares['Alice'] == 2
        assert shares['Bob'] == 2

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_repository_ownership(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), query={'type': 'ownership'})
        r = adapter.get_structure()
        assert r['source_type'] == 'repository'
        assert r['path'] == '.'
        assert r['total_commits'] == 5  # all commits touch the repo
        assert r['contributor_count'] == 2
        shares = {a['name']: a['commits'] for a in r['authors']}
        assert shares['Alice'] == 3
        assert shares['Bob'] == 2

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_last_touch_is_most_recent(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='src/util.py',
                             query={'type': 'ownership'})
        r = adapter.get_structure()
        # util.py touched only by Bob in the final commit
        assert r['contributor_count'] == 1
        assert r['primary_author']['name'] == 'Bob'
        assert r['last_touch'] == r['primary_author']['last_touch']

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_authors_sorted_by_share_desc(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), query={'type': 'ownership'})
        r = adapter.get_structure()
        commits = [a['commits'] for a in r['authors']]
        assert commits == sorted(commits, reverse=True)

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_limit_caps_history_walk(self, git_repo_ownership):
        # limit=1 walks only the newest commit (touches src/util.py, by Bob)
        adapter = GitAdapter(path=str(git_repo_ownership),
                             query={'type': 'ownership', 'limit': '1'})
        r = adapter.get_structure()
        assert r['total_commits'] == 1
        assert r['contributor_count'] == 1
        assert r['primary_author']['name'] == 'Bob'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_nonexistent_path_raises(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='does/not/exist.py',
                             query={'type': 'ownership'})
        with pytest.raises(ValueError):
            adapter.get_structure()

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_meta_records_commit_share_semantics(self, git_repo_ownership):
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='src/app.py',
                             query={'type': 'ownership'})
        r = adapter.get_structure()
        limits = r['_meta']['known_limits']
        assert any('commit-share' in lim for lim in limits)

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ownership_renders_text(self, git_repo_ownership):
        from io import StringIO
        from reveal.adapters.git.renderer import GitRenderer
        adapter = GitAdapter(path=str(git_repo_ownership), subpath='src/app.py',
                             query={'type': 'ownership'})
        r = adapter.get_structure()
        buf = StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            GitRenderer.render_structure(r, format='text')
        finally:
            sys.stdout = old
        out = buf.getvalue()
        assert 'Ownership' in out
        assert 'Alice' in out
        assert 'commit-share' in out.lower()


class TestViewScopedParamApplicability:
    """BACK-1127 warned on stderr when a recognized param was inert on the resolved view; since BACK-2656 each control
    declares the answers that read it (COMMAND_MODEL "Applicability") and a control on another answer is an invalid
    request before the adapter is built, through ``api.query`` as through the CLI. A control on an answer that reads it
    answers as before."""

    @staticmethod
    def _query(repo, target='', **controls):
        from reveal import api
        return api.query(f"git://{repo}/{target}".rstrip('/'), **controls)

    @staticmethod
    def _refused(repo, control, answer, target='', **controls):
        from reveal.errors import RequestValidationError
        with pytest.raises(RequestValidationError, match=rf"control '{control}'.* is not read by this answer \({answer}"):
            TestViewScopedParamApplicability._query(repo, target, **controls)

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_merges_on_default_view_is_the_switch(self, git_repo_ownership):
        """Legacy merges=1 is merges=on on every view (COMMAND_MODEL "Switches"); the recent commits read it."""
        assert self._query(git_repo_ownership, merges='1')['type'] == 'git_repository'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_merges_on_ownership_view_answers(self, git_repo_ownership):
        assert self._query(git_repo_ownership, view='ownership', merges='1')['type'] == 'git_ownership'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_element_on_default_view_is_refused(self, git_repo_ownership):
        self._refused(git_repo_ownership, 'element', 'git_repository, default', element='foo')

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_element_on_blame_view_answers(self, git_repo_ownership):
        result = self._query(git_repo_ownership, 'src/app.py', view='blame', element='app')
        assert result['type'] == 'git_file_blame'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    @pytest.mark.parametrize('controls', [
        {'view': 'history', 'element': 'app'}, {'view': 'log', 'element': 'app'},
        {'view': 'diff', 'element': 'app'}, {'view': 'log', 'bucket': 'month'},
    ], ids=lambda q: '&'.join(f'{k}={v}' for k, v in q.items()))
    def test_param_on_a_view_that_reads_it_answers(self, git_repo_ownership, controls):
        """BACK-1604: history/log narrow to an element's commits and diff to its hunks."""
        assert self._query(git_repo_ownership, 'src/app.py', **controls)['type'].startswith('git_')

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_element_on_a_file_without_a_view_names_the_file_answer(self, git_repo_ownership):
        self._refused(git_repo_ownership, 'element', 'git_file_structure, default', 'src/app.py', element='foo')

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_since_on_ownership_view_is_refused(self, git_repo_ownership):
        """Named as typed, not as the 'date' filter it becomes."""
        self._refused(git_repo_ownership, 'since', 'git_ownership', view='ownership', since='2020-01-01')

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_since_on_default_view_answers(self, git_repo_ownership):
        assert self._query(git_repo_ownership, since='2020-01-01')['type'] == 'git_repository'

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_merges_off_on_ownership_view_answers(self, git_repo_ownership):
        assert self._query(git_repo_ownership, view='ownership', merges='off')['type'] == 'git_ownership'

    @pytest.mark.until_cut
    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_no_merges_on_ownership_view_is_merges_off(self, git_repo_ownership):
        """Legacy no_merges is merges=off on every answer merges reaches, ownership included (BACK-2616 Q6); it was
        refused there while no_merges was a control of its own read by commit lists only."""
        legacy = self._query(git_repo_ownership, view='ownership', no_merges='1')
        canonical = self._query(git_repo_ownership, view='ownership', merges='off')
        assert {k: v for k, v in legacy.items() if k != 'meta'} == {k: v for k, v in canonical.items() if k != 'meta'}

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_ownership_query_answers_without_inert_params(self, git_repo_ownership):
        r = self._query(git_repo_ownership, view='ownership')
        assert r['type'] == 'git_ownership'
        assert r['total_commits'] == 5


class TestDateFilterCorrectness:
    """BACK-1192: the underlying ?date>=/?date<=/?since=/?until= filter was
    silently broken for every commit, regardless of the actual dates involved
    -- coerce_numeric=True on the 'date' field (a formatted string, not the
    numeric 'timestamp' field) made float(field_value) raise on every commit,
    and the numeric-coercion-failure path returns False unconditionally
    rather than falling back to string comparison. Confirmed live:
    date>=2026-01-01 against a commit dated 2026-08-26 matched nothing."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_since_filters_to_matching_commits(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline), query={'since': '2026-02-01'})
        r = adapter.get_structure()
        messages = {c['message'] for c in r['commits']['recent']}
        assert messages == {'app v3', 'app v4', 'add readme'}

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_until_filters_to_matching_commits(self, git_repo_timeline):
        # 'app v2' is committed AT NOON on 2026-01-20 (fixture's epoch() bakes
        # in hour=12). A date-only bound names the whole day, so until= (date<=)
        # includes it (BACK-2277; the lexical compare used to read the bare date
        # as that day's midnight and drop every commit made on it).
        adapter = GitAdapter(path=str(git_repo_timeline), query={'until': '2026-01-20'})
        r = adapter.get_structure()
        messages = {c['message'] for c in r['commits']['recent']}
        assert messages == {'app v1', 'app v2'}

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_since_and_until_combine_as_a_range(self, git_repo_timeline):
        adapter = GitAdapter(
            path=str(git_repo_timeline),
            query={'since': '2026-01-10', 'until': '2026-02-15'})
        r = adapter.get_structure()
        messages = {c['message'] for c in r['commits']['recent']}
        assert messages == {'app v2', 'app v3'}

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_raw_date_operator_also_fixed(self, git_repo_timeline):
        """The underlying bug affected the primary documented ?date>= filter
        too, not just the since/until aliases."""
        adapter = GitAdapter(path=str(git_repo_timeline), query={'date>': '2026-02-01'})
        r = adapter.get_structure()
        messages = {c['message'] for c in r['commits']['recent']}
        assert messages == {'app v3', 'app v4', 'add readme'}


@pytest.fixture
def git_repo_timeline(tmp_path):
    """Git repo with commits spread across months/weeks for BACK-484 timeline tests.

    Commits (chronological, explicit timestamps):
      1. Alice — src/app.py   — 2026-01-05
      2. Bob   — src/app.py   — 2026-01-20
      3. Alice — src/app.py   — 2026-02-10
      4. Bob   — src/app.py   — 2026-02-25
      5. Alice — README.md    — 2026-03-01  (repo-only, outside src/)

    Expectations:
      src/app.py (file or src/ dir), bucket=month: 2026-01 (2 commits, 2 authors),
        2026-02 (2 commits, 2 authors) — 4 commits total, README excluded.
      repo, bucket=month: adds 2026-03 (1 commit, 1 author) — 5 commits total.
      src/app.py, bucket=week: 4 distinct weeks, 1 commit/1 author each.
    """
    if not PYGIT2_AVAILABLE:
        pytest.skip("pygit2 not available")

    import time

    repo_path = tmp_path / "timeline_repo"
    repo_path.mkdir()
    repo = pygit2.init_repository(str(repo_path))

    def epoch(y, m, d):
        return int(time.mktime((y, m, d, 12, 0, 0, 0, 0, -1)))

    def sig(name, email, t):
        return pygit2.Signature(name, email, time=t, offset=0)

    alice = lambda t: sig("Alice", "alice@example.com", t)
    bob = lambda t: sig("Bob", "bob@example.com", t)
    idx = repo.index

    def commit(author_sig, msg, parent_refs):
        idx.write()
        tree = idx.write_tree()
        ref = "refs/heads/master" if not parent_refs else "HEAD"
        repo.create_commit(ref, author_sig, author_sig, msg, tree, parent_refs)
        if not parent_refs:
            repo.set_head("refs/heads/master")

    (repo_path / "src").mkdir()

    (repo_path / "src" / "app.py").write_text("v1\n")
    idx.add("src/app.py")
    commit(alice(epoch(2026, 1, 5)), "app v1", [])

    (repo_path / "src" / "app.py").write_text("v2\n")
    idx.add("src/app.py")
    commit(bob(epoch(2026, 1, 20)), "app v2", [repo.head.target])

    (repo_path / "src" / "app.py").write_text("v3\n")
    idx.add("src/app.py")
    commit(alice(epoch(2026, 2, 10)), "app v3", [repo.head.target])

    (repo_path / "src" / "app.py").write_text("v4\n")
    idx.add("src/app.py")
    commit(bob(epoch(2026, 2, 25)), "app v4", [repo.head.target])

    (repo_path / "README.md").write_text("# Project\n")
    idx.add("README.md")
    commit(alice(epoch(2026, 3, 1)), "add readme", [repo.head.target])

    yield repo_path
    shutil.rmtree(repo_path, ignore_errors=True)


class TestTimeline:
    """Test git://<path>?type=history&bucket=week|month (BACK-484)."""

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_timeline_monthly(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline), subpath='src/app.py',
                              query={'type': 'history', 'bucket': 'month'})
        r = adapter.get_structure()
        assert r['type'] == 'git_timeline'
        assert r['contract_version'] == '1.1'
        assert r['source_type'] == 'file'
        assert r['path'] == 'src/app.py'
        assert r['bucket'] == 'month'
        assert r['commit_count'] == 4
        assert r['distinct_author_count'] == 2
        periods = {b['period']: b for b in r['buckets']}
        assert set(periods) == {'2026-01', '2026-02'}
        assert periods['2026-01']['commit_count'] == 2
        assert periods['2026-01']['author_count'] == 2
        assert periods['2026-02']['commit_count'] == 2

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_directory_timeline_monthly(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline), subpath='src/',
                              query={'type': 'history', 'bucket': 'month'})
        r = adapter.get_structure()
        assert r['source_type'] == 'directory'  # BACK-1761: was 'file'
        assert r['commit_count'] == 4  # README excluded, only src/app.py commits
        assert {b['period'] for b in r['buckets']} == {'2026-01', '2026-02'}

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_repo_timeline_monthly(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline),
                              query={'type': 'history', 'bucket': 'month'})
        r = adapter.get_structure()
        assert r['type'] == 'git_timeline'
        assert r['source_type'] == 'repository'
        assert r['path'] is None
        assert r['commit_count'] == 5  # includes the README commit
        periods = {b['period']: b for b in r['buckets']}
        assert set(periods) == {'2026-01', '2026-02', '2026-03'}
        assert periods['2026-03']['commit_count'] == 1
        assert periods['2026-03']['author_count'] == 1

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_timeline_weekly_has_four_distinct_weeks(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline), subpath='src/app.py',
                              query={'type': 'history', 'bucket': 'week'})
        r = adapter.get_structure()
        assert r['bucket'] == 'week'
        assert len(r['buckets']) == 4
        assert all(b['commit_count'] == 1 and b['author_count'] == 1 for b in r['buckets'])

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_timeline_invalid_bucket_raises(self, git_repo_timeline):
        """An invalid bucket is an invalid request, refused when the declarations bind (BACK-2724), not at analysis."""
        from reveal.errors import RequestValidationError
        with pytest.raises(RequestValidationError, match=r"bucket must be one of week, month, got 'year'"):
            GitAdapter(path=str(git_repo_timeline), subpath='src/app.py', query={'type': 'history', 'bucket': 'year'})

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_repo_timeline_invalid_bucket_raises(self, git_repo_timeline):
        from reveal.errors import RequestValidationError
        with pytest.raises(RequestValidationError, match=r"bucket must be one of"):
            GitAdapter(path=str(git_repo_timeline), query={'type': 'history', 'bucket': 'year'})

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_timeline_author_filter_composes(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline), subpath='src/app.py',
                              query={'type': 'history', 'bucket': 'month', 'author': 'Alice'})
        r = adapter.get_structure()
        assert r['commit_count'] == 2  # Alice's two app.py commits (Jan + Feb)
        assert r['distinct_author_count'] == 1

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_file_timeline_limit_caps_walk(self, git_repo_timeline):
        # GIT_SORT_TIME walks newest-first; limit=1 keeps only the Feb v4 commit (Bob)
        adapter = GitAdapter(path=str(git_repo_timeline), subpath='src/app.py',
                              query={'type': 'history', 'bucket': 'month', 'limit': '1'})
        r = adapter.get_structure()
        assert r['commit_count'] == 1
        assert r['buckets'] == [{'period': '2026-02', 'commit_count': 1, 'author_count': 1}]

    @pytest.mark.skipif(not PYGIT2_AVAILABLE, reason="pygit2 not available")
    def test_plain_history_unaffected_by_bucket_support(self, git_repo_timeline):
        adapter = GitAdapter(path=str(git_repo_timeline), subpath='src/app.py',
                              query={'type': 'history'})
        r = adapter.get_structure()
        assert r['type'] == 'git_file_history'
        assert len(r['commits']) == 4


class TestHistoryShapesRenderAsText:
    """BACK-1502: directory history and bucketed timelines fell through to the
    raw JSON envelope in text mode."""

    def _render(self, result, capsys):
        from reveal.adapters.git.renderer import GitRenderer
        GitRenderer.render_structure(result, format='text')
        return capsys.readouterr().out

    def test_directory_history(self, capsys):
        out = self._render({
            'type': 'git_directory_history', 'path': 'src', 'ref': 'HEAD', 'count': 1,
            'commits': [{'hash': 'abc1234', 'date': '2026-09-01 10:00:00', 'author': 'A', 'message': 'fix: x'}],
        }, capsys)
        assert out.startswith('Directory History: src @ HEAD')
        assert 'abc1234' in out and '"type"' not in out

    def test_timeline(self, capsys):
        out = self._render({
            'type': 'git_timeline', 'path': 'src', 'ref': 'HEAD', 'bucket': 'month',
            'buckets': [{'period': '2026-08', 'commit_count': 4, 'author_count': 2},
                        {'period': '2026-09', 'commit_count': 2, 'author_count': 1}],
            'commit_count': 6, 'distinct_author_count': 2,
        }, capsys)
        assert out.startswith('Timeline: src @ HEAD (per month)')
        assert '2026-08' in out and '4 commit(s)' in out and '"buckets"' not in out


class TestLimitAfterOffset:
    """BACK-1506: the commit walk stopped after `limit` commits and result
    control then skipped `offset` of them, so limit=3&offset=1 gave 2."""

    @pytest.fixture
    def repo(self, tmp_path, monkeypatch):
        import pygit2
        repo = pygit2.init_repository(str(tmp_path))
        sig = pygit2.Signature('T', 't@example.com')
        parents = []
        for i in range(5):
            (tmp_path / 'f.txt').write_text(f'{i}\n', encoding='utf-8')
            repo.index.add('f.txt')
            repo.index.write()
            oid = repo.create_commit('HEAD', sig, sig, f'c{i}', repo.index.write_tree(), parents)
            parents = [oid]
        monkeypatch.chdir(tmp_path)
        return tmp_path

    @staticmethod
    def _messages(commits):
        return [c['message'].strip() for c in commits]

    def test_file_history(self, repo):
        result = GitAdapter('f.txt', query={'type': 'history', 'limit': '3', 'offset': '1'}).get_structure()
        assert self._messages(result['commits']) == ['c3', 'c2', 'c1']

    def test_ref_history(self, repo):
        result = GitAdapter('.', query={'type': 'history', 'limit': '3', 'offset': '1'}).get_structure()
        assert self._messages(result['history']) == ['c3', 'c2', 'c1']

    def test_overview_recent_commits(self, repo):
        result = GitAdapter('.', query={'limit': '3', 'offset': '1'}).get_structure()
        assert self._messages(result['commits']['recent']) == ['c3', 'c2', 'c1']
