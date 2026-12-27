"""The one authoritative text telling friend agents how to use ATLAS.

Server instructions, the ``atlas_usage`` MCP prompt, and the copyable prompt are
all built from here so tool names, scope, and citation rules cannot drift.
"""

FRIEND_INSTRUCTIONS = (
    "ATLAS serves approved course knowledge through five read-only tools: "
    "wiki_index, wiki_search, and wiki_get for wiki pages; source_search and "
    "source_get_page for course sources. Only approved concept, source, "
    "synthesis, and report pages and course-sensitivity sources in the granted "
    "courses are visible; drafts, notes, personal material, and all writes are "
    "excluded. Cite page IDs or source page anchors and bounding boxes for facts "
    "you use. Connection help: /connect."
)

FRIEND_USAGE_PROMPT = f"""{FRIEND_INSTRUCTIONS}

How to work:
1. Start with wiki_index to see which courses and pages you can read.
2. Use wiki_search to find a topic, then wiki_get to read the page.
3. Use source_search and source_get_page when you need the original course material.

Citations: for every fact taken from ATLAS, give the course, the page ID or source
page, the bounding box when one is returned, and the citation link.

Limits: you cannot create, edit, or ingest anything. Quizzes, progress, study
history, and other personal data are not available.

Missing material: if a course is refused or a page is not found, say it is not
available through this connection. Do not guess its content or try other tools.
"""
