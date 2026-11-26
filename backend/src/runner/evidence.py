"""Bounded evidence traversal; never descend into repository workspaces."""
import os
from pathlib import Path

EXCLUDED = {'workspaces', 'repair-workspace', '.git', 'node_modules'}
REPORT_FILES = {'report.zh-CN.md', 'run-summary.zh-CN.md', 'cluster-execution.md'}


def classify_report_artifacts(artifacts):
    """Classify generated reports by their batch-relative path, including saved listings."""
    return [dict(item, report=item['path'] in REPORT_FILES) for item in artifacts]


def evidence_files(root):
    for directory, folders, files in os.walk(root, followlinks=False):
        folders[:] = sorted(name for name in folders
                            if name not in EXCLUDED and not (Path(directory) / name).is_symlink())
        for name in sorted(files):
            path = Path(directory) / name
            if not path.is_symlink():
                yield path
