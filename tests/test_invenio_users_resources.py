# SPDX-FileCopyrightText: 2022 CERN.
# SPDX-License-Identifier: MIT

"""Module tests."""

from flask import Flask

from invenio_users_resources.ext import InvenioUsersResources


def test_version():
    """Test version import."""
    from invenio_users_resources import __version__

    assert __version__


def test_init():
    """Test extension initialization."""
    app = Flask("testapp")
    ext = InvenioUsersResources(app)
    assert "invenio-users-resources" in app.extensions

    app = Flask("testapp")
    ext = InvenioUsersResources()
    assert "invenio-users-resources" not in app.extensions
    ext.init_app(app)
    assert "invenio-users-resources" in app.extensions


def test_permission_policies_from_config(
    user_service, group_service, domains_service, set_app_config_fn_scoped
):
    """Test the service permission policies are read from config."""
    from invenio_records_permissions import BasePermissionPolicy

    from invenio_users_resources.services.permissions import (
        DomainPermissionPolicy,
        GroupsPermissionPolicy,
        UsersPermissionPolicy,
    )

    class CustomPolicy(BasePermissionPolicy):
        """Custom permission policy."""

    assert user_service.config.permission_policy_cls is UsersPermissionPolicy
    assert group_service.config.permission_policy_cls is GroupsPermissionPolicy
    assert domains_service.config.permission_policy_cls is DomainPermissionPolicy

    set_app_config_fn_scoped(
        {
            "USERS_RESOURCES_GROUPS_PERMISSION_POLICY": CustomPolicy,
            "USERS_RESOURCES_USERS_PERMISSION_POLICY": (
                "invenio_records_permissions.BasePermissionPolicy"
            ),
        }
    )
    assert group_service.config.permission_policy_cls is CustomPolicy
    assert user_service.config.permission_policy_cls is BasePermissionPolicy
