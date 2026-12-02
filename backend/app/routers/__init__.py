"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

跨模块固定前缀路由必须先注册，否则会被资源路由的 /{module}/{entry_id} 抢先匹配。
"""
from __future__ import annotations

from app.routers import cross_module, resource

ROUTERS = [cross_module, resource]
