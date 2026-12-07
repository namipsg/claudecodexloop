# Intercom visualizer design

Intercom is an inspection workspace for an operator coordinating Claude Code and Codex. The primary job is to find active work, understand the latest handoff, and inspect its evidence. Task and run actions remain with the agents and operator's existing workflow.

## Design source

This redesign uses [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) at commit `9ef93c0d87e466c23a5352ca0bc59f10c5fcca9f`. Its design-system searches used `developer tools collaboration dashboard` and the narrower `internal operations dashboard`, with density 8. The relevant results were the enterprise dashboard style, slate/blue palette, Fira Sans typography, semantic status colors, and accessibility requirements. Layout is tailored to the Intercom workflow.

## Visual system

- The project logo is the dashboard's three-bar communication mark. `docs/images/claudecodexloop-logo.svg` provides the same geometry with a fixed blue/white palette for the README, including in light and dark GitHub themes.
- Use a neutral slate workspace with blue for navigation, focus and active autonomous runs.
- Keep green, amber and red for labeled success, review and attention states. Every state includes text.
- Use locally served Fira Sans for the interface and system monospace for session IDs and code. Font files include their SIL Open Font License in `web/fonts/OFL.txt`.
- Follow system appearance until the user selects a theme. The visible Dark mode toggle uses a separately defined dark palette and saves the explicit local preference.
- Use semantic CSS custom properties for both themes. All font sizes use relative units, with 16px report prose at the default scale.
- Use a consistent 4/8px spacing rhythm, a 12px major radius, subtle elevation, and short hover/pressed feedback. Honor reduced motion.

## Structure and behavior

- Left navigation filters the saved Intercom threads by state. Active work remains the default sort.
- The active-run panel shows the actual saved run's agent, round, time budget and countdown. Its progress bar measures elapsed time, not task completion.
- Search and labeled supervisor/sort controls sit above the thread table. `/` focuses search from the thread list.
- Agent avatars use the unmodified Claude symbol and Codex app icon; names remain available as text or accessible labels.
- Thread rows preserve the complete task ID, description, participant roles, status, round and update time. Detail views retain the original identifiers.
- Details use Conversation, Runs and Activity tabs. Each tab has a bookmarkable URL. Inspect run opens Runs directly.
- Saved notes, reports and reviews use a readable timeline with safe inline emphasis, code blocks and tables. Markdown never injects HTML.
- Participant, run-budget, session and project details appear alongside the conversation on desktop and below it on mobile.
- Updates are polled every three seconds while visible and enabled. Keep the operator's expanded rounds, keyboard focus and selected tab when refreshing.
- The connection indicator reflects successful reads or an error. Users can pause updates and refresh manually.

## Responsive and accessibility checks

Verify 375, 768, 1024 and 1440px widths, phone landscape, both themes, keyboard-only tab navigation, reduced motion, and enlarged text. Keep controls reachable with a visible focus ring, use real labels and native controls, and keep page content within the viewport. Wide report tables scroll within their own labeled region.

Use a minimum 4.5:1 ratio for normal text and semantic status text. Current foreground/background pairs were measured independently for both themes. Preserve the skip link and give icon-only controls accessible names. The observer remains read-only against SQLite.
