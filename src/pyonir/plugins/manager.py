from __future__ import annotations


class PyonirPluginManager:

    def __init__(self, app: Pyonir):
        self._app = app
        self.installed_plugins = {}

    @property
    def app_ctx(self) -> Pyonir:
        return self._app

    @property
    def activated_plugins(self) -> List[PyonirBasePlugin]:
        """Returns a list of currently activated plugins"""
        return [plg for plg in self.installed_plugins.values() if plg]

    def install_plugin(self, plugin_class: callable):
        """Installs a plugin"""
        plugin_id = f"{plugin_class.__module__}.{plugin_class.__name__}"
        if plugin_id in self.installed_plugins:
            return
        self.installed_plugins[plugin_id] = None
        self.activate_plugin(plugin_id)

    def activate_plugins(self):
        """Active all plugins based on application settings"""
        for plg_id, plugin_ins in dict(self.installed_plugins).items():
            self.activate_plugin(plg_id)

    def activate_plugin(self, plugin_module_path: str):
        """Activates an installed plugin and adds to set of activated plugins"""
        from ..utils import get_attr, import_module
        plg_ins = self.installed_plugins.get(plugin_module_path)
        if plg_ins: return
        module_path, plg_cls_name = plugin_module_path.rsplit('.', 1)
        plg_cls = import_module(module_path, plg_cls_name)
        if plg_cls:
            plg_ins = plg_cls(self.app_ctx)
            self.installed_plugins[plugin_module_path] = plg_ins

    def deactivate_plugin(self, plugin_module_path: str):
        """Deactivates a plugin and removes it from the set of activated plugins"""
        plg_ins = self.installed_plugins.get(plugin_module_path)
        if plg_ins:
            # Optional: give plugin a chance to clean up
            if hasattr(plg_ins, "teardown"):
                plg_ins.teardown()
            self.installed_plugins[plugin_module_path] = None

    # def run_plugins(self, hook: PyonirHooks, data_value=None):
    #     """Run plugin hooks"""
    #     if not hook or not self.installed_plugins: return
    #     hook = hook.lower()
    #     for plg_id, plg in self.installed_plugins.items():
    #         if not plg or not hasattr(plg, hook): continue
    #         hook_method = getattr(plg, hook)
    #         hook_method(data_value)
    #
    # async def run_async_plugins(self, hook: PyonirHooks, data_value=None):
    #     """Run async plugin hooks"""
    #     if not hook or not self.installed_plugins: return
    #     hook_method_name = hook.lower()
    #     for plg_id, plg in self.installed_plugins.items():
    #         if not plg or not hasattr(plg, hook_method_name): continue
    #         hook_method = getattr(plg, hook_method_name)
    #         await hook_method(data_value)
