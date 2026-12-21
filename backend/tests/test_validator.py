from app.models.schemas import SpecDraft, ToolName
from app.services.validator import SpecValidator
from app.tools.catalogue import TOOL_CATALOGUE


def test_closed_catalogue_has_six_tools() -> None:
    assert len(TOOL_CATALOGUE) == 6


def test_validator_accepts_minimal_spec() -> None:
    spec = SpecDraft(
        name="Security briefing",
        prompt="Summarise new advisories every Monday.",
        tools=[ToolName.SEARCH_WEB, ToolName.FETCH_PAGE, ToolName.SEND_DIGEST],
    )
    result = SpecValidator().validate(spec)
    assert result.valid
    assert result.errors == []


def test_validator_rejects_empty_tools() -> None:
    spec = SpecDraft(name="Empty", prompt="Do something", tools=[])
    result = SpecValidator().validate(spec)
    assert not result.valid
    assert any("tool" in error for error in result.errors)
