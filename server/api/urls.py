from django.urls import re_path

from . import views, write_views

# 契约路径不带尾斜杠；允许可选尾斜杠，避免 Django 301 重定向
urlpatterns = [
    re_path(r"^health/?$", views.health),
    re_path(r"^dictionaries/?$", views.dictionaries),
    re_path(r"^base-characters/?$", views.base_characters),
    re_path(r"^regions/?$", views.regions),
    re_path(r"^regions/(?P<region_id>\d+)/phonology/?$", views.region_phonology),
    re_path(r"^characters/?$", write_views.characters),
    re_path(r"^characters/(?P<character_id>\d+)/?$", views.character_detail),
    # T11 认证
    re_path(r"^auth/login/?$", write_views.auth_login),
    re_path(r"^auth/me/?$", write_views.auth_me),
    re_path(r"^auth/logout/?$", write_views.auth_logout),
    # T16 审核队列与动作
    re_path(r"^revisions/?$", write_views.revision_list),
    re_path(r"^revisions/(?P<revision_id>\d+)/review/?$", write_views.revision_review),
    re_path(r"^revisions/(?P<revision_id>\d+)/?$", write_views.revision_detail),
]
