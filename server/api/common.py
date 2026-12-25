"""公共基础设施：统一错误格式、辞典上下文、归一键。契约 §1。"""
import re
import unicodedata

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .models import DictDictionary

HALF_TO_FULL = str.maketrans(",;:?!()~", "，；：？！（）～")
WS = re.compile(r"\s+")

STATUS_BY_CODE = {
    "bad_request": 400,
    "validation_failed": 400,
    "not_implemented": 400,
    "unauthenticated": 401,
    "forbidden": 403,
    "forbidden_dictionary": 403,
    "not_found": 404,
    "dictionary_not_found": 404,
    "base_character_not_found": 404,
    "conflict": 409,
    "method_not_allowed": 405,
    "internal": 500,
}


class ApiError(Exception):
    def __init__(self, code, message=None, fields=None, detail=None, status=None):
        self.code = code
        self.message = message or code
        self.fields = fields
        self.detail = detail
        self.status = status or STATUS_BY_CODE.get(code, 400)
        super().__init__(self.message)


def exception_handler(exc, context):
    if isinstance(exc, ApiError):
        err = {"code": exc.code, "message": exc.message}
        if exc.fields is not None:
            err["fields"] = exc.fields
        if exc.detail is not None:
            err["detail"] = exc.detail
        return Response({"error": err}, status=exc.status)
    resp = drf_exception_handler(exc, context)
    if resp is None:
        return None
    code = "method_not_allowed" if resp.status_code == 405 else "bad_request"
    if resp.status_code == 404:
        code = "not_found"
    elif resp.status_code >= 500:
        code = "internal"
    return Response({"error": {"code": code, "message": str(resp.data)}}, status=resp.status_code)


def resolve_dictionary(request):
    """契约 §1.2：读接口用 ?dictionary=slug，缺省取配置默认；不存在返回 404。"""
    slug = request.query_params.get("dictionary") or settings.DEFAULT_DICTIONARY_SLUG
    try:
        return DictDictionary.objects.using("default").get(slug=slug)
    except DictDictionary.DoesNotExist:
        raise ApiError("dictionary_not_found", f"辞典「{slug}」不存在")


def normalize_key(text):
    """与 db/schema.sql 的 dict_char_key() 同口径（不依赖 OpenCC 词表）。"""
    s = unicodedata.normalize("NFKC", text or "")
    s = s.translate(HALF_TO_FULL)
    return WS.sub("", s).lower()


def iso(dt):
    return dt.astimezone().isoformat() if dt else None
