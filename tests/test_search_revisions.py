# SPDX-FileCopyrightText: 2022-2026 CERN.
# SPDX-FileCopyrightText: 2026 KTH Royal Institute of Technology
# SPDX-License-Identifier: MIT

"""Regression tests for revisions of the indexed user aggregate."""

from unittest.mock import Mock

import pytest
from invenio_accounts.models import Domain, LoginInformation, Role, User, UserIdentity
from sqlalchemy import event, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from invenio_users_resources.records import revisions
from invenio_users_resources.records.api import UserAggregate
from invenio_users_resources.services.users import tasks


def test_related_changes_advance_revision(monkeypatch, database):
    """Related writes advance the user revision and publish only after commit."""
    published = []
    engine = database.engine
    with Session(engine) as session:

        def publish(ids):
            # Eager workers need to be able to query the just-committed data.
            with Session(engine) as reader:
                assert reader.get(User, ids[0]) is not None
            assert not session.in_transaction()
            published.append(ids)

        monkeypatch.setattr(revisions.reindex_users, "delay", publish)
        for name in (
            "before_flush",
            "after_flush",
            "after_commit",
            "after_transaction_end",
        ):
            event.listen(session, name, getattr(revisions, name))

        role = Role(id="test-role", name="original", is_managed=False)
        user = User(email="user@example.org", roles=[role])
        session.add(user)
        session.commit()
        user_id, initial = user.id, user.version_id
        published.clear()

        info = LoginInformation(user_id=user_id, login_count=1)
        session.add(info)
        session.flush()
        assert user.version_id == initial + 1
        assert published == []
        session.commit()
        assert published == [[user_id]]

        with session.begin_nested() as savepoint:
            info.login_count = 2
            session.flush()
            assert user.version_id == initial + 2
            savepoint.rollback()
        session.commit()
        assert info.login_count == 1
        assert user.version_id == initial + 1
        assert published == [[user_id]]

        role.name = "renamed"
        session.commit()
        assert user.version_id == initial + 2

        identity = UserIdentity(id_user=user_id, method="test", id="external")
        session.add(identity)
        session.commit()
        assert user.version_id == initial + 3

        with session.begin_nested():
            session.delete(identity)
            session.flush()
        assert published == [[user_id]] * 3
        session.commit()
        assert user.version_id == initial + 4
        assert published == [[user_id]] * 4

        domain = Domain(domain="example.org")
        session.add(domain)
        session.commit()
        assert user.version_id == initial + 5

        session.execute(
            update(LoginInformation.__table__)
            .where(LoginInformation.user_id == user_id)
            .values(login_count=3)
        )
        revisions.advance(session, [user_id])
        session.commit()
        assert user.version_id == initial + 6
        assert info.login_count == 3
        assert published == [[user_id]] * 6

        session.delete(role)
        session.commit()
        assert user.version_id == initial + 7
        assert published == [[user_id]] * 7


def test_revision_bump_preserves_optimistic_locking(database):
    """A revision bump must not let an older user overwrite a concurrent edit."""
    with (
        Session(database.engine, expire_on_commit=False) as first,
        Session(database.engine) as second,
    ):
        stale = User(email="concurrent@example.org", username="original")
        first.add(stale)
        first.commit()

        fresh = second.get(User, stale.id)
        fresh.username = "concurrent"
        second.commit()

        UserAggregate.advance_revisions(first, [stale.id])
        stale.username = "stale"
        with pytest.raises(StaleDataError):
            first.commit()
        first.rollback()
        second.refresh(fresh)
        assert fresh.username == "concurrent"


def test_reindex_skips_deleted_users(monkeypatch):
    """A user deleted before reindexing must not prevent other users from indexing."""
    indexer = Mock()
    notify = Mock()
    remaining = Mock(id=2, revision_id=3)
    monkeypatch.setattr(tasks, "current_users_service", Mock(indexer=indexer))
    monkeypatch.setattr(tasks, "send_change_notifications", notify)
    monkeypatch.setattr(UserAggregate, "get_record", {1: None, 2: remaining}.get)

    tasks.reindex_users([1])
    indexer.bulk_index.assert_not_called()
    notify.assert_not_called()

    tasks.reindex_users([1, 2])
    indexer.bulk_index.assert_called_once_with([2])
    notify.assert_called_once_with("users", [(2, "2", 3)])
