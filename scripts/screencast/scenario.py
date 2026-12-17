"""Сценарий демо-скринкаста: `DemoRunner` собирает шаги-миксины и задаёт их порядок."""

from __future__ import annotations

from .core import RunnerCore
from .steps import (
    CardEditorSteps,
    CatalogSteps,
    DashboardSteps,
    IntroSteps,
    MediaMoveSteps,
    PublishSteps,
    UploadSteps,
    VersionsSteps,
)


class DemoRunner(
    IntroSteps,
    UploadSteps,
    CatalogSteps,
    CardEditorSteps,
    MediaMoveSteps,
    VersionsSteps,
    PublishSteps,
    DashboardSteps,
    RunnerCore,
):
    """Сценарий ролика: порядок шагов в `run_all`, ожидания вырезаются `wait_cut`."""

    def run_all(self) -> None:
        """Проходит сценарий ролика целиком в порядке кадров."""
        self.step("themes")
        self.intro_themes()
        self.step("ui locale")
        self.switch_ui_locale()
        self.step("upload catalog")
        self.upload_catalog()
        self.step("wait cards")
        self.wait_cards_and_tools()
        self.step("quality summary")
        self.load_quality_summary()
        self.step("export")
        self.run_export()

        self.step("open shoes")
        self.open_card("кроссовки")
        self.step("card locales")
        self.card_locales()
        self.step("lightbox")
        self.photo_lightbox()
        self.step("fx + ruble")
        self.refresh_fx_and_ruble()
        self.step("regen title")
        self.regenerate_title()
        self.step("edit desc + save")
        self.edit_description_and_save()
        self.step("scroll bottom + approve")
        self.scroll_to_bottom()
        self.approve_card()

        self.step("next to desk")
        self.next_card_until("стол")
        self.step("scroll top + reject")
        self.scroll_to_top()
        self.reject_card()

        self.step("next to laptop")
        self.next_card_until("ноутбук")
        self.step("scroll until back link hidden")
        self.scroll_until_back_link_hidden()
        self.step("regenerate all")
        self.regenerate_all()
        self.step("history first version")
        self.open_history_first_version()
        self.step("history fields + restore")
        self.scroll_history_fields_and_restore()
        self.step("source preview")
        self.open_source_preview()

        # Не выходим из карточек в список: дальше листаем стрелкой.
        self.step("next to desk + media move")
        self.next_card_until("стол")
        self.scroll_to_top()
        self.open_media_move_and_scroll()

        # Возврат к ноутбуку и одобрение
        self.step("next to laptop")
        self.next_card_until("ноутбук")
        self.step("laptop approve + publish")
        self.scroll_to_bottom()
        self.approve_card()
        self.check_readiness_and_publish()

        self.step("dashboard")
        self.dashboard_flow()
        self.step("pipeline + wizard")
        self.pipeline_tab_and_open_wizard()
