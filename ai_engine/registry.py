"""Provider registry: registration, capability detection and selection."""

from __future__ import annotations

from ai_engine.errors import AIErrorCode, AIProviderError
from ai_engine.providers.base import CAPABILITY_PROTOCOLS, AIProvider, Capability


def detect_capabilities(provider: AIProvider) -> frozenset[Capability]:
    """Capabilities the provider both declares and actually implements."""
    return frozenset(
        cap for cap in provider.capabilities if isinstance(provider, CAPABILITY_PROTOCOLS[cap])
    )


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, AIProvider] = {}
        self._defaults: dict[Capability, str] = {}

    def register(
        self, provider: AIProvider, *, default_for: frozenset[Capability] = frozenset()
    ) -> None:
        if provider.name in self._providers:
            raise ValueError(f"provider '{provider.name}' is already registered")
        declared_but_missing = provider.capabilities - detect_capabilities(provider)
        if declared_but_missing:
            missing = sorted(c.value for c in declared_but_missing)
            raise ValueError(
                f"provider '{provider.name}' declares unimplemented capabilities: {missing}"
            )
        self._providers[provider.name] = provider
        for capability in default_for:
            self._defaults[capability] = provider.name

    def names(self) -> list[str]:
        return sorted(self._providers)

    def capability_matrix(self) -> dict[str, list[str]]:
        return {
            name: sorted(c.value for c in detect_capabilities(p))
            for name, p in sorted(self._providers.items())
        }

    def select(self, capability: Capability, preferred: str | None = None) -> AIProvider:
        if not self._providers:
            raise AIProviderError(
                AIErrorCode.PROVIDER_NOT_CONFIGURED, "no AI provider is configured"
            )
        if preferred is not None:
            provider = self._providers.get(preferred)
            if provider is None:
                raise AIProviderError(
                    AIErrorCode.PROVIDER_NOT_CONFIGURED, f"provider '{preferred}' is not configured"
                )
            if capability not in detect_capabilities(provider):
                raise AIProviderError(
                    AIErrorCode.CAPABILITY_NOT_SUPPORTED,
                    f"provider '{preferred}' does not support {capability.value}",
                    provider=preferred,
                )
            return provider
        default = self._defaults.get(capability)
        if default is not None:
            return self._providers[default]
        for name in sorted(self._providers):
            if capability in detect_capabilities(self._providers[name]):
                return self._providers[name]
        raise AIProviderError(
            AIErrorCode.CAPABILITY_NOT_SUPPORTED,
            f"no configured provider supports {capability.value}",
        )
