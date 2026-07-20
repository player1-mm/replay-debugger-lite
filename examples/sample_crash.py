"""Copy-pasteable quickstart demo for Replay Debugger Lite.

Run this directly:

    python examples/sample_crash.py

It does two things:

1. Calls ``total_after_discount`` on an order batch. This succeeds the first
   time (``run_good``) -- with ``save_on_success=True`` a baseline trace is
   captured even though nothing crashed.
2. Calls it again with the *exact same* orders (``run_bad``), but a discount
   rate has quietly disappeared from ``DISCOUNT_RATES`` in between -- a
   stand-in for the kind of intermittent, environment-dependent bug this
   tool is built for (a cache eviction, a partial config reload, a race).
   Same input, same code, different external state -> KeyError.

After running, inspect the results with:

    rdl list
    rdl show <trace_id>
    rdl replay <trace_id> --step
    rdl diff <good_trace_id> <bad_trace_id>

``rdl diff`` on the good/bad pair will show both runs executing identically
right up to the order that lost its discount rate -- exactly the kind of
"where did these two runs first differ" answer that's hard to get from a
single stack trace.
"""

from replay_debugger_lite import replay_on_crash

DISCOUNT_RATES = {
    "WIDGET-1": 0.10,
    "WIDGET-2": 0.05,
    "WIDGET-3": 0.00,
}


def apply_rate(price, quantity, rate):
    return price * quantity * (1 - rate)


@replay_on_crash(save_on_success=True)
def total_after_discount(orders):
    total = 0.0
    for order in orders:
        rate = DISCOUNT_RATES[order["sku"]]  # <-- crashes if a rate is missing
        total += apply_rate(order["price"], order["quantity"], rate)
    return total


ORDERS = [
    {"sku": "WIDGET-1", "price": 9.99, "quantity": 3},
    {"sku": "WIDGET-2", "price": 4.50, "quantity": 2},
    {"sku": "WIDGET-3", "price": 12.00, "quantity": 1},
]


def run_good():
    result = total_after_discount(ORDERS)
    print(f"good run OK: {result}")


def run_bad():
    # Nothing about the *input* changes here -- only shared external state
    # (a cache, a config table, ...) does. That's what makes this bug hard
    # to catch by staring at the input alone.
    del DISCOUNT_RATES["WIDGET-3"]
    total_after_discount(ORDERS)


if __name__ == "__main__":
    run_good()
    try:
        run_bad()
    except KeyError as exc:
        print(f"bad run crashed as expected: missing discount rate for {exc}")
