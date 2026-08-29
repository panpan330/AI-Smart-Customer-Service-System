"""FeedbackService unit tests: upsert, cancel, ownership/role/status semantics, retry."""

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import MessageNotFeedbackableError, MessageNotFoundError
from app.services.conversation_service import ConversationService
from app.services.feedback_service import FeedbackService
from tests.fake_conversation_session import FakeSession, make_user


def _services(session: FakeSession):
    conv = ConversationService(session)  # type: ignore[arg-type]
    fb = FeedbackService(session)  # type: ignore[arg-type]
    return conv, fb


async def _seed(session: FakeSession):
    user = make_user()
    session.users[user.id] = user
    conv, fb = _services(session)
    detail = await conv.create_session(user.id, None)
    await conv.append_message(
        user.id, detail.id, role="USER", content="q", status="COMPLETED"
    )
    ai = await conv.append_message(
        user.id,
        detail.id,
        role="ASSISTANT",
        content="a",
        status="COMPLETED",
        finish_reason="NORMAL",
    )
    return user, conv, fb, detail, ai


class TestUpsert:
    async def test_first_create_returns_created(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        feedback, created = await fb.upsert_feedback(user.id, ai.id, "like", None)
        assert created is True
        assert feedback.rating == 1
        assert feedback.comment is None
        assert len(session.feedbacks) == 1

    async def test_update_keeps_id_and_created_at(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        first, _ = await fb.upsert_feedback(user.id, ai.id, "like", "旧评论")
        created_at_before = first.created_at
        second, created = await fb.upsert_feedback(
            user.id, ai.id, "dislike", "新评论"
        )
        assert created is False
        assert second.id == first.id
        assert second.created_at == created_at_before
        assert second.rating == -1
        assert second.comment == "新评论"
        assert len(session.feedbacks) == 1

    async def test_update_null_clears_comment(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        first, _ = await fb.upsert_feedback(user.id, ai.id, "like", "旧评论")
        second, created = await fb.upsert_feedback(user.id, ai.id, "like", None)
        assert created is False
        assert second.comment is None
        assert second.id == first.id

    async def test_message_not_found_404(self):
        session = FakeSession()
        user, _, fb, _, _ = await _seed(session)
        with pytest.raises(MessageNotFoundError):
            await fb.upsert_feedback(
                user.id, "99999999-9999-9999-9999-999999999999", "like", None
            )

    async def test_other_users_message_404(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        other = make_user("22222222-2222-2222-2222-222222222222")
        session.users[other.id] = other
        with pytest.raises(MessageNotFoundError):
            await fb.upsert_feedback(other.id, ai.id, "like", None)

    async def test_user_role_409(self):
        session = FakeSession()
        user, _, fb, _, _ = await _seed(session)
        msgs = list(session.messages.values())
        user_msg = next(m for m in msgs if m.role == "USER")
        with pytest.raises(MessageNotFeedbackableError):
            await fb.upsert_feedback(user.id, user_msg.id, "like", None)

    @pytest.mark.parametrize(
        ("status", "finish_reason"),
        [
            ("PENDING", None),
            ("STREAMING", None),
            ("FAILED", "ERROR"),
            ("CANCELLED", "CLIENT_DISCONNECTED"),
        ],
    )
    async def test_non_completed_assistant_409(self, status, finish_reason):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        conv, fb = _services(session)
        detail = await conv.create_session(user.id, None)
        ai = await conv.append_message(
            user.id,
            detail.id,
            role="ASSISTANT",
            content="",
            status=status,
            finish_reason=finish_reason,
        )
        with pytest.raises(MessageNotFeedbackableError):
            await fb.upsert_feedback(user.id, ai.id, "like", None)


class TestDelete:
    async def test_delete_existing_and_missing_both_idempotent(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        await fb.upsert_feedback(user.id, ai.id, "like", "x")
        await fb.delete_feedback(user.id, ai.id)
        assert len(session.feedbacks) == 0
        # 再删一次仍成功（幂等）
        await fb.delete_feedback(user.id, ai.id)

    async def test_delete_missing_message_404(self):
        session = FakeSession()
        user, _, fb, _, _ = await _seed(session)
        with pytest.raises(MessageNotFoundError):
            await fb.delete_feedback(
                user.id, "99999999-9999-9999-9999-999999999999"
            )

    async def test_delete_user_role_409(self):
        session = FakeSession()
        user, _, fb, _, _ = await _seed(session)
        user_msg = next(m for m in session.messages.values() if m.role == "USER")
        with pytest.raises(MessageNotFeedbackableError):
            await fb.delete_feedback(user.id, user_msg.id)


class TestConcurrentUpsertFallback:
    async def test_unique_conflict_rolls_back_and_retries(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        first, _ = await fb.upsert_feedback(user.id, ai.id, "like", "v1")
        # 模拟并发唯一约束冲突：flush 时抛 1062，随后重试成功
        session.flush_error = IntegrityError(
            "INSERT INTO message_feedback",
            {},
            Exception(
                "(1062, \"Duplicate entry 'x-y' for key "
                "'message_feedback.uk_message_feedback_user_message'\")"
            ),
        )
        # 重试路径：第二次 upsert 不再抛错（flush_error 仍设置，但第二次走 update 分支）
        second, created = await fb.upsert_feedback(user.id, ai.id, "dislike", "v2")
        assert created is False
        assert second.id == first.id
        assert second.comment == "v2"
        assert session.rolled_back >= 1
        assert len(session.feedbacks) == 1

    async def test_unknown_integrity_error_propagates(self):
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        session.flush_error = IntegrityError(
            "INSERT INTO message_feedback",
            {},
            Exception("(1452, 'Cannot add or update a child row')"),
        )
        with pytest.raises(IntegrityError):
            await fb.upsert_feedback(user.id, ai.id, "like", None)
        assert session.rolled_back >= 1

    async def test_duplicate_but_wrong_constraint_is_not_retried(self):
        # 1062 但唯一约束不是 uk_message_feedback_user_message：不得伪装成
        # 反馈竞争、不得重试，必须按普通 IntegrityError 传播
        session = FakeSession()
        user, _, fb, _, ai = await _seed(session)
        baseline_commits = session.committed
        session.flush_error = IntegrityError(
            "INSERT INTO message_feedback",
            {},
            Exception(
                "(1062, \"Duplicate entry 'x' for key "
                "'message_feedback.uk_other_unique'\""
            ),
        )
        with pytest.raises(IntegrityError):
            await fb.upsert_feedback(user.id, ai.id, "like", None)
        assert session.rolled_back >= 1
        # 未进入重试：若错误重试会第二次成功并提交，committed 会超过基线
        assert session.committed == baseline_commits
