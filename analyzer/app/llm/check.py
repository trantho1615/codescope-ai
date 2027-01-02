"""One small request with the configured LLM profile, to check model name, key, URL and schema support.

  docker compose exec worker python -m app.llm.check

Sends a made-up example, never repository data. Prints no key and no provider error text.
"""

import sys
from types import SimpleNamespace

from app.config import llm_settings
from app.llm.explain import build_context, explain
from app.llm.providers import provider_from_settings

HINTS = {
    "HTTP_400": "the model or server rejected the request; it may not support JSON Schema output",
    "HTTP_401": "wrong API key",
    "HTTP_403": "the key has no access to this model",
    "HTTP_404": "unknown model name, or a base URL without the /v1 suffix",
    "HTTP_429": "rate limit, or no credit left on the account",
    "UNREACHABLE": "server not running, or wrong base URL",
    "TIMEOUT": "the model is too slow; raise LLM_LOCAL_TIMEOUT_SECONDS or LLM_CLOUD_TIMEOUT_SECONDS",
    "TRUNCATED": "the answer exceeded the output limit",
}


def main() -> int:
    try:
        settings = llm_settings()
        provider = provider_from_settings(settings)
    except ValueError as error:
        print(f"Configuration error: {error}")
        return 2
    if provider is None:
        print("LLM is off. Set LLM_ENABLED=true and LLM_PROVIDER=cloud or local.")
        return 2
    change = SimpleNamespace(
        key="shop.PriceCalculator#total(Order)",
        change_type="MODIFY",
        old_signature="int total(Order)",
        new_signature="long total(Order)",
    )
    context, _ = build_context(
        [change],
        [["shop.PriceCalculator#total(Order)", "shop.CheckoutController#pay(Order)"]],
        [{"title": "Public signature changed"}],
        ["shop.PriceCalculatorTest#addsTax()"],
    )
    findings, call = explain(provider, context)
    print(
        f"provider={call.provider} model={call.model_id} status={call.status} latencyMs={call.latency_ms} "
        f"tokens={call.input_tokens}/{call.output_tokens} costUsd={call.estimated_cost_usd}"
    )
    if call.status != "SUCCEEDED":
        print(f"{call.error_code}: {HINTS.get(call.error_code, 'see docs/operations/SETUP.md')}")
        return 1
    for finding in findings:
        print(f"- {finding['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
