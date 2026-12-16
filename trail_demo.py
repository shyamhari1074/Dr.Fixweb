"""Run BugHunter trail demo and save output."""
import sys, os
sys.path.insert(0, r"C:\Users\SHYAM HARI\Desktop\Project main\bughunter/src")
from bughunter.cli import app
from typer.testing import CliRunner

runner = CliRunner()
result = runner.invoke(app, ["run", r"C:\Users\SHYAM HARI\Desktop\Project main\bughunter\scope.toml"])

# Write binary-safe output
outfile = r"C:\Users\SHYAM HARI\Desktop\Project main\trail_output.txt"
with open(outfile, "wb") as f:
    if result.output:
        f.write(result.output.encode("utf-8", errors="replace"))
    else:
        f.write(b"NO OUTPUT")

exitfile = r"C:\Users\SHYAM HARI\Desktop\Project main\rail_exit.txt"
with open(exitfile, "wb") as f:
    f.write(str(result.exit_code).encode("utf-8"))

print("DONE: exit=" + str(result.exit_code))