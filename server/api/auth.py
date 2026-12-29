"""T11：Django session 认证、按辞典隔离的角色权限与 CSRF（契约 §1.2 / §1.3）。"""
from django.contrib.auth.hashers import check_password, make_password
from django.middleware.csrf import (
    CSRF_SECRET_LENGTH,
    CSRF_TOKEN_LENGTH,
    _does_token_match,
    get_token,
)

from .common import ApiError
from .models import DictDictionary, DictDictionaryMember, DictUser

# 库内角色值域见 dict_dictionary_member.role；契约 §1.3 的英文 role 名供前端菜单显隐
ROLE_LEVEL = {"只读": 0, "采集员": 1, "编辑": 2, "审核员": 3, "管理员": 4}
ROLE_EN = {"只读": "viewer", "采集员": "collector", "编辑": "editor", "审核员": "reviewer", "管理员": "admin"}
LEVEL_EDIT = ROLE_LEVEL["编辑"]
LEVEL_REVIEW = ROLE_LEVEL["审核员"]


def session_user(request):
    uid = request.session.get("user_id")
    if not uid:
        return None
    return DictUser.objects.using("default").filter(id=uid, is_active=True).first()


def require_user(request):
    user = session_user(request)
    if not user:
        raise ApiError("unauthenticated", "请先登录")
    return user


def require_csrf(request):
    """写接口强制双提交 CSRF（DRF 的 APIView 默认 csrf_exempt，这里显式校验）。

    get_token() 每次返回不同的 masked token，需按 Django 自身口径 unmask 后与
    META['CSRF_COOKIE'] 里的 secret 比对，不能直接字符串相等。
    """
    get_token(request)  # 确保已有 CSRF secret 与响应 cookie
    secret = request.META["CSRF_COOKIE"]
    header = request.META.get("HTTP_X_CSRFTOKEN", "")
    if len(header) not in (CSRF_SECRET_LENGTH, CSRF_TOKEN_LENGTH) or not _does_token_match(header, secret):
        raise ApiError("bad_request", "缺少或错误的 X-CSRFToken")


def roles_for(user):
    from .views import fetch
    rows = fetch(
        """SELECT d.slug, m.role FROM dict_dictionary_member m
             JOIN dict_dictionary d ON d.id = m.dictionary_id
            WHERE m.user_id = %s""",
        [user.id],
    )
    roles = {}
    for row in rows:
        slug, role = row["slug"], row["role"]
        roles.setdefault(slug, [])
        name = ROLE_EN.get(role, role)
        if name not in roles[slug]:
            roles[slug].append(name)
    return roles


def profile(user, request):
    return {
        "id": user.id,
        "display_name": user.display_name,
        "roles": roles_for(user),
        "is_platform_admin": bool(user.is_superadmin),
        "csrf_token": get_token(request),
    }


def authenticate(username, password):
    if not username or not password:
        return None
    user = DictUser.objects.using("default").filter(username=username, is_active=True).first()
    if not user or not check_password(password, user.password_hash):
        return None
    return user


def resolve_dictionary_by_slug(slug):
    if not slug:
        raise ApiError("bad_request", "请求体缺少 dictionary")
    d = DictDictionary.objects.using("default").filter(slug=slug).first()
    if not d:
        raise ApiError("dictionary_not_found", f"辞典「{slug}」不存在")
    return d


def require_dictionary_role(user, dictionary, min_level):
    """R1：角色按辞典隔离；平台超管不受辞典限制。"""
    if user.is_superadmin:
        return
    row = (
        DictDictionaryMember.objects.using("default")
        .filter(dictionary_id=dictionary.id, user_id=user.id)
        .values_list("role", flat=True)
        .first()
    )
    if row is None:
        raise ApiError("forbidden_dictionary", f"你不是辞典「{dictionary.slug}」的成员")
    if ROLE_LEVEL.get(row, -1) < min_level:
        raise ApiError("forbidden", f"当前角色「{row}」权限不足")


def can_review(user, dictionary):
    if user.is_superadmin:
        return True
    row = (
        DictDictionaryMember.objects.using("default")
        .filter(dictionary_id=dictionary.id, user_id=user.id)
        .values_list("role", flat=True)
        .first()
    )
    return row is not None and ROLE_LEVEL.get(row, -1) >= LEVEL_REVIEW


def hash_password(password):
    return make_password(password)
