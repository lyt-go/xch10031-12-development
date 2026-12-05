"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, dashboard

ROUTERS = [dashboard, resource]

# 审批委托接口放在资源动态路由之前注册，避免 /api/{module} 抢先匹配。
FIXED_ROUTERS = [resource.approval_api]
