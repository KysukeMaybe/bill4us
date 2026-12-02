"""Octopus Energy UK Kraken GraphQL client for fetching the latest gas bill."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

import httpx

from bill4us.config import Settings
from bill4us.models import BillRecord, UtilityType

OCTOPUS_BASE_URL = "https://api.octopus.energy/v1"


class OctopusClient:
    """Async client for Octopus Energy Kraken GraphQL API."""

    def __init__(
        self,
        api_key: str = "",
        account_number: str = "",
        email: str = "",
        password: str = "",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.api_key = api_key
        self.account_number = account_number
        self.email = email
        self.password = password
        self._transport = transport

    @classmethod
    def from_settings(cls, settings: Settings) -> "OctopusClient":
        """Create an OctopusClient from application Settings."""
        return cls(
            api_key=settings.octopus_api_key,
            account_number=settings.octopus_account_number,
            email=settings.octopus_email,
            password=settings.octopus_password,
        )

    def is_graphql_configured(self) -> bool:
        """Return True if Kraken GraphQL credentials are present."""
        has_auth = bool(self.api_key or (self.email and self.password))
        return bool(self.account_number and has_auth)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=20.0, transport=self._transport)

    async def _obtain_kraken_token(self, client: httpx.AsyncClient) -> str:
        """Authenticate with Kraken GraphQL using API key or email/password."""
        graphql_url = f"{OCTOPUS_BASE_URL}/graphql/"
        token_mutation = """
        mutation ObtainKrakenToken($input: ObtainJSONWebTokenInput!) {
          obtainKrakenToken(input: $input) {
            token
          }
        }
        """
        auth_input = (
            {"APIKey": self.api_key}
            if self.api_key
            else {"email": self.email, "password": self.password}
        )
        resp = await client.post(
            graphql_url,
            json={"query": token_mutation, "variables": {"input": auth_input}},
        )
        resp.raise_for_status()
        data = resp.json()
        if "errors" in data:
            raise RuntimeError(f"Octopus GraphQL auth error: {data['errors']}")
        return data["data"]["obtainKrakenToken"]["token"]

    async def fetch_latest_bill(self, period: str) -> Optional[BillRecord]:
        """Fetch the latest issued bill/statement from Octopus Kraken GraphQL."""
        if not self.is_graphql_configured():
            raise ValueError(
                "Octopus GraphQL credentials (account_number + api_key or email/password) missing."
            )

        graphql_url = f"{OCTOPUS_BASE_URL}/graphql/"
        bills_query = """
        query GetLatestBill($accountNumber: String!) {
          account(accountNumber: $accountNumber) {
            number
            bills(first: 1) {
              edges {
                node {
                  id
                  issuedDate
                  ... on StatementType {
                    paymentDueDate
                    totalCharges {
                      grossTotal
                    }
                  }
                  ... on InvoiceType {
                    grossAmount
                    totalCharges {
                      grossTotal
                    }
                  }
                  ... on PeriodBasedDocumentType {
                    totalCharges {
                      grossTotal
                    }
                  }
                }
              }
            }
          }
        }
        """

        async with self._client() as client:
            token = await self._obtain_kraken_token(client)
            resp = await client.post(
                graphql_url,
                headers={"Authorization": f"JWT {token}"},
                json={
                    "query": bills_query,
                    "variables": {"accountNumber": self.account_number},
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            if "errors" in payload:
                raise RuntimeError(f"Octopus GraphQL query error: {payload['errors']}")

            edges = (
                payload.get("data", {})
                .get("account", {})
                .get("bills", {})
                .get("edges", [])
            )
            if not edges:
                return None

            node = edges[0]["node"]
            total_charges = node.get("totalCharges") or {}
            gross_pence = total_charges.get("grossTotal")
            if gross_pence is None:
                gross_pence = node.get("grossAmount")
            if gross_pence is None:
                return None

            amount_gbp = (Decimal(str(gross_pence)) / Decimal(100)).quantize(
                Decimal("0.01")
            )
            issued_date = node.get("issuedDate")
            due_date = node.get("paymentDueDate")

            return BillRecord(
                utility=UtilityType.GAS,
                provider="Octopus Energy",
                period=period,
                amount_gbp=amount_gbp,
                due_date=due_date,
                source="octopus_latest_bill",
                notes=f"Issued {issued_date}" if issued_date else None,
            )

    async def fetch_monthly_gas_bill(self, period: str) -> Optional[BillRecord]:
        """Fetch the latest issued Octopus bill if configured."""
        if self.is_graphql_configured():
            return await self.fetch_latest_bill(period)
        return None
