from django.urls import re_path

from . import views

# 契约路径不带尾斜杠；允许可选尾斜杠，避免 Django 301 重定向
urlpatterns = [
    re_path(r"^health/?$", views.health),
    re_path(r"^dictionaries/?$", views.dictionaries),
    re_path(r"^regions/?$", views.regions),
    re_path(r"^regions/(?P<region_id>\d+)/phonology/?$", views.region_phonology),
    re_path(r"^characters/?$", views.character_list),
    re_path(r"^characters/(?P<character_id>\d+)/?$", views.character_detail),
]
