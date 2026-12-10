"""适配器包：每个站点一个模块，接口一致。"""

from . import beijing  # noqa: F401

# 站点注册表：配置里的 site.key 对应这里的键
ADAPTERS = {
    "beijing_ccgp": beijing,
}


def get_adapter(key: str):
    if key not in ADAPTERS:
        raise KeyError(f"没有为 {key} 注册适配器")
    return ADAPTERS[key]
