"""Compatibility API and legacy detection CLI."""
from pathlib import Path
import sys
import subprocess

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from data.gold.evaluate import evaluate as run, main
from data.gold.eval import loader
from data.gold.eval.loader import MIN_REVIEWED_CASES, verify_reviewed_case, predictions, load_groups
from data.gold.eval.match import compare_text, diagnose, without_notes, normalize, scored_sides
from data.gold.eval.metrics import measure, summarize


def evaluate(*args, **kwargs):
    return run(*args, predict=predictions, check=readiness, **kwargs)


def readiness(gold_dir=HERE, groups=None):
    return loader.readiness(gold_dir, groups, verify=verify_reviewed_case)


if __name__ == '__main__':
    main([*sys.argv[1:], '--layers', 'A', '--legacy'])
