"""业务路由汇总：通用资源路由 + 撤回复核联动路由，由领域服务完成分派。"""
from app.routers import linkage, resource

ROUTERS = [linkage, resource]
