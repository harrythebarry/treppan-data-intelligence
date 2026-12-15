"""The read-only door for assistants (docs/contracts/mcp.md): the Model Context Protocol over one HTTP route.

The assistant calls as the person whose token it carries, through Brain, like the app does. There is no service identity,
no session and nothing it can change. Every call leaves one audit row."""
