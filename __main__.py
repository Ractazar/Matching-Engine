from collections import OrderedDict

order_number = 0
buy_book = OrderedDict()
sell_book = OrderedDict()
trades = []

ERROR_POSITIVE_INT = "The quantity must be a positive integer."
ERROR_POSITIVE_PRICE = "The price must be a number greater than zero."

def is_valid_quantity(quantity):
    return isinstance(quantity, int) and quantity > 0

def is_valid_price(price):
    return isinstance(price, (int, float)) and price > 0

def sort_book_by_price(book):
    reverse = False
    if book is buy_book:
        reverse = True
    sorted_items = sorted(book.items(), key=lambda item: item[1][1], reverse=reverse)
    book.clear()
    book.update(sorted_items)

def resolve_buy_price(price, peg):
    if peg:
        prices = [p for (_, p, _) in buy_book.values() if p is not None]
        return max(prices) if prices else None

    for order_id, (qty, existing_price, is_peg) in buy_book.items():
        if is_peg and (existing_price is None or existing_price < price):
            update_order(buy_book, order_id, qty, price=price)

    return price

def resolve_sell_price(price, peg):
    if peg:
        prices = [p for (_, p, _) in sell_book.values() if p is not None]
        return min(prices) if prices else None

    for order_id, (qty, existing_price, is_peg) in sell_book.items():
        if is_peg and (existing_price is None or existing_price > price):
            update_order(sell_book, order_id, qty, price=price)

    return price

def print_order_created(order_id, side, quantity, price, peg=False):
    peg_text = " (peg)" if peg else ""
    print(f"Order created: {side} {quantity} @ {price}{peg_text} ID {order_id}")

def add_order(book, side, quantity, price=None, peg=False):
    global order_number

    if not is_valid_quantity(quantity):
        print(ERROR_POSITIVE_INT)
        return

    if not peg and not is_valid_price(price):
        print(ERROR_POSITIVE_PRICE)
        return

    price = resolve_buy_price(price, peg) if book is buy_book else resolve_sell_price(price, peg)

    order_number += 1
    book[order_number] = (quantity, price, peg)

    print_order_created(order_number, side, quantity, price, peg)

    refresh_pegs(buy=(book is buy_book), sell=(book is sell_book))

    if not peg:
        match_orders()

def add_buy_order(quantity, price=None, peg=False):
    add_order(buy_book, "buy", quantity, price, peg)

def add_sell_order(quantity, price=None, peg=False):
    add_order(sell_book, "sell", quantity, price, peg)

def market_order(quantity, side):
    global order_number

    if not is_valid_quantity(quantity):
        print(ERROR_POSITIVE_INT)
        return

    order_number += 1

    config = get_market_config(side)
    if not config:
        print("Invalid side. Use 'buy' or 'sell'.")
        return

    source_book = config["source_book"]
    price_selector = config["price_selector"]
    record_trade = config["record_trade"]
    refresh_flags = config["refresh_flags"]

    quantity = execute_market_trades(quantity, source_book, price_selector, record_trade)

    if quantity > 0:
        print(f"Amount of unfulfilled market orders: {quantity}")

    refresh_pegs(**refresh_flags)
    config["sort_func"](source_book)

def get_market_config(side):
    if side == "buy":
        return {
            "source_book": sell_book,
            "price_selector": min,
            "record_trade": lambda oid, qty, price: trades.append((order_number, oid, qty, price)),
            "refresh_flags": {"buy": True, "sell": False},
            "sort_func": sort_book_by_price
        }
    elif side == "sell":
        return {
            "source_book": buy_book,
            "price_selector": max,
            "record_trade": lambda oid, qty, price: trades.append((oid, order_number, qty, price)),
            "refresh_flags": {"buy": False, "sell": True},
            "sort_func": sort_book_by_price
        }
    return None

def execute_market_trades(quantity, book, price_selector, record_trade):
    while quantity > 0:
        valid_orders = [(oid, qty, price) for oid, (qty, price, _) in book.items() if price is not None and qty > 0]
        if not valid_orders:
            print("No matching orders available.")
            break

        match_id, match_qty, match_price = price_selector(valid_orders, key=lambda x: x[2])
        traded_qty = min(quantity, match_qty)
        record_trade(match_id, traded_qty, match_price)

        quantity -= traded_qty
        update_order_quantity(book, match_id, match_qty - traded_qty)

        print(f"Market order executed for {traded_qty} units at {match_price}")

    return quantity

def update_order_quantity(book, order_id, new_qty):
    if new_qty == 0:
        del book[order_id]
    else:
        old_price, peg = book[order_id][1], book[order_id][2]
        book[order_id] = (new_qty, old_price, peg)

def cancel_order(order_id):
    if order_id in buy_book:
        del buy_book[order_id]
        print_order_cancelled(order_id)
        refresh_pegs(buy=True, sell=False)
    elif order_id in sell_book:
        del sell_book[order_id]
        print_order_cancelled(order_id)
        refresh_pegs(buy=False, sell=True)
    else:
        print("Order not found")

def print_order_cancelled(order_id):
    print(f"Order cancelled: ID {order_id}")


def update_order(book, order_id, quantity=None, price=None, move=False):

    if order_id not in book:
        print(f"Order {order_id} not found.")
        return

    if not is_valid_quantity(quantity):
        print(ERROR_POSITIVE_INT)
        return

    old_quantity, old_price, peg = book[order_id]

    if not peg and not is_valid_price(price):
        print(ERROR_POSITIVE_PRICE)
        return

    if peg:
        update_peg_order(book, order_id, quantity, old_quantity, old_price, peg)
    else:
        update_limit_order(book, order_id, quantity, price, old_quantity, old_price, peg)

    if move:
        print_order_updated(order_id, quantity, price)
        book.move_to_end(order_id)

    if old_price is not None:
        sort_book_by_price(sell_book)

def print_order_updated(order_id, quantity, price):
    print(f"Order updated: ID {order_id} → qty: {quantity}, price: {price}")

def update_peg_order(book, order_id, quantity, old_quantity, old_price, peg):
    new_quantity = quantity if quantity is not None else old_quantity
    if new_quantity != old_quantity:
        book[order_id] = (new_quantity, old_price, peg)

def update_limit_order(book, order_id, quantity, price, old_quantity, old_price, peg):
    new_quantity = quantity if quantity is not None else old_quantity
    new_price = price if price is not None else old_price

    if new_quantity == old_quantity and new_price == old_price:
        return

    book[order_id] = (new_quantity, new_price, peg)
    update_pegged_orders(book, order_id, new_price)

def update_pegged_orders(book, updated_id, new_price):
    for oid, (qty, existing_price, is_peg) in book.items():
        if not is_peg or oid == updated_id:
            continue

        if (book is buy_book and (existing_price is None or existing_price < new_price)) or (book is sell_book and (existing_price is None or existing_price > new_price)):
            book[oid] = (qty, new_price, True)

def match_orders():
    while True:

        valid_buys = [(oid, qty, price) for oid, (qty, price, _) in buy_book.items() if price is not None and qty > 0]
        valid_sells = [(oid, qty, price) for oid, (qty, price, _) in sell_book.items() if price is not None and qty > 0]

        if not valid_buys or not valid_sells:
            break

        buy_id, buy_qty, buy_price = max(valid_buys, key=lambda x: x[2])
        sell_id, sell_qty, sell_price = min(valid_sells, key=lambda x: x[2])

        if buy_price < sell_price:
            break

        traded_qty = min(buy_qty, sell_qty)
        trades.append((buy_id, sell_id, traded_qty, sell_price))

        new_buy_qty = buy_qty - traded_qty
        new_sell_qty = sell_qty - traded_qty

        if new_buy_qty == 0:
            del buy_book[buy_id]
        else:
            old_price, peg = buy_book[buy_id][1], buy_book[buy_id][2]
            buy_book[buy_id] = (new_buy_qty, old_price, peg)

        if new_sell_qty == 0:
            del sell_book[sell_id]
        else:
            old_price, peg = sell_book[sell_id][1], sell_book[sell_id][2]
            sell_book[sell_id] = (new_sell_qty, old_price, peg)

        print(f"Market order executed for {traded_qty} units at {sell_price}")

    refresh_pegs()

def refresh_pegs(buy=True, sell=True):
    if buy:
        update_pegs_for_book(buy_book, max)
    if sell:
        update_pegs_for_book(sell_book, min)

def update_pegs_for_book(book, price_selector):
    prices = [p for (_, p, peg) in book.values() if p is not None and not peg]
    new_price = price_selector(prices) if prices else None

    for oid, (qty, _, peg) in book.items():
        if peg:
            book[oid] = (qty, new_price, peg)

    sort_book_by_price(book)

def print_book():
    print("Buy orders:")
    for oid, (qty, price, peg) in buy_book.items():
        print(f"{qty} @ {price}{' (peg)' if peg else ''} [ID {oid}]")
    print("\nSell orders:")
    for oid, (qty, price, peg) in sell_book.items():
        print(f"{qty} @ {price}{' (peg)' if peg else ''} [ID {oid}]")

def print_trades():
    print("Trades:")
    for buy_id, sell_id, qty, price in trades:
        print(f"Trade between Buy Order {buy_id} and Sell Order {sell_id}, price: {price}, qty: {qty}")

def process_command(command):
    tokens = command.strip().split()
    if tokens[0] == "limit":
        side, qty, price = tokens[1], int(tokens[2]), float(tokens[3])
        if side == "buy":
            add_buy_order(qty, price)
        elif side == "sell":
            add_sell_order(qty, price)
    elif tokens[0] == "peg":
        side, extra_side, qty = tokens[1], tokens[2], int(tokens[3])
        if side == "bid" and extra_side == "buy":
            add_buy_order(qty, peg=True)
        elif side == "offer" and extra_side == "sell":
            add_sell_order(qty, peg=True)
    elif tokens[0] == "market":
        side, qty = tokens[1], int(tokens[2])
        market_order(qty, side)
    elif tokens[0] == "update" and tokens[1] == "order":
        order_id, qty, price = int(tokens[2]), int(tokens[4]), float(tokens[3])
        if order_id in buy_book.keys():
            update_order(buy_book, order_id, qty, price, move=True)
        elif order_id in sell_book.keys():
            update_order(sell_book, order_id, qty, price, move=True)
    elif tokens[0] == "cancel" and tokens[1] == "order":
        cancel_order(int(tokens[2]))
    elif tokens[0] == "print" and tokens[1] == "book":
        print_book()
    elif tokens[0] == "trades":
        print_trades()

if __name__ == "__main__":
    print("Welcome to the Matching Engine. Type your commands below.\n")
    print("limit (buy/sell) quantity price | peg (bid buy/offer sell) quantity | market (buy/sell) quantity | update order order_id quantity price | cancel order order_id | print book | trades\n")
    print("Examples: limit buy 10 100 | peg bid buy 10 | market sell 200 | update order 1 10 150 | cancel order 3 | print book | trades\n")

    while True:
        try:
            command = input(">>> ")
            if command.lower() in ["exit", "quit"]:
                print("Exiting Matching Engine.")
                break
            process_command(command)
        except Exception as e:
            print(f"Error: {e}")
