"""Tests for Octopus Energy latest bill (GraphQL)."""

from decimal import Decimal

import httpx
import respx

from bill4us.models import UtilityType
from bill4us.providers.octopus import OCTOPUS_BASE_URL, OctopusClient


@respx.mock
async def test_fetch_latest_bill_graphql() -> None:
    graphql_url = f"{OCTOPUS_BASE_URL}/graphql/"
    route = respx.post(graphql_url).mock(
        side_effect=[
            httpx.Response(200, json={"data": {"obtainKrakenToken": {"token": "jwt_abc"}}}),
            httpx.Response(
                200,
                json={
                    "data": {
                        "account": {
                            "number": "A-1234",
                            "bills": {
                                "edges": [
                                    {
                                        "node": {
                                            "id": "bill_1",
                                            "issuedDate": "2026-12-01",
                                            "paymentDueDate": "2026-12-15",
                                            "totalCharges": {
                                                "grossTotal": 4825,
                                            },
                                        }
                                    }
                                ]
                            },
                        }
                    }
                },
            ),
        ]
    )

    client = OctopusClient(
        api_key="sk_test_123",
        account_number="A-1234",
    )
    bill = await client.fetch_monthly_gas_bill("2026-12")
    assert route.call_count == 2
    assert bill is not None
    assert bill.utility == UtilityType.GAS
    assert bill.amount_gbp == Decimal("48.25")
    assert bill.source == "octopus_latest_bill"
    assert bill.notes == "Issued 2026-12-01"
