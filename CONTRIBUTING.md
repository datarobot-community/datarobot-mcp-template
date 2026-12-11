# Contributing Guidelines

Guidelines for developing and contributing to this project.

## List of project maintainers

- [Your Name](Your GitHub User URL)


## Changing the MCP server code (`dr_mcp/mcp_core`)

Every project made from this template holds a copy of `dr_mcp/mcp_core`, and takes a release by merging it with its own changes. A release that touches few lines merges cleanly; one that moves or reformats files conflicts with every project that edited them. So, for a normal release:

- Do not move, rename or reformat files in `mcp_core`. When a move is worth its cost, give it a release of its own and say so at the top of its changelog entry.
- Say in `CHANGELOG.md` which parts of `mcp_core` the release changed.
- When a project would have to edit `mcp_core` to get a behavior, add an extension point instead: something it uses from its own `dr_mcp/app/` folder. Document it in `docs/datarobot-mcp/extending_the_server.md`; a maintainer adds its test.
- An extension point is a promise. Change or remove one only with a note under "Upgrading" in the changelog, and keep the old form working for a release when you can.
- Do not pin, in a test the template ships under `dr_mcp/app/tests/`, an option that a project is expected to change.

## Opening new issues

- Before opening a new issue check if there are any existing FAQ entries (if one exists), issues or pull requests that match your case
- Open an issue, and make sure to label the issue accordingly - bug, improvement, feature request, etc...
- Be as specific and detailed as possible

## Did you find a bug?

- Do not open up a GitHub issue if the bug is a security
vulnerability, instead email the maintainers directly or email
oss-community-management@datarobot.com if they do not respond within
seven days
- Ensure the bug was not already reported in the projects Issues section
- Open an issue as described above

## Responding to issues and pull requests

This project's maintainers will make every effort to respond to any
open issues as soon as possible.

If you don't get a response within seven days of creating your issue or
pull request, please send us an email at oss-community-management@datarobot.com
