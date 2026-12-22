"""
Objective 2: 50 parallel release requests on the same milestone => exactly one release.

    python tests/concurrency_release.py --workers 50

Every worker opens its own connection, all wait on a barrier, then all call
sp_release_milestone at the same instant. The milestone row lock
(SELECT ... FOR UPDATE) lets the first one through; the others wait, then
see status = 'released' and are refused.
"""
from _common import parser

import escrow_lab


def main() -> None:
    ap = parser(__doc__)
    ap.add_argument("--workers", type=int, default=50)
    ap.add_argument("--rounds", type=int, default=1, help="repeat the experiment N times")
    args = ap.parse_args()

    all_ok = True
    for n in range(1, args.rounds + 1):
        r = escrow_lab.run_parallel_release(args.dsn, args.workers)
        print(f"\nRound {n}: milestone #{r.milestone_id}, amount {r.amount:.2f}")
        print(f"  parallel requests        : {r.attempts}")
        print(f"  successful releases      : {r.succeeded}")
        print(f"  blocked double releases  : {r.blocked}")
        print(f"  other errors             : {len(r.other_errors)}")
        print(f"  release_payment rows     : {r.release_rows}")
        print(f"  freelancer wallet change : +{r.wallet_delta:.2f}")
        print(f"  audit log entries        : {r.audit_rows}")
        print(f"  wall time                : {r.seconds * 1000:.0f} ms")
        print(f"  RESULT                   : {'PASS' if r.passed else 'FAIL'}")
        all_ok &= r.passed
    raise SystemExit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
