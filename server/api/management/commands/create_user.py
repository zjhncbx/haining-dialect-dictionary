"""管理员建号：python manage.py create_user <username> <display_name> --role 编辑 --password …"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from api.auth import ROLE_LEVEL, hash_password


class Command(BaseCommand):
    help = "按辞典建号 / 改密 / 调角色（T11：不做自助注册与找回）"

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("display_name")
        parser.add_argument("--role", default="编辑", choices=list(ROLE_LEVEL))
        parser.add_argument("--dictionary", default=settings.DEFAULT_DICTIONARY_SLUG)
        parser.add_argument("--password", default=None, help="也可走环境变量 DICT_USER_PASSWORD")
        parser.add_argument("--superadmin", action="store_true")

    def handle(self, *args, **opts):
        password = opts["password"] or os.environ.get("DICT_USER_PASSWORD")
        if not password:
            raise CommandError("必须给 --password 或设置环境变量 DICT_USER_PASSWORD")
        with connection.cursor() as cur:
            cur.execute("SELECT id FROM dict_dictionary WHERE slug = %s", [opts["dictionary"]])
            d = cur.fetchone()
            if not d:
                raise CommandError(f"辞典「{opts['dictionary']}」不存在")
            cur.execute("SELECT id FROM dict_user WHERE username = %s", [opts["username"]])
            u = cur.fetchone()
            if u:
                uid = u[0]
                cur.execute(
                    "UPDATE dict_user SET display_name = %s, password_hash = %s, is_superadmin = %s, is_active = true WHERE id = %s",
                    [opts["display_name"], hash_password(password), opts["superadmin"], uid],
                )
            else:
                cur.execute(
                    """INSERT INTO dict_user (username, display_name, password_hash, is_superadmin, is_active)
                       VALUES (%s, %s, %s, %s, true) RETURNING id""",
                    [opts["username"], opts["display_name"], hash_password(password), opts["superadmin"]],
                )
                uid = cur.fetchone()[0]
            cur.execute(
                """INSERT INTO dict_dictionary_member (dictionary_id, user_id, role, granted_by)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (dictionary_id, user_id) DO UPDATE SET role = excluded.role""",
                [d[0], uid, opts["role"], uid],
            )
        self.stdout.write(f"OK user={opts['username']} id={uid} role={opts['role']} dictionary={opts['dictionary']}")
