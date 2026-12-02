# v0.2.0 REST 接口

| 功能 | Alpaca REST 接口 |
| --- | --- |
| 账户与持仓 | `GET /v2/account`、`GET /v2/positions` |
| 历史订单与成交 | `GET /v2/orders`、`GET /v2/account/activities/FILL` |
| 账户盈亏 | `GET /v2/account/portfolio/history` |
| 股票和加密货币成交价快照 | `GET /v2/stocks/trades/latest`、`GET /v1beta3/crypto/us/latest/trades` |
| 批量下单与重试核对 | `POST /v2/orders`、`GET /v2/orders:by_client_order_id` |

这些操作按需读取或提交，适合请求与响应模式。连续行情和订单事件在下一版本引入订阅。运行 `python alpaca_tool.py --version` 可核对本版本。
