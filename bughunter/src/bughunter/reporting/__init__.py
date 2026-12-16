"""Reporting package for BugHunter."""

from bughunter.reporting.json_report import JSONReporter
from bughunter.reporting.html_report import HTMLReporter

__all__ = ["JSONReporter", "HTMLReporter"]