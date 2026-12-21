from dataclasses import dataclass

from app.models.schemas import ToolName


@dataclass(frozen=True)
class ToolSpec:
    name: ToolName
    description: str
    requires_network: bool = False
    max_calls_per_run: int = 1


TOOL_CATALOGUE: dict[ToolName, ToolSpec] = {
    ToolName.SEARCH_WEB: ToolSpec("search_web", "Search the web under domain restrictions", True, 3),
    ToolName.FETCH_PAGE: ToolSpec("fetch_page", "Fetch a page and extract readable text", True, 3),
    ToolName.READ_FEED: ToolSpec("read_feed", "Read RSS/Atom feed entries", True, 2),
    ToolName.PARSE_DOCUMENT: ToolSpec("parse_document", "Extract text/structure from a document", False, 2),
    ToolName.DIFF_SNAPSHOT: ToolSpec("diff_snapshot", "Deterministic diff between snapshots", False, 2),
    ToolName.SEND_DIGEST: ToolSpec("send_digest", "Send the final digest after approval", True, 1),
}
