from __future__ import annotations

from dataclasses import dataclass
import importlib
import pkgutil
from typing import Callable

from trader.config import Settings
from trader.observability import LoggerStub, MetricsStub
from trader.strategy.base import Strategy

StrategyFactory = Callable[[Settings, LoggerStub, MetricsStub], Strategy]


@dataclass(slots=True, frozen=True)
class PluginSpec:
    name: str
    module: str
    factory: StrategyFactory


class StrategyPluginLoader:
    def __init__(self, package_name: str, logger: LoggerStub) -> None:
        self._package_name = package_name
        self._logger = logger
        self._plugins: dict[str, PluginSpec] = {}

    def discover(self) -> dict[str, PluginSpec]:
        package = importlib.import_module(self._package_name)
        if not hasattr(package, "__path__"):
            raise ValueError(f"strategy package has no __path__: {self._package_name}")

        discovered: dict[str, PluginSpec] = {}
        for module_info in pkgutil.iter_modules(package.__path__, package.__name__ + "."):
            module = importlib.import_module(module_info.name)
            factory = getattr(module, "build_strategy", None)
            if not callable(factory):
                continue
            plugin_name = getattr(module, "PLUGIN_NAME", module_info.name.rsplit(".", 1)[-1])
            discovered[plugin_name] = PluginSpec(
                name=plugin_name,
                module=module_info.name,
                factory=factory,
            )
        self._plugins = discovered
        self._logger.info("strategy_plugins_discovered", plugins=sorted(self._plugins))
        return self._plugins

    def load(self, plugin_name: str, settings: Settings, logger: LoggerStub, metrics: MetricsStub) -> Strategy:
        if not self._plugins:
            self.discover()
        if plugin_name not in self._plugins:
            available = ", ".join(sorted(self._plugins))
            raise KeyError(f"strategy plugin not found: {plugin_name}. available=[{available}]")
        spec = self._plugins[plugin_name]
        strategy = spec.factory(settings, logger, metrics)
        self._logger.info("strategy_plugin_loaded", plugin=plugin_name, module=spec.module)
        return strategy

