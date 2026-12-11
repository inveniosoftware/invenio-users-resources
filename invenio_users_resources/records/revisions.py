# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-FileCopyrightText: 2026 KTH Royal Institute of Technology.
# SPDX-License-Identifier: MIT

"""Advance the search revision and publish affected users after transaction commit."""

from dataclasses import dataclass, field

from invenio_accounts.models import (
    Domain,
    LoginInformation,
    Role,
    User,
    UserIdentity,
    userrole,
)
from sqlalchemy import inspect, select

from ..services.users.tasks import reindex_users
from .api import UserAggregate

_DOMAIN_FIELDS = ("_domain", "tld", "category", "status", "flagged")
_CHANGES_KEY = "user_search_revisions"


@dataclass
class _Changes:
    user_ids: set[int] = field(default_factory=set)
    committed: bool = False


def _transaction(session):
    return session.get_nested_transaction() or session.get_transaction()


def _changes(session):
    return session.info.setdefault(_CHANGES_KEY, {})


def advance(session, user_ids, already_versioned=()):
    """Serialize increments per user and remember the work in this transaction."""
    if not user_ids:
        return
    changes = _changes(session).setdefault(_transaction(session), _Changes())
    ids = set(user_ids).difference(changes.user_ids, already_versioned)
    changes.user_ids.update(already_versioned)
    if not ids:
        return

    changes.user_ids.update(UserAggregate.advance_revisions(session, ids))


def role_user_ids(session, role_ids):
    """Read the users linked to the given roles."""
    return session.connection().scalars(
        select(userrole.c.user_id).where(userrole.c.role_id.in_(role_ids))
    )


def before_flush(session, flush_context, instances):
    """Capture related users before a role deletion removes membership rows."""
    role_ids = [r.id for r in session.deleted if isinstance(r, Role)]
    if role_ids:
        advance(session, set(role_user_ids(session, role_ids)))


def _affected_users(session, item):
    """Find the users whose indexed data depends on this object."""
    attrs = inspect(item).attrs
    if isinstance(item, (LoginInformation, UserIdentity)):
        if item in session.dirty and not session.is_modified(
            item, include_collections=False
        ):
            return ()
        owner = attrs.user_id if isinstance(item, LoginInformation) else attrs.id_user
        return (owner.value, *owner.history.deleted)

    if isinstance(item, User) and attrs.roles.history.has_changes():
        return (item.id,)

    if isinstance(item, Role) and attrs._name.history.has_changes():
        return role_user_ids(session, [item.id])

    if isinstance(item, Domain) and (
        item in session.new
        or item in session.deleted
        or any(attrs[key].history.has_changes() for key in _DOMAIN_FIELDS)
    ):
        domains = {item.domain, *attrs._domain.history.deleted}
        return session.connection().scalars(
            select(User.id).where(User.domain.in_(domains))
        )

    return ()


def after_flush(session, flush_context):
    """Track ORM changes, including changes flushed before datastore.commit()."""
    affected = set()
    for item in session.new | session.dirty | session.deleted:
        affected.update(_affected_users(session, item))
    advance(session, affected)


def after_commit(session):
    """Record success before SQLAlchemy closes the transaction."""
    changes = _changes(session).get(_transaction(session))
    if changes:
        changes.committed = True


def after_transaction_end(session, tx):
    """Publish only after a successful commit and when the session can query again."""
    transactions = _changes(session)
    changes = transactions.pop(tx, None)
    if not changes or not changes.committed or not changes.user_ids:
        return

    if tx.nested:
        parent = transactions.setdefault(tx.parent, _Changes())
        parent.user_ids.update(changes.user_ids)
    else:
        reindex_users.delay(sorted(changes.user_ids))
