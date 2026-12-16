"""Validate scope.toml configuration."""
from bughunter.scope import ScopePolicy, validate_scope_file
from pathlib import Path
import tempfile
import sys

def test_missing_authorized_by():
    """Test that missing authorized_by raises ValueError."""
    toml = """target_url = "http://example.com/"
allowed_origins = ["http://example.com"]
authorized_by = ""
authorization_note = "Note"
"""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.toml', delete=False) as f:
        f.write(toml)
        path = Path(f.name)
    try:
        policy = ScopePolicy.from_file(path)
        print('FAIL: Should have raised ValueError')
        sys.exit(1)
    except ValueError as e:
        print(f'PASS: Raised ValueError: {e}')
    finally:
        path.unlink()

def test_target_not_in_allowed_origins():
    """Test that target_url not in allowed_origins raises ValueError."""
    toml = """target_url = "http://other.com/"
allowed_origins = ["http://example.com"]
authorized_by = "Test"
authorization_note = "Note"
"""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.toml', delete=False) as f:
        f.write(toml)
        path = Path(f.name)
    try:
        policy = ScopePolicy.from_file(path)
        print('FAIL: Should have raised ValueError')
        sys.exit(1)
    except ValueError as e:
        print(f'PASS: Raised ValueError: {e}')
    finally:
        path.unlink()

def test_valid_scope():
    """Test that valid scope loads successfully."""
    toml = """target_url = "http://localhost:5000/"
allowed_origins = ["http://localhost:5000"]
authorized_by = "Test Developer"
authorization_note = "Placeholder scope"
"""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.toml', delete=False) as f:
        f.write(toml)
        path = Path(f.name)
    try:
        policy = ScopePolicy.from_file(path)
        print('PASS: Valid scope loaded successfully')
    except ValueError as e:
        print(f'FAIL: {e}')
        sys.exit(1)
    finally:
        path.unlink()

def test_validate_scope_file_helper():
    """Test validate_scope_file helper."""
    valid, msg = validate_scope_file(Path(r'C:\Users\SHYAM HARI\Desktop\Project main\bughunter\scope.toml'))
    print(f'valid={valid}, msg="{msg}"')
    assert valid is True, 'Expected valid scope'
    print('PASS')

if __name__ == '__main__':
    test_missing_authorized_by()
    test_target_not_in_allowed_origins()
    test_valid_scope()
    test_validate_scope_file_helper()
    print('\nAll tests passed!')