"""HTTP-log oracle counts matching requests."""

from __future__ import annotations

from urllib.request import Request, urlopen

from twicesafe.oracles.httplog import HttpLogOracle


async def test_httplog_oracle_counts_matching_requests() -> None:
    oracle = HttpLogOracle(marker="repeat-delivery")
    await oracle.reset()
    try:
        body = b'{"title":"repeat-delivery"}'
        for _ in range(2):
            request = Request(
                oracle.url,
                data=body,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=2) as response:
                assert response.status == 200
        effects = await oracle.effects()
        assert len(effects) == 2
        assert all(effect.data["marker"] == "repeat-delivery" for effect in effects)
        await oracle.reset()
        assert await oracle.effects() == []
    finally:
        await oracle.close()
