"""Миксины шагов демо-сценария (собираются в DemoRunner)."""

from .card_editor import CardEditorSteps
from .catalog import CatalogSteps
from .dashboard import DashboardSteps
from .intro import IntroSteps
from .media_move import MediaMoveSteps
from .publish import PublishSteps
from .upload import UploadSteps
from .versions import VersionsSteps

__all__ = [
    "CardEditorSteps",
    "CatalogSteps",
    "DashboardSteps",
    "IntroSteps",
    "MediaMoveSteps",
    "PublishSteps",
    "UploadSteps",
    "VersionsSteps",
]
