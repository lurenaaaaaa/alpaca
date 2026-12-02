# Alpaca 账户与批量订单工具

使用 Python 3.9+。支持美股、ETF 和加密货币价格查询，以及美股、ETF 和 BTC/USD 直接下单。默认连接 Paper 模拟账户。

运行 `python .\alpaca_tool.py` 可打开交互菜单，也可以使用下方的子命令直接执行。

## 实时订阅

先运行 `python -m pip install -r requirements.txt`。菜单 `8` 订阅实时行情，`9` 订阅订单状态，可按 Ctrl+C 回到菜单。股票和加密货币各使用一个行情会话。

```text
python alpaca_tool.py watch-prices SPY,QQQ
python alpaca_tool.py watch-prices BTC/USD,ETH/USD
python alpaca_tool.py watch-orders
```

账户、持仓、历史记录、盈亏、一次性报价和下单保留 REST。行情持续更新和订单状态事件使用 WebSocket。连接中断会提示错误，可重新订阅，并通过 REST 查询中断期间的成交和当前订单状态。 [行情流](https://docs.alpaca.markets/us/docs/streaming-market-data) · [订单流](https://docs.alpaca.markets/us/docs/websocket-streaming)

## 从 GitHub 按标签部署到 Ubuntu

服务器需有 Git、Python 3.9+ 和 `python3-venv`。私有仓库需在服务器配置有权读取该仓库的身份。首次部署指定 `v0.1.0`，用 Git 标签核验版本。

```bash
git clone --branch v0.1.0 --single-branch https://github.com/lurenaaaaaa/alpaca.git alpaca-cli-v0.1.0
cd alpaca-cli-v0.1.0
git describe --tags --exact-match
python3 alpaca_tool.py --help
```

需要 WebSocket 时，可部署 `v0.3.0` 到单独的目录。

```bash
git clone --branch v0.3.0 --single-branch https://github.com/lurenaaaaaa/alpaca.git alpaca-cli-v0.3.0
cd alpaca-cli-v0.3.0
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
git describe --tags --exact-match
.venv/bin/python alpaca_tool.py --version
umask 077
touch .env
chmod 600 .env
```

在服务器上编辑 `.env` 并填入该环境的 Alpaca 密钥，然后用 `.venv/bin/python alpaca_tool.py account` 验证模拟账户。运行 `.venv/bin/python alpaca_tool.py` 打开菜单。CLI 按需在 SSH 会话中启动。版本变更见 [CHANGELOG](CHANGELOG.md)。

## 配置账户

用文本编辑器打开与程序同目录的 `.env`，在 `ALPACA_PAPER_KEY_ID=` 和 `ALPACA_PAPER_SECRET_KEY=` 后填写对应的模拟账户密钥并保存。程序每次发起操作时读取该文件。如果两项都为空，则尝试读取当前进程的环境变量。Git 会忽略 `.env`。

```powershell
cd E:\test4
python .\alpaca_tool.py
```

若系统没有全局 Python，可在本机用 Codex 自带的解释器运行，将示例中的 `python` 换成下面这段。

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
```

实盘使用单独的 `ALPACA_LIVE_KEY_ID` 和 `ALPACA_LIVE_SECRET_KEY`，并把 `--live` 放在子命令前，例如 `python alpaca_tool.py --live account`。

交互菜单中选 `1` 查账户，选 `6` 查价格（可输入 `SPY,BTC/USD,ETH/USD`），选 `7` 直接下单。每次操作结束后会回到菜单，选 `0` 退出。选 `7` 时可预览 1–100 笔同参数订单，进入提交确认后按提示输入模式和笔数才会发单。可用 `python alpaca_tool.py --live` 打开实盘菜单。

## 查询

| 命令 | 返回内容 |
| --- | --- |
| `python alpaca_tool.py account` | 账户状态、现金、购买力、净值等 |
| `python alpaca_tool.py positions` | 当前持仓和各持仓浮动盈亏 |
| `python alpaca_tool.py pnl --period 1M` | 按日返回账户净值、盈亏金额和比例，支持 1M、3M、6M、1A |
| `python alpaca_tool.py orders` | 最近最多 500 条订单及状态 |
| `python alpaca_tool.py fills` | 分页读取历史实际成交，包含部分成交，每行一个 JSON 对象 |
| `python alpaca_tool.py prices` | 默认 10 个美股及 ETF 的最新成交价和时间 |
| `python alpaca_tool.py prices AAPL,MSFT,SPY` | 查询自选标的，最多 10 个 |

`orders` 和 `fills` 可加 `--after 2026-12-01T00:00:00Z`。价格默认使用 IEX，其他数据源可用 `--feed sip` 或 `--feed delayed_sip`，取决于账户权限。缺失报价显示为 `null`。 [成交活动](https://docs.alpaca.markets/us/reference/getaccountactivitiesbyactivitytype-1) · [账户盈亏](https://docs.alpaca.markets/us/reference/getaccountportfoliohistory-1) · [最新成交价](https://docs.alpaca.markets/us/reference/stocklatesttrades-1)

## 一次提交最多 100 笔订单

复制 `orders.example.csv` 为 `orders.csv`，每行填写一笔订单。填写 `buy` 或 `sell`、股数、`market` 或 `limit`。市价单的 `limit_price` 留空，限价单填写美元价格。订单有效期为当日。

```powershell
Copy-Item orders.example.csv orders.csv
python alpaca_tool.py batch orders.csv --batch-id batch01
python alpaca_tool.py batch orders.csv --batch-id batch01 --submit
```

第一条程序命令仅预览。第二条会显示账户尾号，并要求输入类似 `PAPER 100` 的确认文字，实际数字以 CSV 行数为准。程序逐笔提交并输出 Alpaca 的订单状态。订单能否成交取决于 Alpaca 和市场情况，可用 `orders` 与 `fills` 查看结果。

请求失败时，程序停在当前订单。继续前先核对该订单的状态，再以**相同账户、相同 CSV 和相同批次 ID**重跑，程序按客户端订单 ID 查找已存在的订单并跳过提交。修改 CSV 或批次 ID 会生成新的订单 ID，适合有意开启新批次时使用。 [创建订单](https://docs.alpaca.markets/us/reference/postorder) · [按客户端订单 ID 查询](https://docs.alpaca.markets/us/reference/getorderbyclientorderid)
