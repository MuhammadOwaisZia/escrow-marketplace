"""
Deadlock detection and MVCC snapshot demos.

    python tests/deadlock_mvcc.py
"""
from _common import parser

import escrow_lab


def main() -> None:
    args = parser(__doc__).parse_args()
    print("=== Deadlock: T1 locks A then B, T2 locks B then A ===")
    for line in escrow_lab.run_deadlock_demo(args.dsn):
        print("  " + line)
    print("\n=== MVCC: REPEATABLE READ keeps its snapshot ===")
    for who, step, seen in escrow_lab.run_mvcc_demo(args.dsn):
        print(f"  {who:<7} {step:<38} -> {seen}")


if __name__ == "__main__":
    main()
