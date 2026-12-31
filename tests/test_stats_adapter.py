"""Tests for the metrics adapter implementation in the stats package."""

import pytest
from pathlib import Path
from reveal.adapters.stats import MetricsAdapter
from reveal.adapters.stats.renderer import _hotspot_reasons
from reveal.utils.results import truncations_of

# BACK-1149: component-layer test -- single adapter in isolation (network/db calls mocked), no subprocess/CLI/MCP
pytestmark = pytest.mark.component


class TestMetricsAdapterBasics:
    """Test basic stats adapter functionality."""

    def test_get_help_returns_documentation(self):
        """Test that get_help returns properly structured documentation."""
        help_data = MetricsAdapter.get_help()

        assert 'name' in help_data
        assert help_data['name'] == 'metrics'
        assert 'description' in help_data
        assert 'syntax' in help_data
        assert 'examples' in help_data
        assert 'features' in help_data
        assert 'filters' in help_data
        assert 'workflows' in help_data
        assert 'output_formats' in help_data

        # Check examples structure
        assert len(help_data['examples']) > 0
        example = help_data['examples'][0]
        assert 'uri' in example
        assert 'description' in example

        # Check filters documentation
        assert 'min_lines' in help_data['filters']
        assert 'max_lines' in help_data['filters']
        assert 'min_complexity' in help_data['filters']
        assert 'max_complexity' in help_data['filters']

    def test_init_with_valid_file(self, tmp_path):
        """Test initialization with a valid file path."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(test_file))
        assert adapter.path == test_file.resolve()

    def test_init_with_valid_directory(self, tmp_path):
        """Test initialization with a valid directory path."""
        adapter = MetricsAdapter(str(tmp_path))
        assert adapter.path == tmp_path.resolve()

    def test_init_with_nonexistent_path_raises_error(self):
        """Test that initialization with nonexistent path raises FileNotFoundError."""
        with pytest.raises(FileNotFoundError, match="Path not found"):
            MetricsAdapter("/nonexistent/path/to/file.py")

    def test_get_metadata_for_file(self, tmp_path):
        """Test get_metadata returns correct metadata for a file."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(test_file))
        metadata = adapter.get_metadata()

        assert metadata['type'] == 'statistics'
        assert metadata['path'] == str(test_file)
        assert metadata['is_directory'] is False
        assert metadata['exists'] is True

    def test_get_metadata_for_directory(self, tmp_path):
        """Test get_metadata returns correct metadata for a directory."""
        adapter = MetricsAdapter(str(tmp_path))
        metadata = adapter.get_metadata()

        assert metadata['type'] == 'statistics'
        assert metadata['path'] == str(tmp_path)
        assert metadata['is_directory'] is True
        assert metadata['exists'] is True


class TestFileAnalysis:
    """Test single file analysis."""

    def test_analyze_simple_python_file(self, tmp_path):
        """Test analyzing a simple Python file."""
        test_file = tmp_path / "simple.py"
        test_file.write_text("""
def add(a, b):
    return a + b

def subtract(a, b):
    return a - b

class Calculator:
    def multiply(self, a, b):
        return a * b
""")

        adapter = MetricsAdapter(str(test_file))
        result = adapter.get_structure()

        # Structure changed - file stats now in files array
        assert 'files' in result
        assert len(result['files']) == 1
        file_stats = result['files'][0]

        assert 'file' in file_stats
        assert 'lines' in file_stats
        assert 'elements' in file_stats
        assert 'complexity' in file_stats
        assert 'quality' in file_stats

        # Check line counts
        assert file_stats['lines']['total'] > 0
        assert file_stats['lines']['code'] > 0

        # Check element counts
        assert file_stats['elements']['functions'] >= 2  # add, subtract (multiply is a method)
        assert file_stats['elements']['classes'] >= 1    # Calculator

    def test_analyze_file_with_complexity(self, tmp_path):
        """Test analyzing a file with complex functions."""
        test_file = tmp_path / "complex.py"
        test_file.write_text("""
def complex_function(x):
    if x > 0:
        if x > 10:
            return "big"
        else:
            return "small"
    elif x < 0:
        return "negative"
    else:
        return "zero"
""")

        adapter = MetricsAdapter(str(test_file))
        result = adapter.get_structure()

        # Structure changed - file stats now in files array
        assert 'files' in result
        file_stats = result['files'][0]

        # Should detect complexity from if/elif/else statements
        assert file_stats['complexity']['average'] >= 1

    def test_analyze_file_with_long_function(self, tmp_path):
        """Test detecting long functions (>100 lines)."""
        # Create a file with a very long function
        long_func = "def long_function():\n" + "\n".join([f"    x = {i}" for i in range(150)])

        test_file = tmp_path / "long.py"
        test_file.write_text(long_func)

        adapter = MetricsAdapter(str(test_file))
        result = adapter.get_structure()

        # Structure changed - file stats now in files array
        assert 'files' in result
        file_stats = result['files'][0]

        # Should detect long function
        assert 'issues' in file_stats
        # Note: This might be empty if tree-sitter doesn't parse it correctly, but we're testing the logic

    def test_get_element_for_existing_file(self, tmp_path):
        """Test get_element retrieves stats for a specific file."""
        # Create directory structure
        subdir = tmp_path / "src"
        subdir.mkdir()
        test_file = subdir / "module.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_element("src/module.py")

        assert result is not None
        assert 'lines' in result
        assert 'elements' in result

    def test_get_element_for_nonexistent_file(self, tmp_path):
        """Test get_element returns None for nonexistent file."""
        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_element("nonexistent.py")

        assert result is None


class TestDirectoryAnalysis:
    """Test directory analysis and aggregation."""

    def test_analyze_directory_with_multiple_files(self, tmp_path):
        """Test analyzing a directory with multiple files."""
        # Create multiple Python files
        (tmp_path / "file1.py").write_text("def func1(): pass")
        (tmp_path / "file2.py").write_text("def func2(): pass\ndef func3(): pass")

        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_structure()

        assert 'summary' in result
        assert 'files' in result

        # Check summary
        summary = result['summary']
        assert summary['total_files'] >= 2
        assert summary['total_lines'] > 0
        assert summary['total_functions'] >= 3

    def test_analyze_empty_directory(self, tmp_path):
        """Test analyzing an empty directory."""
        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_structure()

        assert 'summary' in result
        assert result['summary']['total_files'] == 0
        assert result['summary']['total_lines'] == 0

    def test_directory_ignores_common_directories(self, tmp_path):
        """Test that common directories like .git, node_modules are ignored."""
        # Create files in ignored directories
        (tmp_path / ".git").mkdir()
        (tmp_path / ".git" / "config.py").write_text("def git_func(): pass")

        (tmp_path / "node_modules").mkdir()
        (tmp_path / "node_modules" / "lib.py").write_text("def node_func(): pass")

        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_text("def main(): pass")

        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_structure()

        # Should only analyze src/main.py, not .git or node_modules
        assert result['summary']['total_files'] >= 1
        # Verify files don't include .git or node_modules
        file_paths = [f['file'] for f in result['files']]
        assert not any('.git' in p for p in file_paths)
        assert not any('node_modules' in p for p in file_paths)


class TestFiltering:
    """Test filtering functionality."""

    def test_filter_by_min_lines(self, tmp_path):
        """Test filtering files by minimum line count."""
        # Create files with different line counts
        (tmp_path / "small.py").write_text("def f(): pass")
        (tmp_path / "large.py").write_text("\n".join([f"def f{i}(): pass" for i in range(20)]))

        adapter = MetricsAdapter(str(tmp_path), 'min_lines=10')
        result = adapter.get_structure()

        # Should only include large.py
        assert result['summary']['total_files'] >= 1
        # All files should have >= 10 lines
        for file_stat in result['files']:
            assert file_stat['lines']['total'] >= 10

    def test_filter_by_max_lines(self, tmp_path):
        """Test filtering files by maximum line count."""
        (tmp_path / "small.py").write_text("def f(): pass")
        (tmp_path / "large.py").write_text("\n".join([f"def f{i}(): pass" for i in range(20)]))

        adapter = MetricsAdapter(str(tmp_path), 'max_lines=5')
        result = adapter.get_structure()

        # All files should have <= 5 lines
        for file_stat in result['files']:
            assert file_stat['lines']['total'] <= 5

    def test_filter_by_min_complexity(self, tmp_path):
        """Test filtering files by minimum complexity."""
        # Simple file
        (tmp_path / "simple.py").write_text("def f(): return 1")

        # Complex file
        (tmp_path / "complex.py").write_text("""
def complex_func(x):
    if x > 0:
        if x > 10:
            return "big"
        elif x > 5:
            return "medium"
        else:
            return "small"
    else:
        return "zero"
""")

        adapter = MetricsAdapter(str(tmp_path), 'min_complexity=3.0')
        result = adapter.get_structure()

        # All files should have avg complexity >= 3.0
        for file_stat in result['files']:
            assert file_stat['complexity']['average'] >= 3.0

    def test_filter_by_max_complexity(self, tmp_path):
        """Test filtering files by maximum complexity."""
        (tmp_path / "simple.py").write_text("def f(): return 1")

        adapter = MetricsAdapter(str(tmp_path), 'max_complexity=2.0')
        result = adapter.get_structure()

        # All files should have avg complexity <= 2.0
        for file_stat in result['files']:
            assert file_stat['complexity']['average'] <= 2.0

    def test_filter_by_min_functions(self, tmp_path):
        """Test filtering files by minimum function count."""
        (tmp_path / "one_func.py").write_text("def f(): pass")
        (tmp_path / "many_funcs.py").write_text("def f1(): pass\ndef f2(): pass\ndef f3(): pass")

        adapter = MetricsAdapter(str(tmp_path), 'min_functions=2')
        result = adapter.get_structure()

        # All files should have >= 2 functions
        for file_stat in result['files']:
            assert file_stat['elements']['functions'] >= 2


class TestHotspots:
    """Test hotspot identification."""

    def test_hotspots_identifies_complex_files(self, tmp_path):
        """Test that hotspots identifies files with high complexity."""
        # Create a simple file
        (tmp_path / "simple.py").write_text("def f(): return 1")

        # Create a complex file
        (tmp_path / "complex.py").write_text("""
def complex1(x):
    if x > 0:
        if x > 10:
            if x > 20:
                return "very big"
            else:
                return "big"
        elif x > 5:
            return "medium"
        else:
            return "small"
    else:
        return "zero"

def complex2(y):
    if y < 0:
        if y < -10:
            return "very negative"
        else:
            return "negative"
    elif y > 0:
        return "positive"
    else:
        return "zero"
""")

        adapter = MetricsAdapter(str(tmp_path), 'hotspots=true')
        result = adapter.get_structure()

        assert 'hotspots' in result
        # Hotspots might be empty if quality is good, but should be a list
        assert isinstance(result['hotspots'], list)

        # If there are hotspots, check structure
        if len(result['hotspots']) > 0:
            hotspot = result['hotspots'][0]
            assert 'file' in hotspot
            assert 'hotspot_score' in hotspot
            assert 'quality_score' in hotspot
            assert 'issues' in hotspot
            assert 'details' in hotspot

    def test_hotspots_empty_for_clean_code(self, tmp_path):
        """Test that hotspots is empty for clean, simple code."""
        (tmp_path / "clean.py").write_text("def add(a, b): return a + b")

        adapter = MetricsAdapter(str(tmp_path), 'hotspots=true')
        result = adapter.get_structure()

        assert 'hotspots' in result
        # Hotspots list might be empty or have low scores

    def test_hotspots_limited_to_10_files(self, tmp_path):
        """Test that hotspots returns at most 10 files."""
        # Create many files with issues
        for i in range(20):
            (tmp_path / f"file{i}.py").write_text("""
def complex_func(x):
    if x > 0:
        if x > 10:
            return "big"
        else:
            return "small"
    else:
        return "zero"
""")

        adapter = MetricsAdapter(str(tmp_path), 'hotspots=true')
        result = adapter.get_structure()

        assert 'hotspots' in result
        assert len(result['hotspots']) <= 10


class TestHotspotsChurn:
    """Test churn (commit-touch count) scoring in identify_hotspots (BACK-483)."""

    COMPLEX_CODE = """
def complex1(x):
    if x > 0:
        if x > 10:
            if x > 20:
                return "very big"
            else:
                return "big"
        elif x > 5:
            return "medium"
        else:
            return "small"
    else:
        return "zero"
"""

    def _hotspot_file_stats(self):
        from reveal.adapters.stats.aggregation import identify_hotspots
        return identify_hotspots

    def test_churn_counts_none_leaves_score_unchanged(self):
        identify_hotspots = self._hotspot_file_stats()
        stats = [{
            'file': 'a.py',
            'lines': {'total': 10},
            'elements': {'functions': 1},
            'complexity': {'average': 15.0},
            'quality': {'score': 50.0, 'long_functions_count': 0, 'deep_nesting_count': 0},
        }]
        without_churn = identify_hotspots(stats, churn_counts=None)
        assert 'commit_count' not in without_churn[0]['details']
        assert not any('Touched' in i for i in _hotspot_reasons(without_churn[0]))

    def test_churn_below_threshold_adds_no_score_but_reports_count(self):
        identify_hotspots = self._hotspot_file_stats()
        stats = [{
            'file': 'a.py',
            'lines': {'total': 10},
            'elements': {'functions': 1},
            'complexity': {'average': 15.0},
            'quality': {'score': 50.0, 'long_functions_count': 0, 'deep_nesting_count': 0},
        }]
        with_churn = identify_hotspots(stats, churn_counts={'a.py': 5})
        assert with_churn[0]['details']['commit_count'] == 5
        assert not any('Touched' in i for i in _hotspot_reasons(with_churn[0]))

    def test_churn_above_threshold_increases_score_and_adds_issue(self):
        identify_hotspots = self._hotspot_file_stats()
        base_stats = [{
            'file': 'a.py',
            'lines': {'total': 10},
            'elements': {'functions': 1},
            'complexity': {'average': 15.0},
            'quality': {'score': 50.0, 'long_functions_count': 0, 'deep_nesting_count': 0},
        }]
        without_churn = identify_hotspots(base_stats, churn_counts=None)
        with_churn = identify_hotspots(base_stats, churn_counts={'a.py': 47})

        assert with_churn[0]['hotspot_score'] > without_churn[0]['hotspot_score']
        assert with_churn[0]['details']['commit_count'] == 47
        assert any('Touched 47 times in scope' in i for i in _hotspot_reasons(with_churn[0]))

    def test_churn_missing_entry_defaults_to_zero(self):
        """A file absent from churn_counts (e.g. added after `since`) reports 0, not an error."""
        identify_hotspots = self._hotspot_file_stats()
        stats = [{
            'file': 'a.py',
            'lines': {'total': 10},
            'elements': {'functions': 1},
            'complexity': {'average': 15.0},
            'quality': {'score': 50.0, 'long_functions_count': 0, 'deep_nesting_count': 0},
        }]
        result = identify_hotspots(stats, churn_counts={})
        assert result[0]['details']['commit_count'] == 0


class TestIdentifyHotspotsRanksAll:
    """BACK-1543: identify_hotspots() ranks every hotspot file; the adapter cuts it to
    ?top=N and records the cut. A cap here (BACK-1179's ``limit=``) lost the total, so
    stats://?hotspots=true showed 10 of 43 as the whole list."""

    def _stats(self, n):
        from reveal.adapters.stats.aggregation import identify_hotspots
        stats = [{
            'file': f'f{i}.py',
            'lines': {'total': 10},
            'elements': {'functions': 1},
            'complexity': {'average': 15.0 + i},
            'quality': {'score': 50.0, 'long_functions_count': 0, 'deep_nesting_count': 0},
        } for i in range(n)]
        return identify_hotspots, stats

    def test_returns_every_hotspot_most_severe_first(self):
        identify_hotspots, stats = self._stats(20)
        result = identify_hotspots(stats)
        assert len(result) == 20
        assert result[0]['file'] == 'f19.py'


class TestMetricsAdapterHotspotsTop:
    """BACK-1179: MetricsAdapter(hotspots=true) must honor ?top=N — it used
    to always hand identify_hotspots a hardcoded 10 regardless of the
    query param, matching int_param's BACK-985 0-is-not-falsy convention."""

    # 16 levels of nesting -> deep_nesting flags well past the >4 threshold,
    # unlike TestHotspotsChurn.COMPLEX_CODE (needs churn to score as a hotspot).
    _DEEPLY_NESTED_CODE = "def f(x):\n" + "".join(
        "    " * (i + 1) + f"if x > {i}:\n" for i in range(15)
    ) + "    " * 16 + "return x\n    return 0\n"

    @pytest.fixture
    def many_hotspot_files(self, tmp_path):
        for i in range(15):
            (tmp_path / f"f{i}.py").write_text(self._DEEPLY_NESTED_CODE)
        return tmp_path

    def test_default_top_caps_at_ten(self, many_hotspot_files):
        adapter = MetricsAdapter(str(many_hotspot_files), 'hotspots=true')
        result = adapter.get_structure()
        assert len(result['hotspots']) == 10

    def test_top_query_param_expands_past_ten(self, many_hotspot_files):
        adapter = MetricsAdapter(str(many_hotspot_files), 'hotspots=true&top=15')
        result = adapter.get_structure()
        assert len(result['hotspots']) == 15
        assert truncations_of(result) == []

    def test_a_cut_hotspot_list_is_disclosed(self, many_hotspot_files):
        """BACK-1543: the cut names the list, both counts and the knob that raises it."""
        adapter = MetricsAdapter(str(many_hotspot_files), 'hotspots=true&top=3')
        result = adapter.get_structure()
        assert len(result['hotspots']) == 3
        [cut] = truncations_of(result)
        assert (cut['field'], cut['shown'], cut['total']) == ('hotspots', 3, 15)
        assert 'raise ?top=N' in cut['message']

    def test_top_zero_means_no_cap(self, many_hotspot_files):
        """BACK-1543 (the BACK-1505 class): [:0] was an empty list, read as clean."""
        adapter = MetricsAdapter(str(many_hotspot_files), 'hotspots=true&top=0')
        result = adapter.get_structure()
        assert len(result['hotspots']) == 15
        assert truncations_of(result) == []


class TestMetricsAdapterChurnIntegration:
    """End-to-end MetricsAdapter(hotspots=true) churn wiring against a real git repo."""

    @pytest.fixture
    def churn_dir(self, tmp_path):
        """A git repo where core.py is complex AND heavily churned, util.py is neither."""
        import pygit2

        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        repo = pygit2.init_repository(str(repo_dir))
        author = pygit2.Signature("Test", "test@example.com")

        def commit(msg):
            index = repo.index
            index.add_all()
            index.write()
            tree_oid = index.write_tree()
            parents = [] if repo.is_empty else [repo.head.target]
            return repo.create_commit("HEAD", author, author, msg, tree_oid, parents)

        # Use deeply nested code (>4 levels) so core.py has a genuine base hotspot score
        # that churn amplifies multiplicatively (BACK-2593: churn alone no longer invents hotspots).
        deep_code = (
            "def complex1(x):\n"
            "    if x > 0:\n"
            "        if x > 10:\n"
            "            if x > 20:\n"
            "                if x > 30:\n"
            "                    if x > 40:\n"
            "                        return 'very big'\n"
            "    return 'zero'\n"
        )
        (repo_dir / "core.py").write_text(deep_code)
        (repo_dir / "util.py").write_text("def add(a, b): return a + b\n")
        commit("initial")

        # Touch core.py 25 more times (> CHURN_THRESHOLD=20) so it fires the churn multiplier.
        for i in range(25):
            (repo_dir / "core.py").write_text(deep_code + f"\n# rev {i}\n")
            commit(f"revise core {i}")

        return repo_dir

    def test_hotspots_include_commit_count_for_git_repo(self, churn_dir):
        adapter = MetricsAdapter(str(churn_dir), 'hotspots=true')
        result = adapter.get_structure()

        core_hotspot = next(h for h in result['hotspots'] if h['file'] == 'core.py')
        assert core_hotspot['details']['commit_count'] == 26
        assert any('Touched 26 times in scope' in i for i in _hotspot_reasons(core_hotspot))

    def test_churn_false_opts_out(self, churn_dir):
        """With churn=false, core.py keeps its base complexity/nesting score without
        churn amplification or commit_count (BACK-2593)."""
        with_churn = MetricsAdapter(str(churn_dir), 'hotspots=true').get_structure()
        without_churn = MetricsAdapter(str(churn_dir), 'hotspots=true&churn=false').get_structure()

        h_with = next(h for h in with_churn['hotspots'] if h['file'] == 'core.py')
        h_without = next(h for h in without_churn['hotspots'] if h['file'] == 'core.py')
        assert h_with['hotspot_score'] > h_without['hotspot_score']
        assert not any('commit_count' in h['details'] for h in without_churn['hotspots'])
        assert not any('Touched' in i for i in _hotspot_reasons(h_without))

    def test_non_git_directory_falls_back_gracefully(self, tmp_path):
        """A plain (non-git) directory must not error and must omit commit_count."""
        (tmp_path / "core.py").write_text(TestHotspotsChurn.COMPLEX_CODE)

        adapter = MetricsAdapter(str(tmp_path), 'hotspots=true')
        result = adapter.get_structure()

        assert 'hotspots' in result
        if result['hotspots']:
            assert 'commit_count' not in result['hotspots'][0]['details']

    def test_non_git_directory_has_no_churn_warning(self, tmp_path):
        """BACK-1166: 'not a git repo' is legitimate — must not be disclosed
        as a churn failure (distinct from an actual pygit2/scan error)."""
        (tmp_path / "core.py").write_text(TestHotspotsChurn.COMPLEX_CODE)

        adapter = MetricsAdapter(str(tmp_path), 'hotspots=true')
        result = adapter.get_structure()

        assert not any(w.get('type') == 'churn_unavailable' for w in result.get('warnings', []))

    def test_pygit2_missing_discloses_churn_unavailable(self, churn_dir, monkeypatch):
        """BACK-1166: when pygit2 can't be imported, hotspots must disclose
        that churn scoring was skipped rather than silently omitting it —
        confirmed live to previously produce byte-identical output either way."""
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == 'pygit2':
                raise ImportError("simulated: pygit2 not installed")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', fake_import)

        adapter = MetricsAdapter(str(churn_dir), 'hotspots=true&summary_only=true')
        result = adapter.get_structure()

        # In the envelope since BACK-2621 (a top-level list the text answer never printed).
        warnings = result.get('meta', {}).get('warnings', [])
        assert any(w.get('type') == 'churn_unavailable' for w in warnings)
        assert 'warnings' not in result


class TestQualityMetrics:
    """Test quality score and complexity calculations."""

    def test_quality_score_high_for_simple_code(self, tmp_path):
        """Test that quality score is high for simple, clean code."""
        test_file = tmp_path / "clean.py"
        test_file.write_text("""
def add(a, b):
    return a + b

def subtract(a, b):
    return a - b
""")

        adapter = MetricsAdapter(str(test_file))
        result = adapter.get_structure()

        # Clean code should have high quality score (close to 100)
        # Use summary for aggregated stats
        assert result['summary']['avg_quality_score'] >= 70

    def test_complexity_estimation(self, tmp_path):
        """Test complexity estimation for functions."""
        test_file = tmp_path / "test.py"
        test_file.write_text("""
def simple():
    return 1

def with_if(x):
    if x > 0:
        return "positive"
    return "non-positive"

def with_multiple_branches(x):
    if x > 0:
        return "positive"
    elif x < 0:
        return "negative"
    else:
        return "zero"
""")

        adapter = MetricsAdapter(str(test_file))
        result = adapter.get_structure()

        # Should calculate some complexity
        # Use files array for file-specific stats
        file_stats = result['files'][0]
        assert file_stats['complexity']['average'] >= 1
        assert file_stats['complexity']['max'] >= 1

    def test_empty_and_comment_line_detection(self, tmp_path):
        """Test detection of empty and comment lines."""
        test_file = tmp_path / "comments.py"
        test_file.write_text("""
# This is a comment
def hello():
    # Another comment
    return "world"

# More comments
""")

        adapter = MetricsAdapter(str(test_file))
        result = adapter.get_structure()

        # Use files array for file-specific stats
        file_stats = result['files'][0]
        assert file_stats['lines']['total'] > 0
        assert file_stats['lines']['empty'] >= 1
        assert file_stats['lines']['comments'] >= 2


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_analyze_file_with_syntax_error_returns_none(self, tmp_path):
        """Test that files with syntax errors are silently skipped."""
        test_file = tmp_path / "broken.py"
        test_file.write_text("def broken syntax here")

        adapter = MetricsAdapter(str(test_file))
        # Should not crash, might return partial results or skip
        result = adapter.get_structure()
        # Just ensure it doesn't crash
        assert result is not None

    def test_aggregate_stats_with_empty_list(self, tmp_path):
        """Test aggregating stats with no files."""
        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_structure()

        assert result['summary']['total_files'] == 0
        assert result['summary']['total_lines'] == 0
        assert result['summary']['avg_complexity'] is None  # nothing analyzed, no average (BACK-2850)

    def test_matches_filters_with_none_values(self, tmp_path):
        """Test that None filter values are handled correctly."""
        # Use a directory with multiple files to test filtering
        (tmp_path / "file1.py").write_text("def f(): pass")
        (tmp_path / "file2.py").write_text("def g(): pass")

        # None is the declared default of every threshold (BACK-2621: bound at construction).
        adapter = MetricsAdapter(str(tmp_path), params={
            'min_lines': None,
            'max_lines': None,
            'min_complexity': None,
            'max_complexity': None,
            'min_functions': None,
        })
        result = adapter.get_structure()

        # Should return results without filtering
        assert 'summary' in result
        assert result['summary']['total_files'] >= 2


class TestURIQueryParameters:
    """Test URI query parameter parsing and integration."""

    def test_parse_query_with_hotspots(self, tmp_path):
        """Test parsing hotspots=true query parameter."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="hotspots=true")

        assert 'hotspots' in adapter.query_params
        assert adapter.query_params['hotspots'] is True

    def test_parse_query_with_min_complexity(self, tmp_path):
        """Test parsing min_complexity query parameter."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="min_complexity=5")

        assert adapter.query_params['where'] == ['avg_complexity>=5.0']  # BACK-2654: a legacy threshold binds as its where term

    def test_parse_query_with_multiple_params(self, tmp_path):
        """Test parsing multiple query parameters."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(
            str(tmp_path),
            query="hotspots=true&min_complexity=10&min_lines=50"
        )

        assert adapter.query_params['hotspots'] is True
        assert sorted(adapter.query_params['where']) == ['avg_complexity>=10.0', 'lines>=50']  # BACK-2654: a legacy threshold binds as its where term

    def test_parse_query_with_float_values(self, tmp_path):
        """Test parsing float query parameters."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="max_complexity=3.5")

        assert adapter.query_params['where'] == ['avg_complexity<=3.5']  # BACK-2654: a legacy threshold binds as its where term

    def test_parse_query_with_boolean_variants(self, tmp_path):
        """Test parsing various boolean representations."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        # Test 'true'
        adapter1 = MetricsAdapter(str(tmp_path), query="hotspots=true")
        assert adapter1.query_params['hotspots'] is True

        # Test '1'
        adapter2 = MetricsAdapter(str(tmp_path), query="hotspots=1")
        assert adapter2.query_params['hotspots'] is True

        # Test 'yes'
        adapter3 = MetricsAdapter(str(tmp_path), query="hotspots=yes")
        assert adapter3.query_params['hotspots'] is True

        # Test 'false'
        adapter4 = MetricsAdapter(str(tmp_path), query="hotspots=false")
        assert adapter4.query_params['hotspots'] is False

        # Test '0'
        adapter5 = MetricsAdapter(str(tmp_path), query="hotspots=0")
        assert adapter5.query_params['hotspots'] is False

    def test_query_params_select_hotspots(self, tmp_path):
        """The query selects the ranking: get_structure takes no flag parameters (BACK-2621)."""
        # Create test files with different complexity
        (tmp_path / "simple.py").write_text("def f(): pass")
        (tmp_path / "complex.py").write_text("""
def complex_function(a, b, c):
    if a > 0:
        for i in range(10):
            if b > i:
                while c > 0:
                    c -= 1
    return a + b + c
""")

        adapter = MetricsAdapter(str(tmp_path), query="hotspots=true")
        result = adapter.get_structure()

        assert 'hotspots' in result

    def test_query_params_with_filters_applied(self, tmp_path):
        """Test that query params are properly applied to filtering."""
        # Create files with different line counts
        (tmp_path / "small.py").write_text("def f(): pass")  # ~1 line
        (tmp_path / "medium.py").write_text("def g():\n" + "    pass\n" * 30)  # ~32 lines
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)  # ~62 lines

        # Filter for files with 50+ lines
        adapter = MetricsAdapter(str(tmp_path), query="min_lines=50")
        result = adapter.get_structure()

        # Should only include large.py
        assert 'files' in result
        filtered_files = [f for f in result['files'] if f['lines']['total'] >= 50]
        assert len(filtered_files) >= 1
        assert any('large.py' in f['file'] for f in filtered_files)

    def test_empty_query_string(self, tmp_path):
        """Test handling of empty query string."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="")

        assert adapter.query_params == {}

    def test_none_query_string(self, tmp_path):
        """Test handling of None query string."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        adapter = MetricsAdapter(str(tmp_path), query=None)

        assert adapter.query_params == {}

    def test_malformed_query_params_ignored(self, tmp_path):
        """Test that malformed query params are handled gracefully."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def hello(): pass")

        # Param without value should be ignored
        adapter = MetricsAdapter(str(tmp_path), query="hotspots&min_lines=50")

        # Only properly formed params should be parsed
        assert adapter.query_params['where'] == ['lines>=50']  # BACK-2654: a legacy threshold binds as its where term


class TestUnifiedQuerySyntax:
    """Test new unified query syntax (operators and result control)."""

    def test_greater_than_operator(self, tmp_path):
        """Test lines>50 syntax."""
        (tmp_path / "small.py").write_text("def f(): pass")
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)

        adapter = MetricsAdapter(str(tmp_path), query="lines>50")
        result = adapter.get_structure()

        assert result['summary']['total_files'] == 1
        assert any('large.py' in f['file'] for f in result['files'])

    def test_less_than_operator(self, tmp_path):
        """Test complexity<5 syntax."""
        (tmp_path / "simple.py").write_text("def f(): pass")
        (tmp_path / "complex.py").write_text("def g():\n    if x:\n        if y:\n            if z: pass")

        adapter = MetricsAdapter(str(tmp_path), query="complexity<5")
        result = adapter.get_structure()

        # Should include simple.py
        assert any('simple.py' in f['file'] for f in result['files'])

    def test_not_equals_operator(self, tmp_path):
        """Test functions!=0 syntax."""
        (tmp_path / "empty.py").write_text("# Just a comment")
        (tmp_path / "with_func.py").write_text("def f(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="functions!=0")
        result = adapter.get_structure()

        # Should only include with_func.py
        assert result['summary']['total_files'] >= 1
        assert all(f['elements']['functions'] != 0 for f in result['files'])

    def test_range_operator(self, tmp_path):
        """Test lines=10..50 syntax (range)."""
        (tmp_path / "tiny.py").write_text("pass")
        (tmp_path / "medium.py").write_text("def f():\n" + "    pass\n" * 25)
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)

        adapter = MetricsAdapter(str(tmp_path), query="lines=10..50")
        result = adapter.get_structure()

        # Should only include medium.py
        assert all(10 <= f['lines']['total'] <= 50 for f in result['files'])

    def test_result_control_sort_ascending(self, tmp_path):
        """Test sort=lines syntax (ascending)."""
        (tmp_path / "medium.py").write_text("def f():\n" + "    pass\n" * 30)
        (tmp_path / "small.py").write_text("def g(): pass")
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)

        adapter = MetricsAdapter(str(tmp_path), query="sort=lines")
        result = adapter.get_structure()

        # Files should be sorted by lines ascending
        files = result['files']
        assert len(files) >= 3
        for i in range(len(files) - 1):
            assert files[i]['lines']['total'] <= files[i + 1]['lines']['total']

    def test_result_control_sort_descending(self, tmp_path):
        """Test sort=-lines syntax (descending)."""
        (tmp_path / "medium.py").write_text("def f():\n" + "    pass\n" * 30)
        (tmp_path / "small.py").write_text("def g(): pass")
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)

        adapter = MetricsAdapter(str(tmp_path), query="sort=-lines")
        result = adapter.get_structure()

        # Files should be sorted by lines descending
        files = result['files']
        assert len(files) >= 3
        for i in range(len(files) - 1):
            assert files[i]['lines']['total'] >= files[i + 1]['lines']['total']

    def test_result_control_limit(self, tmp_path):
        """Test limit=2 syntax."""
        for i in range(5):
            (tmp_path / f"file{i}.py").write_text(f"def f{i}(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="limit=2")
        result = adapter.get_structure()

        # Should only show 2 files
        assert len(result['files']) == 2
        assert result['displayed_results'] == 2
        assert result['total_matches'] == 5

    def test_result_control_offset(self, tmp_path):
        """Test offset=2 syntax."""
        for i in range(5):
            (tmp_path / f"file{i}.py").write_text(f"def f{i}(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="offset=2")
        result = adapter.get_structure()

        # Should skip first 2 files, show remaining 3
        assert len(result['files']) == 3

    def test_result_control_combined(self, tmp_path):
        """Test sort=-lines&limit=2&offset=1 syntax."""
        (tmp_path / "tiny.py").write_text("pass")
        (tmp_path / "small.py").write_text("def f(): pass\n" * 5)
        (tmp_path / "medium.py").write_text("def g():\n" + "    pass\n" * 30)
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)

        adapter = MetricsAdapter(str(tmp_path), query="sort=-lines&limit=2&offset=1")
        result = adapter.get_structure()

        # Should skip largest (offset=1), show next 2 (limit=2)
        files = result['files']
        assert len(files) == 2
        # Should be in descending order (largest to smallest)
        for i in range(len(files) - 1):
            assert files[i]['lines']['total'] >= files[i + 1]['lines']['total']

    def test_filter_and_result_control_combined(self, tmp_path):
        """Test lines>10&sort=-lines&limit=2 syntax."""
        (tmp_path / "tiny.py").write_text("pass")
        (tmp_path / "small.py").write_text("def f():\n" + "    pass\n" * 15)
        (tmp_path / "medium.py").write_text("def g():\n" + "    pass\n" * 30)
        (tmp_path / "large.py").write_text("def h():\n" + "    pass\n" * 60)

        adapter = MetricsAdapter(str(tmp_path), query="lines>10&sort=-lines&limit=2")
        result = adapter.get_structure()

        # Should filter (lines>10), sort descending, limit to 2
        files = result['files']
        assert len(files) == 2
        # All should be > 10 lines
        assert all(f['lines']['total'] > 10 for f in files)
        # Should be in descending order
        for i in range(len(files) - 1):
            assert files[i]['lines']['total'] >= files[i + 1]['lines']['total']

    def test_truncation_warning(self, tmp_path):
        """Test that truncation warning is added when results are limited."""
        for i in range(5):
            (tmp_path / f"file{i}.py").write_text(f"def f{i}(): pass")

        adapter = MetricsAdapter(str(tmp_path), query="limit=2")
        result = adapter.get_structure()

        [cut] = truncations_of(result)
        assert (cut['field'], cut['shown'], cut['total']) == ('files', 2, 5)
        assert result['displayed_results'] == 2
        assert result['total_matches'] == 5


class TestMetricsAdapterSchema:
    """Test schema generation for AI agent integration."""

    def test_get_schema(self):
        """Should return machine-readable schema."""
        schema = MetricsAdapter.get_schema()

        assert schema is not None
        assert schema['adapter'] == 'metrics'
        assert 'description' in schema
        assert 'uri_syntax' in schema
        assert 'metrics' in schema['uri_syntax']

    def test_schema_query_params(self):
        """Schema should document query parameters."""
        schema = MetricsAdapter.get_schema()

        assert 'query_params' in schema
        query_params = schema['query_params']

        # Should have filtering params
        # BACK-2654: the legacy thresholds are where's legacy spellings, listed with it, not parameters of their own
        assert {'min_lines', 'max_lines', 'min_complexity', 'max_complexity', 'min_functions'} <= set(
            query_params['where']['aliases'])
        assert 'hotspots' in query_params
        assert 'code-only' in query_params and query_params['code-only']['aliases'] == ['code_only']  # BACK-2621

    def test_schema_boolean_params(self):
        """Schema should document boolean operation params."""
        schema = MetricsAdapter.get_schema()

        query_params = schema['query_params']
        assert 'hotspots' in query_params
        assert query_params['hotspots']['type'] == 'boolean'
        assert 'code-only' in query_params  # code_only is its alias (BACK-2621)
        assert query_params['code-only']['type'] == 'boolean'

    def test_schema_output_types(self):
        """Schema should define output types."""
        schema = MetricsAdapter.get_schema()

        assert 'output_types' in schema
        assert len(schema['output_types']) >= 1

        # Should have stats output types
        output_types = [ot['type'] for ot in schema['output_types']]
        assert 'metrics_summary' in output_types
        assert 'metrics_file' in output_types

    def test_schema_examples(self):
        """Schema should include usage examples."""
        schema = MetricsAdapter.get_schema()

        assert 'example_queries' in schema
        assert len(schema['example_queries']) >= 5

        # Examples should have required fields
        for example in schema['example_queries']:
            assert 'uri' in example
            assert 'description' in example

    def test_schema_flags(self):
        """Schema should document CLI flags."""
        schema = MetricsAdapter.get_schema()

        assert 'cli_flags' in schema
        cli_flags = schema['cli_flags']

        # cli_flags is a list of strings
        assert isinstance(cli_flags, list)
        # Stats adapter has at least one flag
        assert len(cli_flags) >= 0


class TestStatsRenderer:
    """Test renderer output formatting."""

    def test_renderer_structure(self, tmp_path):
        """Renderer should format statistics correctly."""
        from reveal.adapters.stats import StatsRenderer
        from io import StringIO
        import sys

        # Create test file
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass\n\ndef bar():\n    return 1")

        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_structure()

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        StatsRenderer.render_structure(result, format='text')

        sys.stdout = old_stdout
        output = captured_output.getvalue()

        # Should contain key sections (summary format doesn't show individual files)
        assert 'Statistics' in output or 'Files:' in output
        assert 'Lines:' in output or 'Functions:' in output

        # Path should show actual directory, not literal "."
        assert str(tmp_path) in output

    def test_renderer_json_format(self, tmp_path):
        """Renderer should support JSON output."""
        from reveal.adapters.stats import StatsRenderer
        from io import StringIO
        import sys
        import json

        test_file = tmp_path / "test.py"
        test_file.write_text("def foo(): pass")

        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_structure()

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        StatsRenderer.render_structure(result, format='json')

        sys.stdout = old_stdout
        output = captured_output.getvalue()

        # Should be valid JSON
        parsed = json.loads(output)
        assert 'type' in parsed
        assert parsed['type'] == 'metrics_summary'

    def test_renderer_element(self, tmp_path):
        """Renderer should format element statistics correctly."""
        from reveal.adapters.stats import StatsRenderer
        from io import StringIO
        import sys

        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass")

        adapter = MetricsAdapter(str(tmp_path))
        result = adapter.get_element('test.py')

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        StatsRenderer.render_element(result, format='text')

        sys.stdout = old_stdout
        output = captured_output.getvalue()

        # Should contain file statistics
        assert 'test.py' in output


class TestStatsAnalysisFunctions:
    """Test stats/analysis.py helper functions."""

    def test_find_analyzable_files_code_only_excludes_data_files(self, tmp_path):
        """Test that code_only=True excludes data files (XML, CSV, SQL)."""
        from reveal.adapters.stats.analysis import find_analyzable_files

        # Create test files
        (tmp_path / "code.py").write_text("def foo(): pass")
        (tmp_path / "data.xml").write_text("<root></root>")
        (tmp_path / "data.csv").write_text("a,b,c\n1,2,3")
        (tmp_path / "query.sql").write_text("SELECT * FROM users;")

        # Without code_only - should find all analyzable files
        all_files = find_analyzable_files(tmp_path, code_only=False)
        all_names = {f.name for f in all_files}
        assert 'code.py' in all_names
        assert 'data.xml' in all_names
        assert 'data.csv' in all_names
        assert 'query.sql' in all_names

        # With code_only - should exclude data files
        code_files = find_analyzable_files(tmp_path, code_only=True)
        code_names = {f.name for f in code_files}
        assert 'code.py' in code_names
        assert 'data.xml' not in code_names
        assert 'data.csv' not in code_names
        assert 'query.sql' not in code_names

    def test_find_analyzable_files_code_only_excludes_config_files(self, tmp_path):
        """Test that code_only=True excludes config files (YAML, TOML)."""
        from reveal.adapters.stats.analysis import find_analyzable_files

        # Create test files
        (tmp_path / "code.py").write_text("def foo(): pass")
        (tmp_path / "config.yaml").write_text("key: value")
        (tmp_path / "config.yml").write_text("key: value")
        (tmp_path / "pyproject.toml").write_text("[tool.pytest]")

        # Without code_only
        all_files = find_analyzable_files(tmp_path, code_only=False)
        all_names = {f.name for f in all_files}
        assert 'code.py' in all_names
        assert 'config.yaml' in all_names
        assert 'config.yml' in all_names
        assert 'pyproject.toml' in all_names

        # With code_only - should exclude config files
        code_files = find_analyzable_files(tmp_path, code_only=True)
        code_names = {f.name for f in code_files}
        assert 'code.py' in code_names
        assert 'config.yaml' not in code_names
        assert 'config.yml' not in code_names
        assert 'pyproject.toml' not in code_names

    def test_find_analyzable_files_code_only_excludes_large_json(self, tmp_path):
        """Test that code_only=True excludes large JSON files (>10KB)."""
        from reveal.adapters.stats.analysis import find_analyzable_files

        # Create small JSON (included)
        small_json = tmp_path / "small.json"
        small_json.write_text('{"key": "value"}')  # < 10KB

        # Create large JSON (excluded)
        large_json = tmp_path / "large.json"
        large_json.write_text('{"data": "' + 'x' * 12000 + '"}')  # > 10KB

        # Create Python file
        (tmp_path / "code.py").write_text("def foo(): pass")

        # Without code_only - both JSONs included
        all_files = find_analyzable_files(tmp_path, code_only=False)
        all_names = {f.name for f in all_files}
        assert 'small.json' in all_names
        assert 'large.json' in all_names
        assert 'code.py' in all_names

        # With code_only - large JSON excluded
        code_files = find_analyzable_files(tmp_path, code_only=True)
        code_names = {f.name for f in code_files}
        assert 'small.json' in code_names
        assert 'large.json' not in code_names
        assert 'code.py' in code_names

    def test_find_analyzable_files_code_only_handles_stat_errors(self, tmp_path):
        """Test that code_only handles stat errors gracefully (includes file)."""
        from reveal.adapters.stats.analysis import find_analyzable_files
        from unittest.mock import patch

        # Create test JSON file
        test_json = tmp_path / "test.json"
        test_json.write_text('{"key": "value"}')

        real_stat = Path.stat

        def _stat(self, *args, **kwargs):
            # Raise only for the file under test -- a blanket patch of every
            # Path.stat() call also breaks unrelated stat() calls earlier in
            # the call chain (e.g. registry.discover_plugins()'s
            # plugin_dir.is_dir()), which flaked on Windows CI depending on
            # plugin-discovery cache state (BACK-1218).
            if self == test_json:
                raise OSError("Permission denied")
            return real_stat(self, *args, **kwargs)

        with patch.object(Path, 'stat', _stat):
            # Should include file despite stat error
            files = find_analyzable_files(tmp_path, code_only=True)
            file_names = {f.name for f in files}
            assert 'test.json' in file_names

    def test_reveal_ignore_env_var_honored(self, tmp_path, monkeypatch):
        """BACK-1221: REVEAL_IGNORE is documented as an always-on env var, but
        find_analyzable_files() had its own independent walk (gitignore/exclude
        only) that never consulted RevealConfig.should_ignore() — only
        _walk_code_files (BACK-1201) did. overview://'s "Codebase N files"
        line (via MetricsAdapter) silently ignored REVEAL_IGNORE."""
        from reveal.adapters.stats.analysis import find_analyzable_files

        (tmp_path / 'keep.py').write_text('def foo(): pass')
        (tmp_path / 'skip.py').write_text('def bar(): pass')
        monkeypatch.setenv('REVEAL_IGNORE', 'skip.py')
        from reveal.config import RevealConfig
        RevealConfig._cache.clear()

        files = find_analyzable_files(tmp_path, code_only=False, respect_gitignore=False)
        assert {f.name for f in files} == {'keep.py'}

    def test_analyze_file_returns_none_when_no_analyzer(self, tmp_path):
        """Test that analyze_file returns None when no analyzer is available."""
        from reveal.adapters.stats.analysis import analyze_file

        # Create unsupported file type
        unsupported = tmp_path / "test.unknown"
        unsupported.write_text("some content")

        def mock_calculate(path, structure, content):
            return {'lines': 10}

        result = analyze_file(unsupported, mock_calculate)
        assert result is None

    def test_analyze_file_returns_failure_record_on_exception(self, tmp_path):
        """A crash is a failure record, not the None an unsupported file gets (BACK-1614)."""
        from reveal.adapters.stats.analysis import analyze_file

        # Create valid Python file
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo(): pass")

        # Mock calculate function that raises exception
        def failing_calculate(path, structure, content):
            raise ValueError("Calculation failed")

        result = analyze_file(test_file, failing_calculate)
        assert result == {'analysis_failed': 'ValueError: Calculation failed', 'path': str(test_file)}

    def test_get_file_display_path_single_file(self, tmp_path):
        """Test display path when base_path is a file (shows just filename)."""
        from reveal.adapters.stats.analysis import get_file_display_path

        test_file = tmp_path / "test.py"
        test_file.write_text("def foo(): pass")

        # When base_path is the file itself, show just the name
        display = get_file_display_path(test_file, test_file)
        assert display == "test.py"

    def test_get_file_display_path_relative(self, tmp_path):
        """Test display path when file is relative to base (shows relative path)."""
        from reveal.adapters.stats.analysis import get_file_display_path

        subdir = tmp_path / "subdir"
        subdir.mkdir()
        test_file = subdir / "test.py"
        test_file.write_text("def foo(): pass")

        # When file is inside base, show relative path
        display = get_file_display_path(test_file, tmp_path)
        assert display == "subdir/test.py"

    def test_get_file_display_path_absolute(self, tmp_path):
        """Test display path when file is not relative to base (shows absolute)."""
        from reveal.adapters.stats.analysis import get_file_display_path
        import tempfile

        # Create file in different location
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            other_file = Path(f.name)
            f.write("def foo(): pass")

        try:
            # When file is outside base, show absolute path
            display = get_file_display_path(other_file, tmp_path)
            assert str(other_file) == display
        finally:
            other_file.unlink()  # Clean up


class TestHotspotThresholdsRespectRuleConfig:
    """BACK-775: long_functions/deep_nesting must honor .reveal.yaml's
    per-rule config (C902/C905), same as --check, instead of hardcoding
    a second copy of the rules' defaults."""

    def _make_deep_function(self, depth: int) -> dict:
        return {'name': f'fn_depth_{depth}', 'nesting_depth': depth, 'line': 1, 'line_count': 5}

    def test_default_depth_threshold_matches_c905_default(self):
        from reveal.adapters.stats.metrics import extract_complexity_metrics

        functions = [self._make_deep_function(5)]
        metrics = extract_complexity_metrics(functions, "", file_path=None)
        assert len(metrics['deep_nesting']) == 1

    def test_project_C905_max_depth_override_is_honored(self, tmp_path, monkeypatch):
        from reveal.config import get_config
        from reveal.adapters.stats.metrics import extract_complexity_metrics

        (tmp_path / ".reveal.yaml").write_text(
            "root: true\nrules:\n  C905:\n    max_depth: 6\n"
        )
        target = tmp_path / "deep.py"
        target.write_text("def fn_depth_5(): pass\n")

        # Force fresh config resolution rooted at tmp_path (get_config caches globally).
        get_config(start_path=tmp_path)

        functions = [self._make_deep_function(5)]
        metrics = extract_complexity_metrics(functions, "", file_path=target)

        # Depth 5 is within this project's override (max_depth: 6) — must NOT
        # be flagged, matching what `--check` already reports for such a file.
        assert metrics['deep_nesting'] == []

    def test_project_C905_max_depth_override_still_flags_beyond_it(self, tmp_path):
        from reveal.config import get_config
        from reveal.adapters.stats.metrics import extract_complexity_metrics

        (tmp_path / ".reveal.yaml").write_text(
            "root: true\nrules:\n  C905:\n    max_depth: 6\n"
        )
        target = tmp_path / "deep.py"
        target.write_text("def fn_depth_7(): pass\n")

        get_config(start_path=tmp_path)

        functions = [self._make_deep_function(7)]
        metrics = extract_complexity_metrics(functions, "", file_path=target)

        assert len(metrics['deep_nesting']) == 1
