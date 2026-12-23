"""python -m datagen --loans 200 --seed 42 --error-rate 0.3 --out sample"""

import argparse
from pathlib import Path

from datagen.generate import generate, truth_csv


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="datagen")
    parser.add_argument("--loans", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--error-rate", type=float, default=0.3)
    parser.add_argument("--out", type=Path, default=Path("sample"))
    args = parser.parse_args(argv)

    book = generate(args.loans, args.seed, args.error_rate)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in (
        ("loans.csv", book.loans_csv),
        ("payments.csv", book.payments_csv),
        ("postings.csv", book.postings_csv),
        ("ground_truth.csv", truth_csv(book.truth)),
    ):
        (args.out / name).write_bytes(data)
    print(f"Wrote {args.loans} loans and {len(book.truth)} planted errors to {args.out}")


if __name__ == "__main__":
    main()
