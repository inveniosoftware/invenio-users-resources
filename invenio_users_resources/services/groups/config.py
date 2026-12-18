# SPDX-FileCopyrightText: 2022 TU Wien.
# SPDX-FileCopyrightText: 2022 CERN.
# SPDX-FileCopyrightText: 2023 Graz University of Technology.
# SPDX-FileCopyrightText: 2025 KTH Royal Institute of Technology.
# SPDX-FileCopyrightText: 2025 Northwestern University.
# SPDX-License-Identifier: MIT

"""User groups service configuration."""

from invenio_i18n import lazy_gettext as _
from invenio_records_resources.services import (
    RecordServiceConfig,
    SearchOptions,
    pagination_endpoint_links,
)
from invenio_records_resources.services.base.config import (
    ConfiguratorMixin,
    FromConfig,
)
from invenio_records_resources.services.records.params import (
    FacetsParam,
    PaginationParam,
    QueryStrParam,
    SortParam,
)
from invenio_records_resources.services.records.queryparser import QueryParser

from ...records.api import GroupAggregate
from ..common import EndpointLinkWithId
from ..permissions import GroupsPermissionPolicy
from ..schemas import GroupSchema
from . import facets as groups_facets
from .results import GroupItem, GroupList


class GroupSearchOptions(SearchOptions):
    """Search options."""

    pagination_options = {
        "default_results_per_page": 20,
        "default_max_results": 10_000,
    }

    query_parser_cls = QueryParser.factory(fields=["id", "name"])

    sort_default = "bestmatch"
    sort_default_no_query = "name"
    sort_options = {
        "bestmatch": dict(
            title=_("Best match"),
            fields=["_score"],  # ES defaults to desc on `_score` field
        ),
        "name": dict(
            title=_("Name (A-Z)"),
            fields=["name.keyword"],
        ),
        "name_desc": dict(
            title=_("Name (Z-A)"),
            fields=["-name.keyword"],
        ),
        "managed": dict(
            title=_("Managed first"),
            fields=["-is_managed"],
        ),
        "unmanaged": dict(
            title=_("Unmanaged first"),
            fields=["is_managed"],
        ),
    }

    facets = {
        "is_managed": groups_facets.is_managed,
    }

    params_interpreters_cls = [
        QueryStrParam,
        SortParam,
        PaginationParam,
        FacetsParam,
    ]


class GroupsServiceConfig(RecordServiceConfig, ConfiguratorMixin):
    """Requests service configuration."""

    # common configuration
    permission_policy_cls = FromConfig(
        "USERS_RESOURCES_GROUPS_PERMISSION_POLICY",
        default=GroupsPermissionPolicy,
        import_string=True,
    )
    result_item_cls = GroupItem
    result_list_cls = GroupList
    search = GroupSearchOptions

    # specific configuration
    service_id = "groups"
    record_cls = GroupAggregate
    schema = GroupSchema
    indexer_queue_name = "groups"
    index_dumper = None

    # links configuration
    links_item = {
        "self": EndpointLinkWithId("groups.read"),
        "avatar": EndpointLinkWithId("groups.avatar"),
    }
    links_search = pagination_endpoint_links("groups.search")

    components = [
        # Order of components are important!
    ]
