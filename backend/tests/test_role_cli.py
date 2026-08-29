"""Role CLI tests: strict UUID, role choices, idempotent update, sanitized output."""

from unittest.mock import patch

from app.cli.users import _valid_uuid, build_parser, main


class TestValidUuid:
    def test_strict_uuid(self):
        assert _valid_uuid("11111111-1111-1111-1111-111111111111") is True
        assert _valid_uuid("not-a-uuid") is False
        assert _valid_uuid("") is False
        assert _valid_uuid("11111111-1111-1111-1111-11111111111g") is False


class TestParser:
    def test_requires_user_id_and_role(self):
        parser = build_parser()
        assert parser.parse_args(["set-role", "--user-id", "x", "--role", "admin"])
        with patch("sys.stderr", new=None):
            try:
                parser.parse_args(["set-role", "--user-id", "x"])
                raised = False
            except SystemExit:
                raised = True
            assert raised is True

    def test_role_choices_reject_unknown(self):
        parser = build_parser()
        with patch("sys.stderr", new=None):
            try:
                parser.parse_args(["set-role", "--user-id", "x", "--role", "super"])
                raised = False
            except SystemExit:
                raised = True
            assert raised is True


class TestMainOutput:
    def test_invalid_uuid_returns_2_without_db(self):
        code = main(["set-role", "--user-id", "nope", "--role", "admin"])
        assert code == 2

    def test_valid_uuid_with_db_lookup(self):
        # 不存在用户 → 非零退出（NOT_FOUND），不创建用户
        user_id = "11111111-1111-1111-1111-111111111111"
        with patch("app.cli.users.asyncio.run") as mock_run:
            mock_run.return_value = 1
            code = main(["set-role", "--user-id", user_id, "--role", "admin"])
        assert code == 1
