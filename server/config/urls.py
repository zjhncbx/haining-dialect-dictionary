"""根 URL 配置：/api/ 走后端，DEBUG 下其余路径托管前端静态构建（同源预览）。"""
from pathlib import Path

from django.conf import settings
from django.urls import include, path, re_path
from django.views.static import serve

DIST_DIR = Path(settings.BASE_DIR).parent / "web" / "dist-standalone"


def _serve_dist(request, path=""):
    rel = path or "index.html"
    # 前端用 hash 路由，未知无扩展名路径回落到 index.html
    if not (DIST_DIR / rel).is_file() and "." not in Path(rel).name:
        rel = "index.html"
    return serve(request, rel, document_root=str(DIST_DIR))


urlpatterns = [
    path("api/", include("api.urls")),
]

if settings.DEBUG:
    urlpatterns.append(re_path(r"^(?!api/)(?P<path>.*)$", _serve_dist))
