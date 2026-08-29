"""ConversationService unit tests with the shared in-memory fake session."""

from datetime import UTC

import pytest

from app.core.errors import SessionNotFoundError
from app.services.conversation_service import ConversationService
from tests.fake_conversation_session import FakeSession, make_user


def _service(session: FakeSession) -> ConversationService:
    return ConversationService(session)  # type: ignore[arg-type]


async def _user_with_session(session: FakeSession):
    user = make_user()
    session.users[user.id] = user
    service = _service(session)
    detail = await service.create_session(user.id, None)
    return user, service, detail


async def _seed_sessions(session: FakeSession):
    user = make_user()
    session.users[user.id] = user
    service = _service(session)
    s1 = await service.create_session(user.id, "空会话")
    s2 = await service.create_session(user.id, "第二个")
    # 给 s2 追加消息使其 last_message_at 非空
    await service.append_message(
        user.id,
        s2.id,
        role="USER",
        content="你好",
        status="COMPLETED",
    )
    await service.append_message(
        user.id,
        s2.id,
        role="ASSISTANT",
        content="  这是  一条\n\n换行的回答 ",
        status="COMPLETED",
        finish_reason="NORMAL",
    )
    return session, service, user, s1, s2


class TestCreateSession:
    async def test_default_title(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, None)
        assert detail.title == "新对话"
        assert detail.status == "active"
        assert detail.message_count == 0
        assert detail.last_message_at is None
        assert detail.created_at.tzinfo == UTC

    async def test_custom_title_trimmed(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, "  我的会话  ")
        assert detail.title == "我的会话"


class TestListSessions:
    async def _seed(self):
        return await _seed_sessions(FakeSession())

    async def test_order_null_last_and_counts(self):
        session, service, user, s1, s2 = await self._seed()
        items, meta = await service.list_sessions(user.id, 1, 20, None)
        assert meta.total == 2
        assert meta.total_pages == 1
        # 有消息的 s2 排前面，空会话 s1 排最后
        assert items[0].id == s2.id
        assert items[1].id == s1.id
        assert items[0].message_count == 2
        assert items[1].message_count == 0
        assert items[0].last_message_preview == "这是 一条 换行的回答"
        assert items[0].last_message_at is not None
        assert items[1].last_message_at is None

    async def test_preview_truncation(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, "长预览")
        long_text = "字" * 150
        await service.append_message(
            user.id, detail.id, role="USER", content=long_text, status="COMPLETED"
        )
        items, _ = await service.list_sessions(user.id, 1, 20, None)
        assert len(items[0].last_message_preview) == 120
        assert items[0].last_message_preview.endswith("…")
        assert items[0].last_message_preview[:119] == "字" * 119

    async def test_pagination_and_over_page(self):
        session, service, user, _, _ = await self._seed()
        items, meta = await service.list_sessions(user.id, 1, 1, None)
        assert len(items) == 1
        assert meta.total == 2
        assert meta.total_pages == 2
        items2, meta2 = await service.list_sessions(user.id, 99, 1, None)
        assert items2 == []
        assert meta2.total == 2
        assert meta2.total_pages == 2

    async def test_status_filter(self):
        session, service, user, s1, _ = await self._seed()
        # 归档 ORM 会话对象（schema 对象只读，归档须改真实模型）
        session.sessions[s1.id].status = "ARCHIVED"
        items, meta = await service.list_sessions(user.id, 1, 20, "ACTIVE")
        assert meta.total == 1
        assert items[0].id != s1.id
        items_archived, meta_archived = await service.list_sessions(
            user.id, 1, 20, "ARCHIVED"
        )
        assert meta_archived.total == 1
        assert items_archived[0].id == s1.id

    async def test_other_user_isolation(self):
        session, service, user, _, _ = await self._seed()
        other = make_user("22222222-2222-2222-2222-222222222222")
        items, meta = await service.list_sessions(other.id, 1, 20, None)
        assert items == []
        assert meta.total == 0
        assert meta.total_pages == 0


class TestGetSession:
    async def _seed(self):
        return await _seed_sessions(FakeSession())

    async def test_owner_detail(self):
        session, service, user, s1, _ = await self._seed()
        detail = await service.get_session(user.id, s1.id)
        assert detail.id == s1.id
        assert detail.message_count == 0
        assert detail.updated_at is not None

    async def test_other_user_404(self):
        session, service, user, s1, _ = await self._seed()
        other = make_user("22222222-2222-2222-2222-222222222222")
        with pytest.raises(SessionNotFoundError):
            await service.get_session(other.id, s1.id)

    async def test_missing_404(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        with pytest.raises(SessionNotFoundError):
            await service.get_session(
                user.id, "99999999-9999-9999-9999-999999999999"
            )


class TestAppendMessage:
    async def test_strictly_incrementing_sequence(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, None)
        m1 = await service.append_message(
            user.id, detail.id, role="USER", content="q1", status="COMPLETED"
        )
        m2 = await service.append_message(
            user.id,
            detail.id,
            role="ASSISTANT",
            content="a1",
            status="COMPLETED",
            finish_reason="NORMAL",
        )
        m3 = await service.append_message(
            user.id,
            detail.id,
            role="ASSISTANT",
            content="",
            status="FAILED",
            finish_reason="ERROR",
        )
        assert [m1.sequence_no, m2.sequence_no, m3.sequence_no] == [1, 2, 3]
        assert m1.role == "USER"
        assert m1.finish_reason is None
        assert m2.role == "ASSISTANT"
        assert m2.finish_reason == "NORMAL"
        assert m3.status == "FAILED"
        # last_message_at 与最后消息时间一致（比较时统一为 UTC aware）
        detail_after = await service.get_session(user.id, detail.id)
        assert detail_after.message_count == 3
        assert detail_after.last_message_at == m3.created_at.replace(tzinfo=UTC)

    async def test_cross_user_rejected(self):
        session = FakeSession()
        user = make_user()
        other = make_user("22222222-2222-2222-2222-222222222222")
        session.users[user.id] = user
        session.users[other.id] = other
        service = _service(session)
        detail = await service.create_session(user.id, None)
        with pytest.raises(SessionNotFoundError):
            await service.append_message(
                other.id,
                detail.id,
                role="USER",
                content="x",
                status="COMPLETED",
            )

    async def test_validation_errors(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, None)
        with pytest.raises(ValueError):
            await service.append_message(
                user.id, detail.id, role="USER", content="x", status="FAILED"
            )
        with pytest.raises(ValueError):
            await service.append_message(
                user.id,
                detail.id,
                role="ASSISTANT",
                content="",
                status="COMPLETED",
                finish_reason="NORMAL",
            )
        with pytest.raises(ValueError):
            await service.append_message(
                user.id,
                detail.id,
                role="ASSISTANT",
                content="ok",
                status="COMPLETED",
            )
        with pytest.raises(ValueError):
            await service.append_message(
                user.id,
                detail.id,
                role="ROBOT",
                content="x",
                status="COMPLETED",
            )


class TestListMessages:
    async def _seed_messages(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, None)
        for i in range(5):
            await service.append_message(
                user.id,
                detail.id,
                role="ASSISTANT" if i % 2 else "USER",
                content=f"msg-{i}",
                status="COMPLETED",
                finish_reason="NORMAL" if i % 2 else None,
            )
        return session, service, user, detail

    async def test_cursor_ascending_and_has_more(self):
        _, service, user, detail = await self._seed_messages()
        page1 = await service.list_messages(user.id, detail.id, 0, 2)
        assert [m.sequence_no for m in page1.items] == [1, 2]
        assert page1.has_more is True
        assert page1.next_after_sequence_no == 2
        page2 = await service.list_messages(user.id, detail.id, 2, 2)
        assert [m.sequence_no for m in page2.items] == [3, 4]
        assert page2.has_more is True
        page3 = await service.list_messages(user.id, detail.id, 4, 2)
        assert [m.sequence_no for m in page3.items] == [5]
        assert page3.has_more is False
        assert page3.next_after_sequence_no == 5

    async def test_empty_page_keeps_cursor(self):
        _, service, user, detail = await self._seed_messages()
        page = await service.list_messages(user.id, detail.id, 5, 50)
        assert page.items == []
        assert page.has_more is False
        assert page.next_after_sequence_no == 5

    async def test_empty_session(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, None)
        page = await service.list_messages(user.id, detail.id, 0, 50)
        assert page.items == []
        assert page.has_more is False
        assert page.next_after_sequence_no == 0

    async def test_other_user_404(self):
        session, service, user, detail = await self._seed_messages()
        other = make_user("22222222-2222-2222-2222-222222222222")
        with pytest.raises(SessionNotFoundError):
            await service.list_messages(other.id, detail.id, 0, 50)

    async def test_message_fields(self):
        _, service, user, detail = await self._seed_messages()
        page = await service.list_messages(user.id, detail.id, 0, 50)
        user_msg = page.items[0]
        assert user_msg.role == "user"
        assert user_msg.intent is None
        assert user_msg.citations == []
        assert user_msg.suggestions == []
        assert user_msg.finish_reason is None
        ai_msg = page.items[1]
        assert ai_msg.role == "assistant"
        assert ai_msg.finish_reason == "normal"
        assert ai_msg.feedback is None


class TestFeedbackEmbedding:
    async def test_history_embeds_own_feedback_only(self):
        session = FakeSession()
        user = make_user()
        session.users[user.id] = user
        service = _service(session)
        detail = await service.create_session(user.id, None)
        await service.append_message(
            user.id, detail.id, role="USER", content="q", status="COMPLETED"
        )
        ai = await service.append_message(
            user.id,
            detail.id,
            role="ASSISTANT",
            content="a",
            status="COMPLETED",
            finish_reason="NORMAL",
        )
        from app.services.feedback_service import FeedbackService

        fb_service = FeedbackService(session)  # type: ignore[arg-type]
        fb, created = await fb_service.upsert_feedback(
            user.id, ai.id, "like", "不错"
        )
        assert created is True
        page = await service.list_messages(user.id, detail.id, 0, 50)
        ai_out = page.items[1]
        assert ai_out.feedback is not None
        assert ai_out.feedback.rating == "like"
        assert ai_out.feedback.comment == "不错"
        assert ai_out.feedback.message_id == ai.id
        # 其他用户看不到该反馈
        other = make_user("22222222-2222-2222-2222-222222222222")
        session.users[other.id] = other
        other_session = await service.create_session(other.id, None)
        await service.append_message(
            other.id,
            other_session.id,
            role="ASSISTANT",
            content="b",
            status="COMPLETED",
            finish_reason="NORMAL",
        )
        other_page = await service.list_messages(other.id, other_session.id, 0, 50)
        assert other_page.items[0].feedback is None
