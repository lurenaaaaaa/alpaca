"""Alpaca market data and trading event subscriptions."""

import json
import sys
from contextlib import closing


def frame(socket):
    return json.loads(socket.recv())


def send(socket, action, **fields):
    socket.send(json.dumps({"action": action, **fields}))


def watch(client, emit, *, symbols=None, feed="iex", limit=None, channel="trades"):
    try:
        from websocket import WebSocketException, create_connection
    except ImportError as exc:
        raise ValueError("安装 WebSocket 依赖: python -m pip install -r requirements.txt") from exc

    order_stream = symbols is None
    if order_stream:
        url = client.base.replace("https://", "wss://", 1) + "/stream"
    else:
        feed_path = "v1beta3/crypto/us" if "/" in symbols[0] else f"v2/{feed}"
        url = f"wss://stream.data.alpaca.markets/{feed_path}"
    try:
        with closing(create_connection(url, timeout=12)) as socket:
            if not order_stream:
                market_ack(frame(socket), "success", "connected")
            send(socket, "auth", key=client.headers["APCA-API-KEY-ID"],
                 secret=client.headers["APCA-API-SECRET-KEY"])
            if order_stream:
                auth = frame(socket)
                if auth.get("stream") != "authorization" or auth.get("data", {}).get("status") != "authorized":
                    raise ValueError("Alpaca 拒绝订单流认证")
                send(socket, "listen", data={"streams": ["trade_updates"]})
                ack = frame(socket)
                if ack.get("stream") != "listening" or "trade_updates" not in ack.get("data", {}).get("streams", []):
                    raise ValueError("Alpaca 未确认订单流订阅")
            else:
                market_ack(frame(socket), "success", "authenticated")
                send(socket, "subscribe", **{channel: symbols})
                market_ack(frame(socket), "subscription", symbols, channel=channel)
            print("WebSocket 已连接，按 Ctrl+C 停止。", file=sys.stderr)
            socket.settimeout(None)
            received = 0
            while limit is None or received < limit:
                message = frame(socket)
                if order_stream:
                    events = [message["data"]] if message.get("stream") == "trade_updates" else []
                else:
                    events = []
                    for item in message:
                        if item.get("T") == "error":
                            raise ValueError(f"Alpaca WebSocket {item.get('code')}: {item.get('msg')}")
                        if item.get("T") == "t":
                            events.append({"symbol": item["S"], "price": item["p"], "timestamp": item["t"]})
                        elif item.get("T") == "q":
                            events.append({"symbol": item["S"], "bid": item["bp"],
                                           "ask": item["ap"], "timestamp": item["t"]})
                for event in events:
                    emit(event)
                    received += 1
                    if limit is not None and received >= limit:
                        return
    except WebSocketException as exc:
        raise ValueError(f"WebSocket 连接结束: {exc}") from exc


def market_ack(message, kind, expected, *, channel="trades"):
    item = message[0] if message else {}
    if item.get("T") == "error":
        raise ValueError(f"Alpaca WebSocket {item.get('code')}: {item.get('msg')}")
    matches = (set(expected) <= set(item.get(channel, [])) if kind == "subscription"
               else item.get("msg") == expected)
    if item.get("T") != kind or not matches:
        raise ValueError("Alpaca 未确认行情流连接、认证或订阅")
