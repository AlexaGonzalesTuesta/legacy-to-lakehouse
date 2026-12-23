"""python -m lakehouse [--dataset funds|recalls|all] [--days 7] [--work work]"""
import argparse
import sys
from pathlib import Path

from .datasets import DATASETS
from .demo import run_demo
from .pipeline import ROOT


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m lakehouse",
                                description="Migrate a legacy database to a lakehouse and check cutover readiness.")
    p.add_argument("--dataset", choices=[*DATASETS, "all"], default="all", help="which legacy database to migrate")
    p.add_argument("--days", type=int, default=7, help="nightly incremental loads after the initial full load")
    p.add_argument("--work", default="work", help="local folder for the legacy database, landing zone and lakehouse")
    args = p.parse_args()
    for name in DATASETS if args.dataset == "all" else [args.dataset]:
        print(f"== {name}")
        run_demo(Path(args.work).resolve() / name, days=args.days, dataset=name,
                 out=ROOT / "site" / "data" / f"{name}.json")
    return 0


sys.exit(main())
