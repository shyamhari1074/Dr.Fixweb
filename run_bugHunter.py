"""Run BugHunter with scope.toml configuration."""
import sys
sys.path.insert(0, r"C:\Users\SHYAM HARI\Desktop\Project main\bughunter/src")

from bughunter.cli import app
from typer.testing import CliRunner
import sys

runner = CliRunner()
result = runner.invoke(app, ["run", r"C:\Users\SHYAM HARI\Desktop\Project main\bughunter\scope.toml"])

print("exit code:", result.exit_code, file=sys.stderr)
with open("bughunter_run.txt", "wb") as f:
    if result.output:
        f.write(result.output.encode("utf-8", errors="replace"))
    else:
        f.write(b"No output")
print("Saved to bughunter_run.txt", file=sys.stderr)