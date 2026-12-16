"""Версионирование карточек: любая правка карточки или курса создаёт новую PENDING-версию.

Согласование (`ProductCardReview`) привязано к `card_id + version + fingerprint`. Если после
подтверждения карточка изменилась (правка пользователя, решение по кандидату, регенерация, смена
курса), создаётся новая версия `PENDING` с новым fingerprint, а попытка подтвердить или
использовать старую версию блокируется ошибкой `STALE_APPROVAL` (HTTP 409).
"""

from __future__ import annotations

from app.services.card_versioning.approval import (
    assert_approval_current,
    assert_review_matches,
    decide_card,
)
from app.services.card_versioning.edits import edit_card
from app.services.card_versioning.errors import stale_approval_error
from app.services.card_versioning.field_review import (
    accept_suitable_candidates,
    decide_field_review,
    is_suitable_candidate,
)
from app.services.card_versioning.fx_updates import apply_fx_snapshot, apply_fx_snapshot_to_job
from app.services.card_versioning.queries import (
    get_card_version,
    get_latest_card,
    list_locales,
    locale_to_dict,
    to_contract,
)
from app.services.card_versioning.regeneration import (
    apply_user_request,
    ensure_card_locale,
    regenerate_fields,
    update_facts,
)
from app.services.card_versioning.restore import restore_card_version
from app.services.card_versioning.types import VersionResult
from app.services.card_versioning.versions import MAX_CARD_VERSION_HISTORY, create_card, prune_old_versions
from app.services.card_versioning.workflow import refresh_job_review_status

__all__ = [
    "MAX_CARD_VERSION_HISTORY",
    "VersionResult",
    "accept_suitable_candidates",
    "apply_fx_snapshot",
    "apply_fx_snapshot_to_job",
    "apply_user_request",
    "assert_approval_current",
    "assert_review_matches",
    "create_card",
    "decide_card",
    "decide_field_review",
    "edit_card",
    "ensure_card_locale",
    "get_card_version",
    "get_latest_card",
    "is_suitable_candidate",
    "list_locales",
    "locale_to_dict",
    "prune_old_versions",
    "refresh_job_review_status",
    "regenerate_fields",
    "restore_card_version",
    "stale_approval_error",
    "to_contract",
    "update_facts",
]
