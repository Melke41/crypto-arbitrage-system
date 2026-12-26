"""Freeze venue filters for repeatable offline paper scans."""

import json
from decimal import Decimal as D
from urllib.request import Request, urlopen

from scripts.capture_four import SPOT, SWAP
from src.core.models import ExchangeId, InstrumentType, SymbolMetadata
from src.market_data.normalizer import SymbolNormalizer


def get(url):
    with urlopen(
        Request(url, headers={"User-Agent": "MarketResearch/1.0"}), timeout=15
    ) as response:
        return json.load(response)


def filters():
    for name in SPOT + [SWAP]:
        swap = name == SWAP
        kind = "SWAP" if swap else "SPOT"
        row = get(f"https://www.okx.com/api/v5/public/instruments?instType={kind}&instId={name}")[
            "data"
        ][0]
        if row["state"] != "live" or row["instId"] != name:
            raise ValueError(name)
        if swap and (row["ctValCcy"] != "BTC" or row["ctType"] != "linear"):
            raise ValueError("Expected linear BTC contract")
        scale = D(row["ctVal"]) * D(row["ctMult"]) if swap else D(1)
        yield {
            "venue": "OKX",
            "native": name,
            "scale": str(scale),
            "tick": row["tickSz"],
            "lot": str(D(row["lotSz"]) * scale),
            "minimum": str(D(row["minSz"]) * scale),
            "cost": "0",
        }
        if swap:
            continue
        native = name.replace("-", "")
        data = get(f"https://api.binance.com/api/v3/exchangeInfo?symbol={native}")["symbols"][0]
        if data["status"] != "TRADING" or data["symbol"] != native:
            raise ValueError(name)
        rules = {f["filterType"]: f for f in data["filters"]}
        yield {
            "venue": "BINANCE",
            "native": native,
            "scale": "1",
            "tick": rules["PRICE_FILTER"]["tickSize"],
            "lot": rules["LOT_SIZE"]["stepSize"],
            "minimum": rules["LOT_SIZE"]["minQty"],
            "cost": (rules.get("NOTIONAL") or rules["MIN_NOTIONAL"])["minNotional"],
        }


def metadata(row, spot_bps=10, swap_bps=5):
    venue = ExchangeId(row["venue"])
    symbol = SymbolNormalizer.to_canonical(venue, row["native"])
    base, quote = symbol.split(":")[0].split("/")
    swap = ":" in symbol
    return SymbolMetadata(
        exchange=venue,
        symbol=symbol,
        native_symbol=row["native"],
        base_asset=base,
        quote_asset=quote,
        tick_size=row["tick"],
        lot_size=row["lot"],
        min_qty=row["minimum"],
        min_notional=row["cost"],
        taker_fee_rate=D(str(swap_bps if swap else spot_bps)) / 10000,
        instrument_type=InstrumentType.LINEAR_PERP if swap else InstrumentType.SPOT,
    )


if __name__ == "__main__":
    print(json.dumps(list(filters()), indent=2))
