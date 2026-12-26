def apply(stock, events):
    for event_id, sku, delta in events:
        stock[sku] = stock.get(sku, 0) + delta
    if any(balance < 0 for balance in stock.values()):
        raise ValueError("negative inventory")
    return stock
