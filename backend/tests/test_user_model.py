"""users model metadata and enum mapping tests (no database connection)."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint

from app.db.models.user import User, UserRole, UserStatus, utc_now


def test_table_name_and_columns():
    table = User.__table__
    assert table.name == "users"
    assert [c.name for c in table.columns] == [
        "id",
        "email",
        "phone",
        "password_hash",
        "role",
        "status",
        "last_login_at",
        "created_at",
        "updated_at",
    ]


def test_column_types_and_nullability():
    table = User.__table__
    assert isinstance(table.c.id.type, String)
    assert table.c.id.type.length == 36
    assert table.c.id.primary_key

    assert table.c.email.nullable is True
    assert table.c.phone.nullable is True
    assert table.c.password_hash.nullable is False
    assert table.c.role.nullable is False
    assert table.c.status.nullable is False
    assert table.c.last_login_at.nullable is True
    assert table.c.created_at.nullable is False
    assert table.c.updated_at.nullable is False

    for col in ("last_login_at", "created_at", "updated_at"):
        assert isinstance(table.c[col].type, DateTime)

    # 时间列编译为 MySQL DATETIME(6)
    from sqlalchemy.dialects import mysql
    from sqlalchemy.schema import CreateTable

    ddl = str(CreateTable(table).compile(dialect=mysql.dialect()))
    assert ddl.count("DATETIME(6)") == 3


def test_role_and_status_use_case_sensitive_collation():
    table = User.__table__
    # 默认 collation 不区分大小写，role/status 必须 binary/case-sensitive
    assert table.c.role.type.collation == "utf8mb4_bin"
    assert table.c.status.type.collation == "utf8mb4_bin"


def test_named_unique_constraints():
    constraints = {c.name: c for c in User.__table__.constraints if isinstance(c, UniqueConstraint)}
    assert set(constraints) == {"uk_users_email", "uk_users_phone"}
    assert list(constraints["uk_users_email"].columns) == [User.__table__.c.email]
    assert list(constraints["uk_users_phone"].columns) == [User.__table__.c.phone]


def test_named_check_constraints():
    checks = {c.name: c for c in User.__table__.constraints if isinstance(c, CheckConstraint)}
    assert set(checks) == {
        "ck_users_identity_present",
        "ck_users_role_valid",
        "ck_users_status_valid",
    }


def test_enum_values():
    assert UserRole.USER.value == "USER"
    assert UserRole.ADMIN.value == "ADMIN"
    assert UserStatus.ACTIVE.value == "ACTIVE"
    assert UserStatus.DISABLED.value == "DISABLED"


def test_model_defaults():
    table = User.__table__
    assert table.c.role.default.arg == UserRole.USER.value
    assert table.c.status.default.arg == UserStatus.ACTIVE.value
    # Python 侧 default 在 flush 时应用；id/created_at/updated_at 都声明了生成器
    assert callable(table.c.id.default.arg)
    assert callable(table.c.created_at.default.arg)
    assert callable(table.c.updated_at.default.arg)


def test_utc_now_is_naive_utc():
    now = utc_now()
    assert isinstance(now, datetime)
    assert now.tzinfo is None
