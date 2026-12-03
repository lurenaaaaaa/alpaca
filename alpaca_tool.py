"""Alpaca Trading API command line client."""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from alpaca_stream import watch

VERSION = "0.3.0"

DEFAULT_SYMBOLS = "AAPL,MSFT,NVDA,AMZN,GOOGL,META,TSLA,AMD,SPY,QQQ"
SYMBOL = re.compile(r"[A-Z][A-Z0-9.\-]{0,14}")
CRYPTO_PAIR = re.compile(r"[A-Z0-9]{2,12}/[A-Z0-9]{2,12}")
ENV_PATH = Path(__file__).resolve().with_name(".env")


class APIError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(f"HTTP {status}: {message}")


ERRORS = (APIError, ValueError, OSError, csv.Error)


def credentials():
    values = {}
    try:
        with ENV_PATH.open(encoding="utf-8-sig") as file:
            for line in file:
                name, separator, value = line.strip().partition("=")
                if separator and re.fullmatch(r"ALPACA_(PAPER|LIVE)_(KEY_ID|SECRET_KEY)", name.strip()):
                    values[name.strip()] = value.strip().strip("'\"")
    except FileNotFoundError:
        pass
    return values


class Alpaca:
    def __init__(self, live):
        self.base = "https://api.alpaca.markets" if live else "https://paper-api.alpaca.markets"
        prefix = "ALPACA_LIVE" if live else "ALPACA_PAPER"
        values = credentials()
        key = values.get(f"{prefix}_KEY_ID")
        secret = values.get(f"{prefix}_SECRET_KEY")
        if not key and not secret:
            key = os.getenv(f"{prefix}_KEY_ID")
            secret = os.getenv(f"{prefix}_SECRET_KEY")
        if not key or not secret:
            raise ValueError(f"在 {ENV_PATH} 填写 {prefix}_KEY_ID 和 {prefix}_SECRET_KEY")
        self.headers = {
            "APCA-API-KEY-ID": key,
            "APCA-API-SECRET-KEY": secret,
            "Content-Type": "application/json",
        }

    def request(self, path, params=None, body=None, *, data=False):
        base = "https://data.alpaca.markets" if data else self.base
        url = base + path
        if params:
            url += "?" + urlencode(params)
        payload = None if body is None else json.dumps(body).encode()
        request = Request(url, data=payload, headers=self.headers)
        try:
            with urlopen(request, timeout=20) as response:
                return json.load(response)
        except HTTPError as exc:
            with exc:
                raise APIError(exc.code, exc.read().decode(errors="replace")) from exc


def output(value):
    print(json.dumps(value, ensure_ascii=True), flush=True)


def read_orders(path):
    orders = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fields = {"symbol", "side", "qty", "type", "limit_price"}
        if set(reader.fieldnames or []) != fields or len(reader.fieldnames) != len(fields):
            raise ValueError("CSV headers must be symbol,side,qty,type,limit_price")
        for row in reader:
            if len(orders) == 100:
                raise ValueError("The batch limit is 100 orders")
            if None in row or None in row.values():
                raise ValueError(f"CSV line {reader.line_num}: wrong number of columns")
            symbol, side, qty, kind, price = (
                row[field].strip() for field in ("symbol", "side", "qty", "type", "limit_price")
            )
            symbol, side, kind = symbol.upper(), side.lower(), kind.lower()
            if not SYMBOL.fullmatch(symbol) or side not in ("buy", "sell"):
                raise ValueError(f"CSV line {reader.line_num}: invalid symbol or side")
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,9})?", qty) or Decimal(qty) <= 0:
                raise ValueError(f"CSV line {reader.line_num}: invalid quantity")
            order = dict(symbol=symbol, side=side, qty=qty, type=kind, time_in_force="day")
            if kind == "limit":
                if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,4})?", price) or Decimal(price) <= 0:
                    raise ValueError(f"CSV line {reader.line_num}: invalid limit price")
                if Decimal(price) >= 1 and Decimal(price) != round(Decimal(price), 2):
                    raise ValueError(f"CSV line {reader.line_num}: limit price above $1 uses cents")
                order["limit_price"] = price
            elif kind != "market" or price:
                raise ValueError(f"CSV line {reader.line_num}: use market with blank price or limit")
            orders.append(order)
    if not orders:
        raise ValueError("CSV contains no orders")
    return orders


def batch(args, orders):
    digest = hashlib.sha256(json.dumps(orders, sort_keys=True).encode()).hexdigest()[:16]
    for number, order in enumerate(orders, 1):
        order["client_order_id"] = f"batch-{args.batch_id}-{digest}-{number:03}"
        output(order)
    if not args.submit:
        return
    client = Alpaca(args.live)
    account = client.request("/v2/account")
    mode = "LIVE" if args.live else "PAPER"
    confirmation = f"{mode} {len(orders)}"
    print(f"Account ...{account['account_number'][-4:]} ({mode})", file=sys.stderr)
    if input(f"Type {confirmation} to submit: ").strip() != confirmation:
        raise ValueError("Submission canceled")
    for order in orders:
        order_id = order["client_order_id"]
        try:
            try:
                result = client.request("/v2/orders:by_client_order_id", {"client_order_id": order_id})
            except APIError as exc:
                if exc.status != 404:
                    raise
                result = client.request("/v2/orders", body=order)
        except (APIError, URLError, TimeoutError, ValueError, OSError) as exc:
            raise ValueError(f"Stopped at {order_id}. Check its status before continuing. {exc}") from exc
        output({key: result.get(key) for key in (
            "id", "client_order_id", "symbol", "status", "filled_qty", "filled_avg_price"
        )})


def menu(parser, live=False):
    mode = "实盘" if live else "模拟"
    commands = {"1": "account", "2": "positions", "3": "orders", "4": "fills",
                "5": "pnl", "6": "prices", "7": "repeat", "8": "watch-prices",
                "9": "watch-orders"}
    while True:
        print(f"\nAlpaca v{VERSION} · {mode}账户")
        print("1 账户   2 持仓   3 订单   4 成交   5 盈亏   6 价格   7 下单   0 退出")
        print("8 实时行情   9 实时订单")
        try:
            choice = input("选择: ").strip()
            if choice == "0":
                return
            if choice not in commands:
                print("请输入 0 到 9")
                continue
            argv = (["--live"] if live else []) + [commands[choice]]
            if choice in ("6", "8"):
                symbols = input("代码，逗号分隔（如 SPY,BTC/USD；回车查询默认 10 个）: ").strip()
                if symbols:
                    argv.append(symbols)
                if choice == "8":
                    argv.append("--quotes")
            elif choice == "7":
                symbol = input("代码（如 BTC/USD）: ").strip()
                side = input("买入 buy / 卖出 sell: ").strip().lower()
                quantity = input("每笔数量: ").strip()
                count = input("笔数（1–100，默认 1）: ").strip() or "1"
                price = input("限价（留空为市价）: ").strip()
                batch_id = input("批次 ID（回车自动生成，重试时填原 ID）: ").strip()
                batch_id = batch_id or uuid4().hex
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", batch_id):
                    print("批次 ID 须为 1–32 个英文字母、数字、下划线或连字符")
                    continue
                print(f"本次批次 ID: {batch_id}")
                argv.extend([symbol, side, quantity, "--count", count, "--batch-id", batch_id])
                if price:
                    argv.extend(["--limit-price", price])
                if input("输入 y 进入提交确认，其余输入仅预览: ").strip().lower() == "y":
                    argv.append("--submit")
            try:
                run(parser, argv)
            except KeyboardInterrupt:
                print()
        except (KeyboardInterrupt, EOFError):
            return
        except SystemExit:
            continue
        except ERRORS as error:
            print(f"Error: {error}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"v{VERSION}")
    parser.add_argument("--live", action="store_true", help="use the live account")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("account")
    commands.add_parser("positions")
    orders = commands.add_parser("orders")
    orders.add_argument("--after")
    fills = commands.add_parser("fills")
    fills.add_argument("--after")
    pnl = commands.add_parser("pnl")
    pnl.add_argument("--period", choices=("1M", "3M", "6M", "1A"), default="1M")
    prices = commands.add_parser("prices")
    prices.add_argument("symbols", nargs="?", default=DEFAULT_SYMBOLS)
    prices.add_argument("--feed", choices=("iex", "sip", "delayed_sip"), default="iex")
    market_stream = commands.add_parser("watch-prices")
    market_stream.add_argument("symbols", nargs="?", default=DEFAULT_SYMBOLS)
    market_stream.add_argument("--feed", choices=("iex", "sip", "delayed_sip"), default="iex")
    market_stream.add_argument("--limit", type=int)
    market_stream.add_argument("--quotes", action="store_true", help="stream bid and ask prices")
    order_stream = commands.add_parser("watch-orders")
    order_stream.add_argument("--limit", type=int)
    submit = commands.add_parser("batch")
    submit.add_argument("csv")
    submit.add_argument("--batch-id", required=True)
    submit.add_argument("--submit", action="store_true")
    direct = commands.add_parser("repeat", help="place identical orders without a CSV")
    direct.add_argument("symbol", type=str.upper)
    direct.add_argument("side", choices=("buy", "sell"))
    direct.add_argument("qty")
    direct.add_argument("--count", type=int, required=True)
    direct.add_argument("--limit-price")
    direct.add_argument("--batch-id", required=True)
    direct.add_argument("--submit", action="store_true")
    argv = sys.argv[1:]
    if argv in ([], ["--live"]):
        menu(parser, live=bool(argv))
    else:
        run(parser, argv)


def run(parser, argv):
    args = parser.parse_args(argv)

    if getattr(args, "limit", None) is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.command in ("batch", "repeat"):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", args.batch_id):
            parser.error("--batch-id must contain 1–32 letters, digits, underscores or hyphens")
        if args.command == "batch":
            batch(args, read_orders(args.csv))
            return
        if not 1 <= args.count <= 100:
            parser.error("--count must be between 1 and 100")
        symbol = "BTC/USD" if args.symbol in ("BTC", "BTCUSD") else args.symbol
        is_bitcoin = symbol == "BTC/USD"
        if not is_bitcoin and not SYMBOL.fullmatch(symbol):
            parser.error("invalid symbol")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,9})?", args.qty) or Decimal(args.qty) <= 0:
            parser.error("quantity must be positive, with at most 9 decimal places")
        order = dict(symbol=symbol, side=args.side, qty=args.qty,
                     type="market", time_in_force="gtc" if is_bitcoin else "day")
        if args.limit_price is not None:
            price = args.limit_price
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,4})?", price) or Decimal(price) <= 0:
                    parser.error("invalid limit price")
            if Decimal(price) >= 1 and Decimal(price) != round(Decimal(price), 2):
                    parser.error("limit price at or above $1 uses cents")
            order.update(type="limit", limit_price=price)
        batch(args, [order.copy() for _ in range(args.count)])
        return
    client = Alpaca(args.live)
    if args.command in ("account", "positions"):
        output(client.request(f"/v2/{args.command}"))
    elif args.command == "orders":
        params = {"status": "all", "limit": 500}
        if args.after:
            params["after"] = args.after
        output(client.request("/v2/orders", params))
    elif args.command == "fills":
        params = {"page_size": 100, "direction": "desc"}
        if args.after:
            params["after"] = args.after
        while True:
            page = client.request("/v2/account/activities/FILL", params)
            for fill in page:
                output(fill)
            if len(page) < 100:
                break
            token = page[-1]["id"]
            if token == params.get("page_token"):
                raise ValueError("Alpaca returned a repeated pagination token")
            params["page_token"] = token
    elif args.command == "pnl":
        output(client.request("/v2/account/portfolio/history", {"period": args.period, "timeframe": "1D"}))
    elif args.command == "watch-orders":
        watch(client, output, limit=args.limit)
    elif args.command in ("prices", "watch-prices"):
        requested = (item.strip().upper() for item in args.symbols.split(","))
        symbols = list(dict.fromkeys("BTC/USD" if item in ("BTC", "BTCUSD") else item
                                    for item in requested))
        stocks = [item for item in symbols if SYMBOL.fullmatch(item)]
        crypto = [item for item in symbols if CRYPTO_PAIR.fullmatch(item)]
        if not 1 <= len(symbols) <= 10 or len(stocks) + len(crypto) != len(symbols):
            parser.error("prices expects 1–10 stock, ETF or crypto symbols")
        if args.command == "watch-prices":
            if stocks and crypto:
                parser.error("for streaming, open one session for stocks and another for crypto")
            watch(client, output, symbols=symbols, feed=args.feed, limit=args.limit,
                  channel="quotes" if args.quotes else "trades")
            return
        trades = {}
        if stocks:
            trades.update(client.request("/v2/stocks/trades/latest", {
                "symbols": ",".join(stocks), "feed": args.feed
            }, data=True)["trades"])
        if crypto:
            trades.update(client.request("/v1beta3/crypto/us/latest/trades", {
                "symbols": ",".join(crypto)
            }, data=True)["trades"])
        output({symbol: {"price": trades[symbol]["p"], "timestamp": trades[symbol]["t"]}
                if symbol in trades else None for symbol in symbols})


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except ERRORS + (EOFError,) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
